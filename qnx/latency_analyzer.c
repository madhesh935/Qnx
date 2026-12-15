/* PocketLink latency_analyzer - periodic real-time task benchmark (QNX 8.0 / POSIX).
 *
 * Definitions (all in nanoseconds on CLOCK_MONOTONIC):
 *   expected release   = t0 + i * period
 *   scheduling latency = actual start - expected release
 *   execution duration = completion - actual start
 *   response time      = completion - expected release
 *   deadline miss      = response time > relative deadline
 *   period deviation   = (actual start[i] - actual start[i-1]) - period   (computed by the host analyser)
 *
 * Measurements are held in preallocated memory during the run and written to --out afterwards, so the
 * measurement itself does not do I/O inside the timing loop.
 * The EFFECTIVE scheduling policy/priority is read back with pthread_getschedparam() inside the worker
 * and reported; a refused request (e.g. EPERM) is reported, never assumed to have succeeded.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/utsname.h>
#include <sys/mman.h>

typedef struct {
    int64_t period_ns, workload_ns, deadline_ns;
    long iterations;
    int policy_req; int prio_req;
    int sched_rc;            /* result of the attempt to create the thread with the requested attributes */
    int fallback_used;
    int policy_eff, prio_eff;
    int64_t *expected, *start, *end;
    long done;
} ctx_t;

static int64_t now_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (int64_t)t.tv_sec * 1000000000LL + t.tv_nsec; }
static const char *pname(int p) { return p == SCHED_FIFO ? "SCHED_FIFO" : p == SCHED_RR ? "SCHED_RR" : p == SCHED_OTHER ? "SCHED_OTHER" : "UNKNOWN"; }

static void *worker(void *arg) {
    ctx_t *c = (ctx_t *)arg;
    struct sched_param sp; int pol = -1;
    if (pthread_getschedparam(pthread_self(), &pol, &sp) == 0) { c->policy_eff = pol; c->prio_eff = sp.sched_priority; }
    int64_t t0 = now_ns() + 20000000LL; /* first release 20 ms in the future */
    for (long i = 0; i < c->iterations; i++) {
        int64_t rel = t0 + (int64_t)i * c->period_ns;
        struct timespec ts = { (time_t)(rel / 1000000000LL), (long)(rel % 1000000000LL) };
        int rc;
        while ((rc = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL)) == EINTR) {}
        int64_t st = now_ns();
        /* synthetic workload: busy-wait for workload_ns of wall time (reproducible CPU occupation) */
        while (now_ns() - st < c->workload_ns) { __asm__ __volatile__("" ::: "memory"); }
        int64_t en = now_ns();
        c->expected[i] = rel; c->start[i] = st; c->end[i] = en; c->done = i + 1;
        (void)rc;
    }
    return NULL;
}

static void usage(const char *p) {
    fprintf(stderr, "usage: %s [--period-us N] [--iterations N] [--workload-us N] [--policy fifo|rr|other] [--priority N] [--deadline-us N] [--out file.csv]\n", p);
}

int main(int argc, char **argv) {
    ctx_t c; memset(&c, 0, sizeof c);
    long period_us = 1000, workload_us = 200, deadline_us = 0; c.iterations = 1000;
    c.policy_req = SCHED_FIFO; c.prio_req = 50; const char *out = "latency.csv"; const char *pol_s = "fifo";
    for (int i = 1; i < argc; i++) {
        #define NEXT (i + 1 < argc ? argv[++i] : (usage(argv[0]), exit(2), (char *)0))
        if (!strcmp(argv[i], "--period-us")) period_us = atol(NEXT);
        else if (!strcmp(argv[i], "--iterations")) c.iterations = atol(NEXT);
        else if (!strcmp(argv[i], "--workload-us")) workload_us = atol(NEXT);
        else if (!strcmp(argv[i], "--priority")) c.prio_req = atoi(NEXT);
        else if (!strcmp(argv[i], "--deadline-us")) deadline_us = atol(NEXT);
        else if (!strcmp(argv[i], "--out")) out = NEXT;
        else if (!strcmp(argv[i], "--policy")) { pol_s = NEXT; c.policy_req = !strcmp(pol_s, "fifo") ? SCHED_FIFO : !strcmp(pol_s, "rr") ? SCHED_RR : !strcmp(pol_s, "other") ? SCHED_OTHER : -1; }
        else { usage(argv[0]); return 2; }
    }
    if (period_us < 50 || c.iterations < 10 || c.iterations > 5000000 || workload_us < 0 || c.policy_req < 0) { usage(argv[0]); return 2; }
    if (deadline_us <= 0) deadline_us = period_us;
    c.period_ns = period_us * 1000LL; c.workload_ns = workload_us * 1000LL; c.deadline_ns = deadline_us * 1000LL;
    size_t n = (size_t)c.iterations;
    c.expected = calloc(n, sizeof(int64_t)); c.start = calloc(n, sizeof(int64_t)); c.end = calloc(n, sizeof(int64_t));
    if (!c.expected || !c.start || !c.end) { perror("calloc"); return 3; }
    int mlock_rc = mlockall(MCL_CURRENT | MCL_FUTURE); int mlock_errno = mlock_rc ? errno : 0;

    pthread_attr_t a; pthread_attr_init(&a);
    struct sched_param sp; memset(&sp, 0, sizeof sp); sp.sched_priority = c.prio_req;
    pthread_t th; int rc = 0;
    if (c.policy_req != SCHED_OTHER) {
        int r1 = pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED);
        int r2 = pthread_attr_setschedpolicy(&a, c.policy_req);
        int r3 = pthread_attr_setschedparam(&a, &sp);
        rc = r1 ? r1 : r2 ? r2 : r3;
        if (rc == 0) rc = pthread_create(&th, &a, worker, &c);
        c.sched_rc = rc;
        if (rc != 0) { /* requested real-time attributes were refused: fall back, and say so */
            c.fallback_used = 1;
            pthread_attr_destroy(&a); pthread_attr_init(&a);
            rc = pthread_create(&th, &a, worker, &c);
        }
    } else {
        rc = pthread_create(&th, &a, worker, &c); c.sched_rc = rc;
    }
    if (rc != 0) { fprintf(stderr, "pthread_create failed: %s\n", strerror(rc)); return 4; }
    pthread_join(th, NULL);

    struct utsname u; memset(&u, 0, sizeof u); uname(&u);
    struct timespec res; clock_getres(CLOCK_MONOTONIC, &res);
    FILE *f = fopen(out, "w");
    if (!f) { perror("fopen --out"); return 5; }
    fprintf(f, "# pocketlink_latency_v1\n# os=%s\n# machine=%s\n# release=%s\n", u.sysname, u.machine, u.release);
#ifdef __QNXNTO__
    fprintf(f, "# compiled_for=QNX\n");
#else
    fprintf(f, "# compiled_for=NOT_QNX\n");
#endif
    fprintf(f, "# clock_res_ns=%ld\n# period_ns=%lld\n# workload_ns=%lld\n# deadline_ns=%lld\n# iterations=%ld\n", (long)(res.tv_sec * 1000000000L + res.tv_nsec),
            (long long)c.period_ns, (long long)c.workload_ns, (long long)c.deadline_ns, c.done);
    fprintf(f, "# policy_requested=%s\n# priority_requested=%d\n# policy_effective=%s\n# priority_effective=%d\n# sched_request_rc=%d\n# sched_request_error=%s\n# fallback_to_default=%d\n# mlockall_errno=%d\n",
            pname(c.policy_req), c.prio_req, pname(c.policy_eff), c.prio_eff, c.sched_rc, c.sched_rc ? strerror(c.sched_rc) : "none", c.fallback_used, mlock_errno);
    fprintf(f, "iter,expected_release_ns,actual_start_ns,completion_ns\n");
    for (long i = 0; i < c.done; i++) fprintf(f, "%ld,%lld,%lld,%lld\n", i, (long long)c.expected[i], (long long)c.start[i], (long long)c.end[i]);
    fclose(f);

    /* stdout: machine-readable key=value summary of the run configuration (statistics are computed by the host analyser) */
    printf("result_file=%s\niterations_completed=%ld\nos=%s\nmachine=%s\n", out, c.done, u.sysname, u.machine);
    printf("policy_requested=%s\npriority_requested=%d\npolicy_effective=%s\npriority_effective=%d\nsched_request_rc=%d\nfallback_to_default=%d\n",
           pname(c.policy_req), c.prio_req, pname(c.policy_eff), c.prio_eff, c.sched_rc, c.fallback_used);
    if (c.sched_rc) printf("sched_request_error=%s\n", strerror(c.sched_rc));
    return 0;
}
