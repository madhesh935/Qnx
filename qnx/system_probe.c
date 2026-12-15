/* PocketLink system_probe - prints key=value facts about the machine it RUNS ON.
 * On a QNX target these come from the real system; nothing is hardcoded. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sched.h>
#include <pthread.h>
#include <sys/utsname.h>
#ifdef __QNXNTO__
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <sys/netmgr.h>
#endif

static const char *policy_name(int p) { return p == SCHED_FIFO ? "SCHED_FIFO" : p == SCHED_RR ? "SCHED_RR" : p == SCHED_OTHER ? "SCHED_OTHER" : "other"; }

int main(void) {
    struct utsname u;
#ifdef __QNXNTO__
    printf("os_family=QNX\nnto_version=%d\n", _NTO_VERSION);
    printf("num_cpu=%u\n", (unsigned)_syspage_ptr->num_cpu);
    printf("cycles_per_sec=%llu\n", (unsigned long long)SYSPAGE_ENTRY(qtime)->cycles_per_sec);
    printf("timer_period_ns=%lu\n", (unsigned long)SYSPAGE_ENTRY(qtime)->nsec_inc);
#else
    printf("os_family=NOT_QNX\n");
    printf("num_cpu=%ld\n", sysconf(_SC_NPROCESSORS_ONLN));
#endif
    if (uname(&u) == 0) {
        printf("sysname=%s\nnodename=%s\nrelease=%s\nversion=%s\nmachine=%s\n", u.sysname, u.nodename, u.release, u.version, u.machine);
    }
    struct timespec r;
    if (clock_getres(CLOCK_MONOTONIC, &r) == 0) printf("clock_monotonic_res_ns=%ld\n", (long)(r.tv_sec * 1000000000L + r.tv_nsec));
    printf("page_size=%ld\n", sysconf(_SC_PAGESIZE));
    printf("sched_fifo_prio_range=%d..%d\n", sched_get_priority_min(SCHED_FIFO), sched_get_priority_max(SCHED_FIFO));
    printf("sched_rr_prio_range=%d..%d\n", sched_get_priority_min(SCHED_RR), sched_get_priority_max(SCHED_RR));
    int pol = 0; struct sched_param sp;
    if (pthread_getschedparam(pthread_self(), &pol, &sp) == 0) printf("current_policy=%s\ncurrent_priority=%d\n", policy_name(pol), sp.sched_priority);
    printf("uid=%d\neuid=%d\n", (int)getuid(), (int)geteuid());
    return 0;
}
