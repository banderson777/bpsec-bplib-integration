/* SPDX-License-Identifier: Apache-2.0
 * Private loopback driver. Each handle belongs to exactly one endpoint. */
#include "bplib_tcp_cla.h"
#include "bplib_ltp_cla.h"
#include "bplib_epp_cla.h"
#include <arpa/inet.h>
#include <stdio.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define HOST "127.0.0.1"
#define WAIT 5000
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "CLA trial failed at %d: %s\n", __LINE__, #x); abort(); } } while (0)

/* Hold peer and transport state for one contact. */
typedef struct {
    BPLib_TCPCLA_t tcp;
    BP_EppLink *packet;
    BP_LtpRx *rx;
    int udp;
    uint16_t port;
    unsigned node;
    bool stream, wrapped;
} Link;

/** Use distinct source and destination UDP ports, including for return traffic. */
static struct sockaddr_in address(uint16_t port)
{
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(port),
                            .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    return a;
}

/** Adopt an established stream or bind one packet endpoint. */
Link *pair_open(const char *mode, unsigned node, unsigned peer, uint16_t port, bool tx, int fd)
{
    Link *l = calloc(1, sizeof(*l));
    CHECK(l);
    l->udp = -1;
    l->node = node;
    l->port = port;
    l->wrapped = !strcmp(mode, "ltpepp");
    l->stream = fd >= 0;
    if (l->stream) {
        bool v4 = !strcmp(mode, "v4");
        char id[32];
        snprintf(id, sizeof(id), "ipn:%u.0", node);
        CHECK(v4 || !strcmp(mode, "stcp"));
        CHECK(BPLib_TCPCLA_InitConfig(&l->tcp, BP_LTP_MAX, 0,
              v4 ? BPLib_TCPCLA_TCPCLV4 : BPLib_TCPCLA_STCP, id, getenv("PAIR_WIDE") ? BP_LTP_MAX : 512, BP_LTP_MAX, 0) == BPLIB_SUCCESS);
        CHECK(BPLib_TCPCLA_Attach(&l->tcp, fd) == BPLIB_SUCCESS);
        if (v4) CHECK(BPLib_TCPCLA_SessionStart(&l->tcp, tx, WAIT) == BPLIB_SUCCESS);
    } else if (!strcmp(mode, "epp")) {
        l->packet = BP_EppOpen(HOST, port - tx, HOST, port - !tx);
        CHECK(l->packet);
    } else if (!strcmp(mode, "udp")) {
        struct sockaddr_in local = address(port - tx), remote = address(port - !tx);
        l->udp = socket(AF_INET, SOCK_DGRAM, 0);
        CHECK(l->udp >= 0);
        CHECK(!bind(l->udp, (struct sockaddr *)&local, sizeof(local)));
        CHECK(!connect(l->udp, (struct sockaddr *)&remote, sizeof(remote)));
    } else {
        CHECK(l->wrapped || !strcmp(mode, "ltp"));
        if (!tx) {
            l->rx = (l->wrapped ? BP_LtpOpenEpp : BP_LtpOpen)(HOST, port, HOST, peer);
            CHECK(l->rx);
            if (getenv("PAIR_STREAM")) {
                BP_LtpOptions options = BP_LTP_DEFAULTS;
                options.sessions = 4;
                CHECK(!BP_LtpConfigure(l->rx, &options));
            }
        }
    }
    return l;
}

/** Transport completion is independent of the signed BP acknowledgment. */
void pair_send(Link *l, const uint8_t *data, size_t n)
{
    CHECK(n && n <= BP_LTP_MAX);
    if (l->stream) CHECK(BPLib_TCPCLA_Send(&l->tcp, data, n, WAIT) == BPLIB_SUCCESS);
    else if (l->packet) CHECK(!BP_EppSend(l->packet, data, n));
    else if (l->udp >= 0) CHECK(send(l->udp, data, n, 0) == (ssize_t)n);
    else CHECK(!(l->wrapped ? BP_LtpSendEpp : BP_LtpSend)(HOST, l->port, l->node, data, n, 1000));
}

/** Diagnostic counterpart to BP_EppSend. The Rust fixture supplies its
 * own header, connected socket and borrowed frame, without concatenating. */
void pair_vector(int fd, const uint8_t *header, size_t h, const uint8_t *data, size_t n)
{
    CHECK(h && h <= 8 && n && n <= BP_LTP_MAX);
    struct iovec vec[] = {{(void *)header, h}, {(void *)data, n}};
    struct msghdr msg = {.msg_iov = vec, .msg_iovlen = 2};
    CHECK(sendmsg(fd, &msg, 0) == (ssize_t)(h + n));
}

/** Borrow one bounded window from the line-rate fixture. */
unsigned pair_window(Link *l, const BP_LtpFrame *frames, unsigned count)
{
    unsigned repeats;
    CHECK(!l->stream && !l->packet && l->udp < 0 && !l->rx && count == 4);
    CHECK(!BP_LtpSendWindow(l->wrapped, HOST, l->port, l->node, frames, count, 1000, &repeats));
    return repeats;
}

/** Only the owner may block. Protocol deadlines shorten the LTP wait. */
int pair_wait(Link *l, unsigned wait_ms)
{
    if (l->packet) return BP_EppWait(l->packet, wait_ms);
    return BP_LtpWait(l->rx, wait_ms);
}

/** Deliver directly from the validated packet buffer, in submission order. */
int pair_drain(Link *l, unsigned budget, BP_EppAdmit admit, void *context)
{
    return BP_EppDrain(l->packet, budget, admit, context);
}

/** Return zero for an idle packet induct. The outer process bounds blocking calls. */
size_t pair_receive(Link *l, uint8_t *buf, size_t cap)
{
    size_t n = 0;
    if (l->stream) {
        CHECK(BPLib_TCPCLA_Receive(&l->tcp, buf, cap, &n, WAIT) == BPLIB_SUCCESS);
    } else if (l->udp >= 0) {
        ssize_t count = recv(l->udp, buf, cap, MSG_TRUNC);
        CHECK(count > 0 && (size_t)count <= cap);
        n = count;
    } else {
        int count = l->packet ? BP_EppPoll(l->packet, buf, cap) : BP_LtpPollBurst(l->rx, buf, cap);
        CHECK(count >= 0);
        if (count && l->rx) BP_LtpFinish(l->rx, 1);
        n = count;
    }
    return n;
}

/** Drop the socket and any protocol state owned by this endpoint. */
void pair_close(Link *l)
{
    if (l->stream) BPLib_TCPCLA_Destroy(&l->tcp);
    if (l->rx) BP_LtpClose(l->rx);
    if (l->packet) BP_EppClose(l->packet);
    if (l->udp >= 0) close(l->udp);
    free(l);
}
