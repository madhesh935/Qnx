/* ---- FreeRTOS semaphores/mutexes. SEMANTIC NOTES:
 * - Binary semaphore: saturates at 1 and may be given by any thread (unlike a POSIX mutex).
 * - Mutex: pthread mutex with priority inheritance when available; must be given by its owner.
 * - Timeouts use CLOCK_REALTIME (wall clock) for timedwait/timedlock -> manual review for hard real-time paths.
 */
struct pl_sem_s { int kind; /*0 sem,1 mutex,2 recursive mutex*/ pthread_mutex_t m; pthread_cond_t c; UBaseType_t count, max; };
typedef struct pl_sem_s *SemaphoreHandle_t;
static SemaphoreHandle_t pl_sem_new(int kind, UBaseType_t max, UBaseType_t init) {
    struct pl_sem_s *s = (struct pl_sem_s *)calloc(1, sizeof *s);
    if (!s) return NULL;
    s->kind = kind; s->count = init; s->max = max;
    pthread_mutexattr_t a; pthread_mutexattr_init(&a);
    if (kind == 1 || kind == 2) {
#ifdef PTHREAD_PRIO_INHERIT
        pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT);
#endif
        if (kind == 2) pthread_mutexattr_settype(&a, PTHREAD_MUTEX_RECURSIVE);
    }
    pthread_mutex_init(&s->m, &a); pthread_mutexattr_destroy(&a);
    if (kind == 0) pthread_cond_init(&s->c, NULL);
    return s;
}
#define pl_xSemaphoreCreateBinary() pl_sem_new(0, 1, 0)
#define pl_xSemaphoreCreateCounting(max, init) pl_sem_new(0, (max), (init))
#define pl_xSemaphoreCreateMutex() pl_sem_new(1, 1, 0)
#define pl_xSemaphoreCreateRecursiveMutex() pl_sem_new(2, 1, 0)
PL_MAYBE_UNUSED static BaseType_t pl_xSemaphoreTake(SemaphoreHandle_t s, TickType_t ticks) {
    if (s->kind != 0) {
        if (ticks == portMAX_DELAY) return pthread_mutex_lock(&s->m) == 0 ? pdTRUE : pdFALSE;
        if (ticks == 0) return pthread_mutex_trylock(&s->m) == 0 ? pdTRUE : pdFALSE;
        struct timespec dl = pl_deadline_from_ticks(ticks);
        return pthread_mutex_timedlock(&s->m, &dl) == 0 ? pdTRUE : pdFALSE;
    }
    struct timespec dl; if (ticks != portMAX_DELAY) dl = pl_deadline_from_ticks(ticks);
    pthread_mutex_lock(&s->m);
    while (s->count == 0) {
        if (ticks == 0) { pthread_mutex_unlock(&s->m); return pdFALSE; }
        int rc = (ticks == portMAX_DELAY) ? pthread_cond_wait(&s->c, &s->m) : pthread_cond_timedwait(&s->c, &s->m, &dl);
        if (rc == ETIMEDOUT) { pthread_mutex_unlock(&s->m); return pdFALSE; }
    }
    s->count--; pthread_mutex_unlock(&s->m); return pdTRUE;
}
PL_MAYBE_UNUSED static BaseType_t pl_xSemaphoreGive(SemaphoreHandle_t s) {
    if (s->kind != 0) return pthread_mutex_unlock(&s->m) == 0 ? pdTRUE : pdFALSE;
    pthread_mutex_lock(&s->m);
    BaseType_t ok = pdTRUE;
    if (s->count < s->max) { s->count++; pthread_cond_signal(&s->c); } else ok = pdFALSE;
    pthread_mutex_unlock(&s->m); return ok;
}
PL_MAYBE_UNUSED static void pl_vSemaphoreDelete(SemaphoreHandle_t s) { if (s) { pthread_mutex_destroy(&s->m); if (s->kind == 0) pthread_cond_destroy(&s->c); free(s); } }
