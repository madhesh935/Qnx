#include <stdio.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

int main(void) {
    struct utsname u;
    struct timespec res;
    printf("Hello from PocketLink\n");
#ifdef __QNXNTO__
    printf("compiled for QNX Neutrino\n");
#else
    printf("NOT compiled for QNX\n");
#endif
    if (uname(&u) == 0) printf("running on: %s %s %s\n", u.sysname, u.release, u.machine);
    if (clock_getres(CLOCK_MONOTONIC, &res) == 0) printf("clock resolution: %ld ns\n", (long)res.tv_nsec);
    printf("pid: %d\n", (int)getpid());
    return 0;
}
