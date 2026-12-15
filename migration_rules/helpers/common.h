/* ---- common ---- */
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <pthread.h>
#include <sched.h>

#define PL_UNUSED(x) ((void)(x))
#if defined(__GNUC__)
#define PL_MAYBE_UNUSED __attribute__((unused))
#else
#define PL_MAYBE_UNUSED
#endif

/* Report (once per operation name) that a compatibility/HAL call failed. Never silent. */
PL_MAYBE_UNUSED static void pl_report_failure(const char *op, int err) {
    static const char *seen[16]; static int n;
    for (int i = 0; i < n; i++) if (seen[i] == op) return;
    if (n < 16) seen[n++] = op;
    /* PL_ERR_* values (pl_hal.h) are fixed numbers that are NOT errno values on every OS (QNX differs from Linux),
     * so they are named explicitly instead of being passed to strerror(). */
    const char *msg;
    switch (err) {
    case -95:  msg = "operation not supported by this HAL backend (no such peripheral or driver)"; break;
    case -22:  msg = "invalid argument"; break;
    case -5:   msg = "I/O error"; break;
    case -110: msg = "timed out"; break;
    default:   msg = strerror(err < 0 ? -err : err); break;
    }
    fprintf(stderr, "[PocketLink] %s failed: %s (code %d)\n", op, msg, err);
}
