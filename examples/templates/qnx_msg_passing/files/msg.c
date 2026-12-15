#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <sys/wait.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>

#define MSG_ADD (_IO_MAX + 1)
#define MSG_QUIT (_IO_MAX + 2)

typedef struct { uint16_t type; int a, b; } req_t;
typedef struct { int sum; } rep_t;

int main(void) {
    int chid = ChannelCreate(0);
    if (chid == -1) { perror("ChannelCreate"); return 1; }
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { /* client */
        int coid = ConnectAttach(0, getppid(), chid, _NTO_SIDE_CHANNEL, 0);
        if (coid == -1) { perror("ConnectAttach"); _exit(2); }
        for (int i = 0; i < 3; i++) {
            req_t rq = { MSG_ADD, i, i * 10 }; rep_t rp;
            if (MsgSend(coid, &rq, sizeof rq, &rp, sizeof rp) == -1) { perror("MsgSend"); _exit(3); }
            printf("client: %d + %d = %d\n", rq.a, rq.b, rp.sum);
        }
        req_t q = { MSG_QUIT, 0, 0 };
        MsgSend(coid, &q, sizeof q, NULL, 0);
        _exit(0);
    }
    for (;;) { /* server */
        req_t rq;
        int rcvid = MsgReceive(chid, &rq, sizeof rq, NULL);
        if (rcvid == -1) { if (errno == EINTR) continue; perror("MsgReceive"); break; }
        if (rcvid == 0) continue; /* pulse */
        if (rq.type == MSG_QUIT) { MsgReply(rcvid, 0, NULL, 0); break; }
        rep_t rp = { rq.a + rq.b };
        MsgReply(rcvid, 0, &rp, sizeof rp);
    }
    int st; waitpid(pid, &st, 0);
    return WIFEXITED(st) ? WEXITSTATUS(st) : 1;
}
