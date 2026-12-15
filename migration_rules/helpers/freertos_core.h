/* ---- FreeRTOS -> POSIX core types. Tick rate MUST be stated explicitly. ---- */
#ifndef PL_TICK_RATE_HZ
#error "PocketLink: define PL_TICK_RATE_HZ (= configTICK_RATE_HZ from the original FreeRTOSConfig.h) before including pl_compat.h. Ticks are NOT assumed to be milliseconds."
#endif
typedef long BaseType_t;
typedef unsigned long UBaseType_t;
typedef uint32_t TickType_t;
typedef void (*TaskFunction_t)(void *);
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS pdTRUE
#define pdFAIL pdFALSE
#define errQUEUE_FULL 0
#define portMAX_DELAY ((TickType_t)0xffffffffUL)
#define tskIDLE_PRIORITY 0
#define configMINIMAL_STACK_SIZE 128
#ifndef PL_PRIO_BASE
#define PL_PRIO_BASE 10 /* QNX priority = PL_PRIO_BASE + FreeRTOS priority. Review for your system. */
#endif
#ifndef PL_MIN_TASK_STACK
#define PL_MIN_TASK_STACK (64 * 1024)
#endif

/* Tick counter derived from CLOCK_MONOTONIC. The origin is captured at program start. */
static struct timespec pl_tick_origin;
__attribute__((constructor)) static void pl_tick_init(void) { clock_gettime(CLOCK_MONOTONIC, &pl_tick_origin); }
static uint64_t pl_now_ticks64(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    uint64_t ns = (uint64_t)(t.tv_sec - pl_tick_origin.tv_sec) * 1000000000ULL + (uint64_t)t.tv_nsec - (uint64_t)pl_tick_origin.tv_nsec;
    return ns / (1000000000ULL / PL_TICK_RATE_HZ);
}
/* Rounds up so a delay is never shorter than requested. */
static uint64_t pl_ticks_to_ms(TickType_t t) { return ((uint64_t)t * 1000ULL + PL_TICK_RATE_HZ - 1) / PL_TICK_RATE_HZ; }
#define pl_pdMS_TO_TICKS(ms) ((TickType_t)(((uint64_t)(ms) * PL_TICK_RATE_HZ) / 1000ULL))
static struct timespec pl_deadline_from_ticks(TickType_t t) {
    struct timespec d; clock_gettime(CLOCK_REALTIME, &d);
    uint64_t ms = pl_ticks_to_ms(t);
    d.tv_sec += (time_t)(ms / 1000); d.tv_nsec += (long)((ms % 1000) * 1000000L);
    if (d.tv_nsec >= 1000000000L) { d.tv_sec++; d.tv_nsec -= 1000000000L; }
    return d;
}
