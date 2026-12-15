/* PocketLink ipc_benchmark - IPC round-trip time between two processes.
 *
 * On QNX: native message passing (ChannelCreate / ConnectAttach / MsgSend / MsgReceive / MsgReply)
 *         between a parent (server) and a forked child (client) running on the SAME target.
 * Elsewhere: POSIX socketpair ping-pong, reported as mechanism=posix_socketpair (NOT QNX IPC).
 * The client records one round-trip time per iteration and writes them to --out after the loop.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/wait.h>
#include <sys/utsname.h>
#ifdef __QNXNTO__
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#else
#include <sys/socket.h>
#endif

static int64_t now_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (int64_t)t.tv_sec * 1000000000LL + t.tv_nsec; }

int main(int argc, char **argv) {
    long iters = 2000; size_t size = 64; const char *out = "ipc.csv";
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--iterations") && i + 1 < argc) iters = atol(argv[++i]);
        else if (!strcmp(argv[i], "--size") && i + 1 < argc) size = (size_t)atol(argv[++i]);
        else if (!strcmp(argv[i], "--out") && i + 1 < argc) out = argv[++i];
        else { fprintf(stderr, "usage: %s [--iterations N] [--size BYTES] [--out file.csv]\n", argv[0]); return 2; }
    }
    if (iters < 10 || size < 4 || size > 65536) { fprintf(stderr, "invalid arguments\n"); return 2; }
    int64_t *rtt = calloc((size_t)iters, sizeof(int64_t));
    uint8_t *buf = calloc(1, size + 16), *rbuf = calloc(1, size + 16);
    if (!rtt || !buf || !rbuf) { perror("calloc"); return 3; }
    int pipefd[2]; if (pipe(pipefd)) { perror("pipe"); return 3; } /* child -> parent: number of completed iterations */
    const char *mech;
#ifdef __QNXNTO__
    mech = "qnx_native_msg";
    int chid = ChannelCreate(0);
    if (chid == -1) { perror("ChannelCreate"); return 4; }
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 4; }
    if (pid == 0) { /* client */
        int coid = ConnectAttach(0, getppid(), chid, _NTO_SIDE_CHANNEL, 0);
        if (coid == -1) { perror("ConnectAttach"); _exit(5); }
        uint16_t *type = (uint16_t *)buf; long k;
        for (k = 0; k < iters; k++) {
            *type = _IO_MAX + 1; int64_t t0 = now_ns();
            if (MsgSend(coid, buf, size, rbuf, size) == -1) { perror("MsgSend"); break; }
            rtt[k] = now_ns() - t0;
        }
        *type = _IO_MAX + 2; MsgSend(coid, buf, size, rbuf, size); /* quit message */
        if (write(pipefd[1], &k, sizeof k) < 0) {}
        FILE *f = fopen(out, "w"); if (!f) { perror("fopen"); _exit(6); }
        fprintf(f, "# pocketlink_ipc_v1\n# mechanism=%s\n# compiled_for=QNX\n# msg_size=%zu\n# iterations=%ld\niter,rtt_ns\n", mech, size, k);
        for (long j = 0; j < k; j++) fprintf(f, "%ld,%lld\n", j, (long long)rtt[j]);
        fclose(f); _exit(0);
    }
    for (;;) { /* server */
        int rcvid = MsgReceive(chid, buf, size + 16, NULL);
        if (rcvid <= 0) { if (rcvid == -1 && errno == EINTR) continue; break; }
        uint16_t type = *(uint16_t *)buf;
        if (type == _IO_MAX + 2) { MsgReply(rcvid, 0, NULL, 0); break; }
        MsgReply(rcvid, 0, buf, size);
    }
    int st; waitpid(pid, &st, 0);
#else
    mech = "posix_socketpair";
    int sv[2]; if (socketpair(AF_UNIX, SOCK_STREAM, 0, sv)) { perror("socketpair"); return 4; }
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 4; }
    if (pid == 0) {
        close(sv[1]); /* child keeps only its own end */
        long k;
        for (k = 0; k < iters; k++) {
            int64_t t0 = now_ns(); size_t off = 0;
            if (write(sv[0], buf, size) != (ssize_t)size) break;
            while (off < size) { ssize_t r = read(sv[0], rbuf + off, size - off); if (r <= 0) goto done; off += (size_t)r; }
            rtt[k] = now_ns() - t0;
        }
done:   close(sv[0]);
        if (write(pipefd[1], &k, sizeof k) < 0) {}
        FILE *f = fopen(out, "w"); if (!f) { perror("fopen"); _exit(6); }
        fprintf(f, "# pocketlink_ipc_v1\n# mechanism=%s\n# compiled_for=NOT_QNX\n# msg_size=%zu\n# iterations=%ld\niter,rtt_ns\n", mech, size, k);
        for (long j = 0; j < k; j++) fprintf(f, "%ld,%lld\n", j, (long long)rtt[j]);
        fclose(f); _exit(0);
    }
    close(sv[0]); /* parent keeps only the server end so EOF is observed when the client exits */
    for (;;) { size_t off = 0; while (off < size) { ssize_t r = read(sv[1], rbuf + off, size - off); if (r <= 0) goto srv_end; off += (size_t)r; } if (write(sv[1], rbuf, size) != (ssize_t)size) break; }
srv_end:
    close(sv[1]);
    int st; waitpid(pid, &st, 0);
#endif
    long completed = 0; if (read(pipefd[0], &completed, sizeof completed) != (ssize_t)sizeof completed) completed = -1;
    struct utsname u; uname(&u);
    printf("result_file=%s\nmechanism=%s\niterations_completed=%ld\nmsg_size=%zu\nos=%s\nmachine=%s\nchild_exit=%d\n", out, mech, completed, size, u.sysname, u.machine, WIFEXITED(st) ? WEXITSTATUS(st) : -1);
    return (WIFEXITED(st) && WEXITSTATUS(st) == 0 && completed == iters) ? 0 : 1;
}
