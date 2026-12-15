#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>

#define N 10
static pthread_mutex_t m;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static int buf, full;

static void *producer(void *a) {
    (void)a;
    for (int i = 0; i < N; i++) {
        pthread_mutex_lock(&m);
        while (full) pthread_cond_wait(&cv, &m);
        buf = i; full = 1;
        pthread_cond_broadcast(&cv);
        pthread_mutex_unlock(&m);
    }
    return NULL;
}
static void *consumer(void *a) {
    (void)a;
    long sum = 0;
    for (int i = 0; i < N; i++) {
        pthread_mutex_lock(&m);
        while (!full) pthread_cond_wait(&cv, &m);
        sum += buf; full = 0;
        pthread_cond_broadcast(&cv);
        pthread_mutex_unlock(&m);
    }
    printf("consumer sum = %ld (expected %d)\n", sum, N * (N - 1) / 2);
    return (void *)sum;
}

int main(void) {
    pthread_mutexattr_t ma;
    pthread_mutexattr_init(&ma);
#ifdef PTHREAD_PRIO_INHERIT
    pthread_mutexattr_setprotocol(&ma, PTHREAD_PRIO_INHERIT);
#endif
    pthread_mutex_init(&m, &ma);
    pthread_t p, c;
    if (pthread_create(&p, NULL, producer, NULL) || pthread_create(&c, NULL, consumer, NULL)) { perror("pthread_create"); return 1; }
    pthread_join(p, NULL);
    void *r; pthread_join(c, &r);
    return ((long)r == N * (N - 1) / 2) ? 0 : 2;
}
