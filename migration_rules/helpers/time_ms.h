/* ---- Arduino timing: delay/millis/micros mapped to POSIX monotonic clock ---- */
PL_MAYBE_UNUSED static void pl_delay_ms(unsigned long ms) {
    struct timespec req, rem;
    req.tv_sec = (time_t)(ms / 1000UL);
    req.tv_nsec = (long)((ms % 1000UL) * 1000000L);
    while (nanosleep(&req, &rem) == -1 && errno == EINTR) req = rem;
}
PL_MAYBE_UNUSED static void pl_delay_us(unsigned int us) {
    struct timespec req, rem;
    req.tv_sec = (time_t)(us / 1000000U);
    req.tv_nsec = (long)((us % 1000000U) * 1000L);
    while (nanosleep(&req, &rem) == -1 && errno == EINTR) req = rem;
}
/* Arduino millis()/micros() return a 32-bit value that wraps; we keep that behaviour. */
PL_MAYBE_UNUSED static uint32_t pl_millis(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000ULL + (uint64_t)ts.tv_nsec / 1000000ULL);
}
PL_MAYBE_UNUSED static uint32_t pl_micros(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)ts.tv_nsec / 1000ULL);
}
