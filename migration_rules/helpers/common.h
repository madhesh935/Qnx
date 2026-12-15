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
    fprintf(stderr, "[PocketLink] %s failed: %s (code %d)\n", op, strerror(err < 0 ? -err : err), err);
}
