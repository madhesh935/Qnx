/* ---- FreeRTOS task API on pthreads. SEMANTIC NOTES:
 * - usStackDepth is in "words" in FreeRTOS (bytes in ESP-IDF); we use max(depth*sizeof(long), PL_MIN_TASK_STACK).
 * - FreeRTOS priority (higher = more urgent) maps to PL_PRIO_BASE + priority with SCHED_FIFO when permitted;
 *   if the OS refuses (e.g. missing privilege) the task is created with default scheduling and a warning is printed.
 * - vTaskDelete(other) uses pthread_cancel (asynchronous deletion differs from FreeRTOS) -> manual review.
 */
struct pl_task_s { pthread_t th; TaskFunction_t fn; void *arg; };
typedef struct pl_task_s *TaskHandle_t;
static void *pl_task_tramp(void *p) { struct pl_task_s *t = (struct pl_task_s *)p; t->fn(t->arg); return NULL; }
PL_MAYBE_UNUSED static BaseType_t pl_xTaskCreate(TaskFunction_t fn, const char *name, uint32_t depth, void *arg, UBaseType_t prio, TaskHandle_t *out) {
    PL_UNUSED(name);
    struct pl_task_s *t = (struct pl_task_s *)calloc(1, sizeof *t);
    if (!t) return pdFAIL;
    t->fn = fn; t->arg = arg;
    pthread_attr_t a; pthread_attr_init(&a);
    size_t stack = (size_t)depth * sizeof(long); if (stack < PL_MIN_TASK_STACK) stack = PL_MIN_TASK_STACK;
    pthread_attr_setstacksize(&a, stack);
    struct sched_param sp; sp.sched_priority = (int)(PL_PRIO_BASE + prio);
    int ok = (pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED) == 0 &&
              pthread_attr_setschedpolicy(&a, SCHED_FIFO) == 0 && pthread_attr_setschedparam(&a, &sp) == 0);
    int rc = ok ? pthread_create(&t->th, &a, pl_task_tramp, t) : -1;
    if (rc != 0) {
        if (ok) fprintf(stderr, "[PocketLink] task \"%s\": SCHED_FIFO prio %d refused (%s); using default scheduling\n", name ? name : "?", sp.sched_priority, strerror(rc));
        pthread_attr_destroy(&a); pthread_attr_init(&a); pthread_attr_setstacksize(&a, stack);
        rc = pthread_create(&t->th, &a, pl_task_tramp, t);
    }
    pthread_attr_destroy(&a);
    if (rc != 0) { free(t); return pdFAIL; }
    if (out) *out = t;
    return pdPASS;
}
PL_MAYBE_UNUSED static void pl_vTaskDelay(TickType_t ticks) { pl_delay_ms((unsigned long)pl_ticks_to_ms(ticks)); }
PL_MAYBE_UNUSED static TickType_t pl_xTaskGetTickCount(void) { return (TickType_t)pl_now_ticks64(); }
/* Absolute-time periodic delay: wake = *last + inc measured on the monotonic tick timeline (no drift accumulation). */
PL_MAYBE_UNUSED static void pl_vTaskDelayUntil(TickType_t *last, TickType_t inc) {
    uint64_t now = pl_now_ticks64();
    uint64_t next = now + (uint64_t)(int32_t)((TickType_t)(*last + inc) - (TickType_t)now);
    *last = (TickType_t)(*last + inc);
    uint64_t ns = next * (1000000000ULL / PL_TICK_RATE_HZ);
    struct timespec ts;
    ts.tv_sec = pl_tick_origin.tv_sec + (time_t)(ns / 1000000000ULL);
    ts.tv_nsec = pl_tick_origin.tv_nsec + (long)(ns % 1000000000ULL);
    if (ts.tv_nsec >= 1000000000L) { ts.tv_sec++; ts.tv_nsec -= 1000000000L; }
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL) == EINTR) {}
}
PL_MAYBE_UNUSED static void pl_vTaskDelete(TaskHandle_t t) {
    if (t == NULL) pthread_exit(NULL); else { pthread_cancel(t->th); pthread_detach(t->th); }
}
PL_MAYBE_UNUSED static void pl_vTaskStartScheduler(void) { for (;;) pause(); } /* FreeRTOS never returns from this call */
#define pl_taskYIELD() sched_yield()
