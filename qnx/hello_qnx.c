/* PocketLink hello_qnx - minimal program used to verify the QNX toolchain and target execution.
 * It prints facts it can query at runtime; it never prints "QNX" unless compiled for QNX. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/utsname.h>
#ifdef __QNXNTO__
#include <sys/neutrino.h>
#endif

int main(void) {
    struct utsname u;
    printf("PocketLink hello\n");
#ifdef __QNXNTO__
    printf("compiled_for=QNX Neutrino (__QNXNTO__ defined, _NTO_VERSION=%d)\n", _NTO_VERSION);
#else
    printf("compiled_for=NOT QNX (host build; __QNXNTO__ undefined)\n");
#endif
    if (uname(&u) == 0)
        printf("uname=%s %s %s %s %s\n", u.sysname, u.nodename, u.release, u.version, u.machine);
    struct timespec res;
    if (clock_getres(CLOCK_MONOTONIC, &res) == 0)
        printf("clock_monotonic_resolution_ns=%ld\n", (long)(res.tv_sec * 1000000000L + res.tv_nsec));
    printf("pid=%d\n", (int)getpid());
    fflush(stdout);
    return 0;
}
