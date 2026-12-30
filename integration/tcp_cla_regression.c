#include "bplib_tcp_cla.h"
#undef NDEBUG
#include <assert.h>
#include <signal.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

/** Create and attach an isolated pair of connected test sockets, optionally with TCPCLv4 state. */
static void pair(BPLib_TCPCLA_t *a, BPLib_TCPCLA_t *b, bool v4)
{
    int sockets[2];
    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, sockets) == 0);
    assert(BPLib_TCPCLA_InitConfig(a, 64, 0, v4 ? BPLib_TCPCLA_TCPCLV4 : BPLib_TCPCLA_STCP,
                                   "ipn:1.0", 4, 64, 0) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_InitConfig(b, 64, 0, a->Protocol, "ipn:2.0", 4, 64, 0) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Attach(a, sockets[0]) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Attach(b, sockets[1]) == BPLIB_SUCCESS);
    a->SessionReady = b->SessionReady = v4;
}

/** Write an exact test frame directly to the peer socket to exercise parser edge cases. */
static void raw(BPLib_TCPCLA_t *c, const void *data, size_t size)
{
    assert(write(c->SocketFd, data, size) == (ssize_t)size);
}

/** Verify multipart length, exact final boundary, item type and flags. */
static void transfer_length(void)
{
    for (unsigned trial = 0; trial < 11; ++trial)
    {
        BPLib_TCPCLA_t a, b;
        pair(&a, &b, true);
        uint8_t data[] = {
            1,2, 0,0,0,0,0,0,0,1, 0,0,0,13,
            0,0,1,0,8, 0,0,0,0,0,0,0,5,
            0,0,0,0,0,0,0,3,'a','b','c',
            1,1, 0,0,0,0,0,0,0,1, 0,0,0,0,0,0,0,2,'d','e'
        };
        switch (trial) {
            case 1: data[14] = 1; break; /* recognized critical item */
            case 2: data[26] = 4; break;
            case 3: data[26] = 6; break;
            case 4: data[26] = 3; break;
            case 5: data[26] = 0; break;
            case 6: data[26] = 65; break;
            case 7: data[13] = 26; break;
            case 8: data[14] = 2; break;
            case 9: data[16] = 9; break;
            case 10: data[18] = 7; break;
        }
        raw(&a, data, sizeof(data));
        char out[64]; size_t size = 0;
        BPLib_Status_t status = BPLib_TCPCLA_Receive(&b, out, sizeof(out), &size, 100);
        if (trial <= 1) assert(status == BPLIB_SUCCESS && size == 5 && !memcmp(out, "abcde", 5));
        else assert(status != BPLIB_SUCCESS && !size && !b.PendingCount);
        BPLib_TCPCLA_Destroy(&a);
        BPLib_TCPCLA_Destroy(&b);
    }
}

/* CCSDS 734.20-O-1 section 3.6. Exercise the encoded-byte transport
 * boundary independently of mission-specific bundle parsing and storage. */
enum { ENCODED_LIMIT = 10 * 1024 * 1024 };
struct limit_sink { BPLib_TCPCLA_t link; uint8_t *data; };

/* Set up the receive-side size limit for the regression. */
static void *receive_limit(void *arg)
{
    struct limit_sink *sink = arg;
    size_t n = 0;
    assert(BPLib_TCPCLA_SessionStart(&sink->link, false, 10000) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Receive(&sink->link, sink->data, ENCODED_LIMIT, &n, 10000) == BPLIB_SUCCESS);
    assert(n == ENCODED_LIMIT);
    return NULL;
}

/* Check the limit on the complete encoded transfer. */
static void encoded_limit(void)
{
    int fd[2];
    BPLib_TCPCLA_t tx;
    struct limit_sink sink;
    pthread_t thread;
    uint8_t *data = malloc(ENCODED_LIMIT + 1);
    sink.data = malloc(ENCODED_LIMIT);
    assert(data && sink.data);
    for (size_t i = 0; i <= ENCODED_LIMIT; ++i) data[i] = (uint8_t)(i ^ (i >> 13));
    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, fd) == 0);
    assert(BPLib_TCPCLA_InitConfig(&tx, ENCODED_LIMIT + 1, 0, BPLib_TCPCLA_TCPCLV4,
                                   "ipn:1.0", 65536, ENCODED_LIMIT + 1, 0) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_InitConfig(&sink.link, ENCODED_LIMIT, 0, BPLib_TCPCLA_TCPCLV4,
                                   "ipn:2.0", 32768, ENCODED_LIMIT, 0) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Attach(&tx, fd[0]) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Attach(&sink.link, fd[1]) == BPLIB_SUCCESS);
    assert(pthread_create(&thread, NULL, receive_limit, &sink) == 0);
    assert(BPLib_TCPCLA_SessionStart(&tx, true, 10000) == BPLIB_SUCCESS);
    assert(tx.TransferMru == ENCODED_LIMIT && tx.SegmentMru == 32768);
    assert(BPLib_TCPCLA_Send(&tx, data, ENCODED_LIMIT + 1, 10000) == BPLIB_BUF_LEN_ERROR);
    assert(BPLib_TCPCLA_Send(&tx, data, ENCODED_LIMIT, 10000) == BPLIB_SUCCESS);
    assert(pthread_join(thread, NULL) == 0 && memcmp(sink.data, data, ENCODED_LIMIT) == 0);
    BPLib_TCPCLA_Destroy(&tx);
    BPLib_TCPCLA_Destroy(&sink.link);
    free(sink.data);
    free(data);
}

static volatile sig_atomic_t interruptions;
/** Handle the periodic test signal and bound the number of injected interrupts. */
static void interrupt_wait(int signo)
{
    (void)signo;
    /* Bound the old implementation's retry loop so failure is prompt. */
    if (++interruptions == 50)
    {
        struct itimerval stopped = {0};
        setitimer(ITIMER_REAL, &stopped, NULL);
    }
}

/** Read monotonic milliseconds for assertions about I/O elapsed time. */
static uint64_t monotonic_ms(void)
{
    struct timespec ts;
    assert(clock_gettime(CLOCK_MONOTONIC, &ts) == 0);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

/** Check that signals do not extend finite receive and accept deadlines. */
static void interrupted_timeouts(void)
{
    struct sigaction handler = {0}, previous;
    handler.sa_handler = interrupt_wait;
    sigemptyset(&handler.sa_mask);
    assert(sigaction(SIGALRM, &handler, &previous) == 0);
    for (unsigned accepting = 0; accepting < 2; ++accepting)
    {
        BPLib_TCPCLA_t a, b;
        if (accepting)
        {
            assert(BPLib_TCPCLA_Init(&a, 64, 0) == BPLIB_SUCCESS);
            assert(BPLib_TCPCLA_Listen(&a, "127.0.0.1", 0, 1) == BPLIB_SUCCESS);
        }
        else pair(&a, &b, false);
        struct itimerval timer = {{0, 10000}, {0, 10000}}, stopped = {0};
        interruptions = 0;
        assert(setitimer(ITIMER_REAL, &timer, NULL) == 0);
        uint64_t start = monotonic_ms();
        char data[64]; size_t size;
        BPLib_Status_t status = accepting ? BPLib_TCPCLA_Accept(&a, 40) :
            BPLib_TCPCLA_Receive(&a, data, sizeof(data), &size, 40);
        uint64_t elapsed = monotonic_ms() - start;
        assert(setitimer(ITIMER_REAL, &stopped, NULL) == 0);
        assert(status == BPLIB_CLA_TIMEOUT && interruptions > 0);
        /* Wide scheduling allowance, still below the old ~540 ms behavior. */
        assert(elapsed >= 40 && elapsed < 300);
        if (!accepting)
        {
            assert(a.SocketFd != BPLIB_INVALID_SOCKET);
            raw(&b, "\0\0\0\1x", 5);
            assert(BPLib_TCPCLA_Receive(&a, data, sizeof(data), &size, 0) == BPLIB_SUCCESS);
            assert(size == 1 && data[0] == 'x');
            BPLib_TCPCLA_Destroy(&b);
        }
        else assert(a.ListenFd == BPLIB_INVALID_SOCKET);
        BPLib_TCPCLA_Destroy(&a);
    }
    assert(sigaction(SIGALRM, &previous, NULL) == 0);
    puts("PASS interrupted receive/accept preserve deadlines and zero-timeout receive works");
}

/** Distinguish resumable idle timeouts from partial transfers that close a session. */
static void timeouts(void)
{
    BPLib_TCPCLA_t a, b;
    char out[64]; size_t n;
    pair(&a, &b, false);
    assert(BPLib_TCPCLA_TryReceive(&b, out, sizeof(out), &n, 0) == BPLIB_CLA_TIMEOUT);
    assert(n == 0 && b.SocketFd != BPLIB_INVALID_SOCKET);
    assert(BPLib_TCPCLA_Send(&a, "AB", 2, 100) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_TryReceive(&b, out, sizeof(out), &n, 100) == BPLIB_SUCCESS);
    assert(n == 2 && memcmp(out, "AB", n) == 0);
    assert(BPLib_TCPCLA_Receive(&b, out, sizeof(out), &n, 10) == BPLIB_CLA_TIMEOUT);
    assert(b.SocketFd != BPLIB_INVALID_SOCKET);
    raw(&a, "\0\0", 2);
    assert(BPLib_TCPCLA_TryReceive(&b, out, sizeof(out), &n, 10) == BPLIB_CLA_TIMEOUT);
    assert(b.SocketFd == BPLIB_INVALID_SOCKET);
    assert(BPLib_TCPCLA_Receive(&b, out, sizeof(out), &n, 10) == BPLIB_APP_STATE_ERR);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    pair(&a, &b, false);
    raw(&a, "\0\0\0\4AB", 6);
    assert(BPLib_TCPCLA_Receive(&b, out, sizeof(out), &n, 10) == BPLIB_CLA_TIMEOUT);
    assert(b.SocketFd == BPLIB_INVALID_SOCKET);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    unsigned char segment[26] = {1, 3}; segment[9] = 1; segment[21] = 4;
    for (size_t prefix = 1; prefix < sizeof(segment); ++prefix)
    {
        pair(&a, &b, true); raw(&a, segment, prefix);
        assert(BPLib_TCPCLA_Receive(&b, out, sizeof(out), &n, 10) != BPLIB_SUCCESS);
        assert(b.SocketFd == BPLIB_INVALID_SOCKET && !b.SessionReady);
        BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    }
    puts("PASS idle timeout preserves stream; every partial frame closes stream");
}

/** Exercise transfer size limits and disconnected peer handling. */
static void limits_and_disconnect(void)
{
    BPLib_TCPCLA_t a, b; char out[64]; size_t n;
    pair(&a, &b, true); b.TransferMru = 4;
    unsigned char first[26] = {1,2}, last[22] = {1,1};
    first[9] = last[9] = 1; first[21] = last[17] = 4;
    raw(&a, first, sizeof(first)); raw(&a, last, sizeof(last));
    assert(BPLib_TCPCLA_Receive(&b, out, sizeof(out), &n, 100) == BPLIB_BUF_LEN_ERROR);
    assert(n == 0 && b.SocketFd == BPLIB_INVALID_SOCKET);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    pair(&a, &b, false); BPLib_TCPCLA_Destroy(&b);
    signal(SIGPIPE, SIG_DFL);
    assert(BPLib_TCPCLA_Send(&a, "x", 1, 100) != BPLIB_SUCCESS);
    assert(a.SocketFd == BPLIB_INVALID_SOCKET);
    BPLib_TCPCLA_Destroy(&a);
    puts("PASS cumulative transfer MRU; closed peer returns error without SIGPIPE");
}

/* Own the worker state for one running instance. */
typedef struct { BPLib_TCPCLA_t *cla; bool sending; int status; char data[16]; uint32_t timeout_ms; } Worker;
/** Run the selected send or receive role. Retry busy or idle receive timeouts,
 * verify delivered bytes, and save the final transport status. */
static void *worker(void *arg)
{
    Worker *w = arg; size_t n = 0;
    if (w->sending) w->status = BPLib_TCPCLA_Send(w->cla, "abcdefgh", 8, w->timeout_ms);
    else
    {
        for (unsigned i = 0; i < 4000; ++i)
        {
            w->status = BPLib_TCPCLA_TryReceive(w->cla, w->data, sizeof(w->data), &n, 0);
            if (w->status != BPLIB_CLA_TIMEOUT) break;
            struct timespec pause = {0, 1000000}; nanosleep(&pause, NULL);
        }
        if (w->status == BPLIB_SUCCESS) assert(n == 8 && memcmp(w->data, "abcdefgh", 8) == 0);
    }
    return NULL;
}

/** Exercise dispatch while both peers send and acknowledge transfers. */
static void concurrent(void)
{
    for (unsigned run = 0; run < 50; ++run)
    {
        BPLib_TCPCLA_t a, b; pair(&a, &b, true);
        char scratch[8];
        size_t received;
        assert(BPLib_TCPCLA_TryReceive(&a, scratch, sizeof(scratch), &received, 0) == BPLIB_CLA_TIMEOUT);
        assert(received == 0 && a.SessionReady);
        Worker workers[4] = {{.cla=&a,.sending=true}, {.cla=&b,.sending=true},
                             {.cla=&a}, {.cla=&b}};
        pthread_t threads[4];
        /* Wait until A owns its dispatcher and has actually sent a segment.
         * No receiver can then take an idle lock needed by both senders.
         * The test runner bounds deadlocks; scheduler delays must not trigger
         * the production partial-frame timeout in this successful-transfer case. */
        assert(pthread_create(&threads[0], NULL, worker, &workers[0]) == 0);
        struct pollfd peer = {.fd = b.SocketFd, .events = POLLIN};
        assert(poll(&peer, 1, -1) == 1 && (peer.revents & POLLIN));
        assert(BPLib_TCPCLA_TryReceive(&a, scratch, sizeof(scratch), &received, 0) == BPLIB_CLA_TIMEOUT);
        for (unsigned i = 1; i < 4; ++i) assert(pthread_create(&threads[i], NULL, worker, &workers[i]) == 0);
        for (unsigned i = 0; i < 4; ++i)
        { assert(pthread_join(threads[i], NULL) == 0); assert(workers[i].status == BPLIB_SUCCESS); }
        BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    }
    puts("PASS 50 simultaneous bidirectional transfers with concurrent ingress/egress");
}

enum duplex_case { CONSUME_DURING_SEND, PEER_DISCONNECT, INGRESS_DEADLINE };

/** Delay the peer's ACK for one legitimate forward transfer. More than four reverse
 * transfers must cross that same session in FIFO order before the ACK is released.
 * Verify acknowledged data remains readable after a wire failure. */
static void duplex_backpressure(enum duplex_case scenario)
{
    BPLib_TCPCLA_t a, b;
    pair(&a, &b, true);
    a.SegmentMru = b.SegmentMru = 64;
    Worker forward = {.cla=&a, .sending=true, .timeout_ms= scenario == INGRESS_DEADLINE ? 1500u : 0u};
    pthread_t sender;
    assert(pthread_create(&sender, NULL, worker, &forward) == 0);
    uint8_t frame[30], ack[18] = {2, 3};
    size_t read_size = 0;
    while (read_size < sizeof(frame))
    {
        struct pollfd fd = {.fd=b.SocketFd, .events=POLLIN};
        assert(poll(&fd, 1, 2000) == 1 && (fd.revents & POLLIN));
        ssize_t count = recv(b.SocketFd, frame+read_size, sizeof(frame)-read_size, 0);
        assert(count > 0);
        read_size += (size_t)count;
    }
    assert(frame[0] == 1 && frame[1] == 3 && frame[21] == 8);
    memcpy(ack + 2, frame + 2, 8);
    ack[17] = 8;
    for (uint8_t i=0; i<4; ++i)
        assert(BPLib_TCPCLA_Send(&b, &i, 1, 1000) == BPLIB_SUCCESS);
    bool consume = scenario == CONSUME_DURING_SEND;
    if (scenario == INGRESS_DEADLINE)
    {
        uint8_t fifth_byte = 4;
        assert(BPLib_TCPCLA_Send(&b, &fifth_byte, 1, 3000) != BPLIB_SUCCESS);
        assert(pthread_join(sender, NULL) == 0 && forward.status == BPLIB_CLA_TIMEOUT);
    }
    if (scenario == PEER_DISCONNECT)
    {
        /* Four acknowledged transfers must survive a peer close during Send. */
        BPLib_TCPCLA_Close(&b);
        assert(pthread_join(sender, NULL) == 0 && forward.status != BPLIB_SUCCESS);
    }
    pthread_t fifth;
    Worker reverse = {.cla=&b,.sending=true};
    if (consume) assert(pthread_create(&fifth, NULL, worker, &reverse) == 0);
    for (uint8_t i=0; i<4; ++i)
    {
        uint8_t value = 255;
        size_t size = 0;
        assert(BPLib_TCPCLA_TryReceive(&a, &value, 1, &size, 1000) == BPLIB_SUCCESS);
        assert(size == 1 && value == i);
    }
    if (consume)
    {
        assert(pthread_join(fifth,NULL)==0 && reverse.status==BPLIB_SUCCESS);
        char out[8]; size_t size = 0;
        assert(BPLib_TCPCLA_TryReceive(&a,out,sizeof(out),&size,1000)==BPLIB_SUCCESS);
        assert(size==8 && !memcmp(out,"abcdefgh",8));
        raw(&b,ack,sizeof(ack));
        assert(pthread_join(sender,NULL)==0 && forward.status==BPLIB_SUCCESS);
    }
    BPLib_TCPCLA_Destroy(&a);
    BPLib_TCPCLA_Destroy(&b);
}

/** Delay the receive worker to model a peer serviced on a later wakeup. */
static void *delayed_receiver(void *arg)
{
    struct timespec pause = {0, 60000000};
    nanosleep(&pause, NULL);
    return worker(arg);
}

/** Verify the sender can complete when its peer dispatches the ACK later. */
static void delayed_ack(void)
{
    BPLib_TCPCLA_t a, b; pair(&a, &b, true);
    Worker receiver = {.cla = &b};
    pthread_t thread;
    assert(pthread_create(&thread, NULL, delayed_receiver, &receiver) == 0);
    /* Peer dispatch may start on a later task wakeup, after a queue poll budget. */
    assert(BPLib_TCPCLA_Send(&a, "abcdefgh", 8, 1000) == BPLIB_SUCCESS);
    assert(pthread_join(thread, NULL) == 0 && receiver.status == BPLIB_SUCCESS);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    puts("PASS TCPCL ACK may arrive after a later peer task wakeup");
}

/** Check RFC 9174 §6.1 with a reserved flag, an unsolicited reply, an
 * incomplete reason and a termination in place of a transfer ACK. */
static void peer_session_end(void)
{
    for (unsigned mode = 0; mode < 4; ++mode)
    {
        BPLib_TCPCLA_t a, b;
        pair(&a, &b, true);
        const uint8_t term[] = {5, mode == 1 ? 1 : 0x80, 3};
        const uint8_t reply[] = {5, 1, 3};
        raw(&b, term, mode == 2 ? 2 : sizeof(term));
        uint8_t buf[64];
        size_t size = 0;
        if (mode == 3)
        {
            assert(BPLib_TCPCLA_Send(&a, "x", 1, 500) == BPLIB_APP_STATE_ERR);
            /* One complete segment including empty extension length and data. */
            assert(recv(b.SocketFd, buf, 23, MSG_WAITALL) == 23);
            assert(buf[0] == 1 && buf[22] == 'x');
        }
        else
        {
            BPLib_Status_t rc = BPLib_TCPCLA_Receive(&a, buf, sizeof(buf), &size, 100);
            assert(rc == (mode == 2 ? BPLIB_CLA_TIMEOUT : BPLIB_APP_STATE_ERR));
            assert(size == 0);
        }
        assert(a.SocketFd == BPLIB_INVALID_SOCKET && !a.SessionReady);
        if (mode == 0 || mode == 3)
        {
            assert(recv(b.SocketFd, buf, sizeof(reply), MSG_WAITALL) == sizeof(reply));
            assert(memcmp(buf, reply, sizeof(reply)) == 0);
        }
        assert(recv(b.SocketFd, buf, 1, 0) == 0);
        BPLib_TCPCLA_Destroy(&a);
        BPLib_TCPCLA_Destroy(&b);
    }
    puts("PASS TCPCL peer termination replies and interrupted transfer");
}

/** Exercise the adapter lifecycle through setup errors and cleanup. */
static void startup_cleanup(void)
{
    BPLib_TCPCLA_t a, b;
    assert(BPLib_TCPCLA_Init(&a, 64, 0) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Listen(&a, "127.0.0.1", 0, 1) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_Accept(&a, 10) == BPLIB_CLA_TIMEOUT);
    assert(a.ListenFd == BPLIB_INVALID_SOCKET);
    assert(BPLib_TCPCLA_Listen(&a, "127.0.0.1", 0, 1) == BPLIB_SUCCESS);
    BPLib_TCPCLA_Destroy(&a);
    pair(&a, &b, true); raw(&b, "bad!!!", 6);
    assert(BPLib_TCPCLA_SessionStart(&a, false, 100) != BPLIB_SUCCESS);
    assert(a.SocketFd == BPLIB_INVALID_SOCKET && !a.SessionReady);
    a.SegmentMru = 1; a.TransferMru = 2; a.NextTransferId = 99;
    BPLib_TCPCLA_Close(&a);
    assert(a.SegmentMru == 4 && a.TransferMru == 64 && a.NextTransferId == 1);
    assert(BPLib_TCPCLA_Listen(&a, "127.0.0.1", 0, 1) == BPLIB_SUCCESS);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    puts("PASS failed accept/handshake clean up, allow retry, and restore configured limits");
}

/** Only explicitly selected ION streams may consume zero-length keepalives. */
static void ion_stcp(void)
{
    BPLib_TCPCLA_t a, b;
    char buf[64];
    size_t n = 0;
    const char zeros[33 * 4] = {0};
    pair(&a, &b, false);
    raw(&b, zeros, 8);
    assert(BPLib_TCPCLA_Send(&b, "abc", 3, 100) == BPLIB_SUCCESS);
    assert(BPLib_TCPCLA_ReceiveIonStcp(&a, buf, sizeof(buf), &n, 100) == BPLIB_SUCCESS);
    assert(n == 3 && !memcmp(buf, "abc", 3));
    raw(&b, zeros, 4);
    assert(BPLib_TCPCLA_ReceiveIonStcp(&a, buf, sizeof(buf), &n, 20) == BPLIB_CLA_TIMEOUT);
    assert(!n && a.SocketFd != BPLIB_INVALID_SOCKET);
    raw(&b, zeros, 4);
    assert(BPLib_TCPCLA_Receive(&a, buf, sizeof(buf), &n, 100) == BPLIB_BUF_LEN_ERROR);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    pair(&a, &b, false);
    raw(&b, zeros, sizeof(zeros));
    assert(BPLib_TCPCLA_ReceiveIonStcp(&a, buf, sizeof(buf), &n, 100) == BPLIB_BUF_LEN_ERROR);
    assert(!n);
    BPLib_TCPCLA_Destroy(&a); BPLib_TCPCLA_Destroy(&b);
    puts("PASS ION STCP keepalive, strict default and bounded wait");
}

/** Run timeout, bounds, dispatch, and connection lifecycle regressions. */
int main(void)
{
    encoded_limit(); transfer_length(); ion_stcp(); interrupted_timeouts(); timeouts(); limits_and_disconnect(); concurrent(); duplex_backpressure(CONSUME_DURING_SEND); duplex_backpressure(PEER_DISCONNECT);
    duplex_backpressure(INGRESS_DEADLINE); delayed_ack(); startup_cleanup(); peer_session_end();
    return 0;
}
