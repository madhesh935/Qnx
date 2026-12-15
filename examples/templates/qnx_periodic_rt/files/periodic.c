#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#define PERIOD_NS 10000000LL /* 10 ms */
#define ITERATIONS 200

static int64_t ns(struct timespec t) { return (int64_t)t.tv_sec * 1000000000LL + t.tv_nsec; }

static void *task(void *a) {
    (void)a;
    int pol; struct sched_param sp;
    pthread_getschedparam(pthread_self(), &pol, &sp);
    printf("effective policy=%s priority=%d\n", pol == SCHED_FIFO ? "SCHED_FIFO" : pol == SCHED_RR ? "SCHED_RR" : "SCHED_OTHER", sp.sched_priority);
    struct timespec now; clock_gettime(CLOCK_MONOTONIC, &now);
    int64_t next = ns(now) + PERIOD_NS, worst = 0;
    for (int i = 0; i < ITERATIONS; i++) {
        struct timespec t = { next / 1000000000LL, next % 1000000000LL };
        while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL) == EINTR) {}
        clock_gettime(CLOCK_MONOTONIC, &now);
        int64_t lat = ns(now) - next; if (lat > worst) worst = lat;
        next += PERIOD_NS;
    }
    printf("worst scheduling latency: %lld ns over %d iterations\n", (long long)worst, ITERATIONS);
    return NULL;
}

int main(void) {
    pthread_attr_t a; pthread_attr_init(&a);
    struct sched_param sp = { .sched_priority = 50 };
    pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&a, SCHED_FIFO);
    pthread_attr_setschedparam(&a, &sp);
    pthread_t th;
    int rc = pthread_create(&th, &a, task, NULL);
    if (rc) { printf("SCHED_FIFO refused (%s); using default policy\n", strerror(rc)); rc = pthread_create(&th, NULL, task, NULL); }
    if (rc) { perror("pthread_create"); return 1; }
    pthread_join(th, NULL);
    return 0;
}
