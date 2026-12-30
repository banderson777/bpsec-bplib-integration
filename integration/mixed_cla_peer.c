/* SPDX-License-Identifier: Apache-2.0
 * Loopback test process for demo/test_mixed_cla.py. The supervisor assigns
 * one ingress and one egress. Only the source and sink have BSL keys. */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "bplib_tcp_cla.h"
#include "bplib_ltp_cla.h"
#include "bplib_epp_cla.h"
#include "bplib_bsl_security.h"
#include <arpa/inet.h>
#include <poll.h>
#include <errno.h>
#include <pthread.h>
#include <semaphore.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>

#define HOST "127.0.0.1"
#define LIMIT BP_LTP_MAX
#define WAIT_MS 30000
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

/* Hold peer and transport state for one contact. */
typedef struct {
    BPLib_TCPCLA_t tcp;
    BP_EppLink *packet;
    BP_LtpRx *rx;
    unsigned budget, wait_ms;
    bool stream, v4, wrapped, active, udp;
    int fd;
    uint16_t port;
    unsigned node;
    bool ion_stcp;
} Link;

/** Require a bounded decimal setting before announcing the induct. */
static unsigned setting(const char *name, unsigned fallback, unsigned limit)
{
    const char *value = getenv(name);
    if (!value) return fallback;
    CHECK(*value && strspn(value, "0123456789") == strlen(value));
    unsigned long n = strtoul(value, NULL, 10);
    CHECK(n && n <= limit);
    return (unsigned)n;
}

/** Apply an optional CPU for this peer without escaping its inherited mask. */
static void place_peer(void)
{
    const char *value = getenv("BPLTP_CPU");
    if (!value) return;
    CHECK(*value && strspn(value, "0123456789") == strlen(value));
    unsigned long cpu = strtoul(value, NULL, 10);
    cpu_set_t mask;
    CHECK(cpu < CPU_SETSIZE);
    CHECK(!sched_getaffinity(0, sizeof(mask), &mask) && CPU_ISSET(cpu, &mask));
    CPU_ZERO(&mask);
    CPU_SET(cpu, &mask);
    CHECK(!sched_setaffinity(0, sizeof(mask), &mask));
}

/* Read monotonic milliseconds for elapsed-time measurements. */
static uint64_t monotonic_ms(void)
{
    struct timespec now;
    CHECK(clock_gettime(CLOCK_MONOTONIC, &now) == 0);
    return (uint64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

/** Bind each induct before announcing readiness. The adjacent port belongs
 * to the upstream sender on a managed EPP channel. */
static void setup(Link *l, const char *mode, unsigned node, unsigned base, bool active, bool reverse)
{
    l->node = node;
    l->active = active;
    unsigned next = reverse ? node - 1 : (node == 28 ? 50 : node + 1);
    l->ion_stcp = reverse ? node == 12 : node == 17;
    l->port = base + 2 * (active ? next : node);
    l->v4 = !strcmp(mode, "v4");
    l->stream = l->v4 || !strcmp(mode, "stcp");
    l->wrapped = !strcmp(mode, "ltpepp");
    l->udp = !strcmp(mode, "udp");
    if (l->udp) {
        struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(l->port),
                                      .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
        l->fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
        CHECK(l->fd >= 0);
        CHECK(__extension__ (active ? connect : bind)(l->fd, (struct sockaddr *)&address, sizeof(address)) == 0);
    } else if (l->stream) {
        char id[32];
        snprintf(id, sizeof(id), "ipn:%u.0", node);
        CHECK(BPLib_TCPCLA_InitConfig(&l->tcp, LIMIT, 0,
              l->v4 ? BPLib_TCPCLA_TCPCLV4 : BPLib_TCPCLA_STCP, id, getenv("LAB_HDTN_V4") ? 8192 : 512, LIMIT, 0) == BPLIB_SUCCESS);
        if (!active) CHECK(BPLib_TCPCLA_Listen(&l->tcp, HOST, l->port, 1) == BPLIB_SUCCESS);
    } else if (!strcmp(mode, "epp")) {
        l->packet = BP_EppOpen(HOST, l->port - active, HOST, l->port - !active);
        CHECK(l->packet);
    } else if (l->wrapped || !strcmp(mode, "ltp")) {
        if (!active) {
            l->rx = (l->wrapped ? BP_LtpOpenEpp : BP_LtpOpen)(HOST, l->port, HOST, reverse ? node + 1 : node - 1);
            CHECK(l->rx);
            l->budget = setting("BPLTP_RX_BUDGET", 32, 32);
            l->wait_ms = setting("BPLTP_RX_WAIT_MS", 1000, WAIT_MS);
            BP_LtpOptions options = BP_LTP_DEFAULTS;
            options.sessions = setting("BPLTP_RX_SESSIONS", 2, 16);
            if (options.sessions != 2) CHECK(!BP_LtpConfigure(l->rx, &options));
        }
    } else CHECK(!strcmp(mode, "file"));
}

/** Establish TCP once for the entire batch. */
static void connect_link(Link *l)
{
    if (!l->stream) return;
    CHECK((l->active ? BPLib_TCPCLA_Connect(&l->tcp, HOST, l->port, WAIT_MS)
                     : BPLib_TCPCLA_Accept(&l->tcp, WAIT_MS)) == BPLIB_SUCCESS);
    if (l->v4) CHECK(BPLib_TCPCLA_SessionStart(&l->tcp, l->active, WAIT_MS) == BPLIB_SUCCESS);
}

/** Receive one complete BPv7 frame using the selected production CLA. */
static size_t receive_link(Link *l, uint8_t *buf)
{
    if (l->udp) {
        struct pollfd event = {.fd = l->fd, .events = POLLIN};
        CHECK(poll(&event, 1, WAIT_MS) == 1);
        ssize_t n = recv(l->fd, buf, LIMIT, MSG_TRUNC);
        CHECK(n > 0 && (size_t)n <= LIMIT);
        return (size_t)n;
    }
    if (l->stream) {
        size_t size = 0;
        BPLib_Status_t status = (!l->v4 && l->ion_stcp ? BPLib_TCPCLA_ReceiveIonStcp : BPLib_TCPCLA_Receive)(
            &l->tcp, buf, LIMIT, &size, WAIT_MS);
        CHECK(status == BPLIB_SUCCESS);
        return size;
    }
    const uint64_t end = monotonic_ms() + WAIT_MS;
    while (monotonic_ms() < end) {
        int n = l->packet ? BP_EppPoll(l->packet, buf, LIMIT) :
                            BP_LtpPollLimited(l->rx, buf, LIMIT, l->budget);
        CHECK(n >= 0);
        if (n) {
            if (l->rx) BP_LtpFinish(l->rx, 1);
            return (size_t)n;
        }
        if (l->rx) {
            uint64_t now = monotonic_ms();
            if (now >= end) break;
            unsigned left = (unsigned)(end - now);
            CHECK(BP_LtpWait(l->rx, left < l->wait_ms ? left : l->wait_ms) >= 0);
        } else {
            uint64_t now = monotonic_ms();
            if (now >= end) break;
            CHECK(BP_EppWait(l->packet, (unsigned)(end - now)) >= 0);
        }
    }
    CHECK(0);
    return 0;
}

/** Wait for the transport result before advancing the test count. */
static void send_link(Link *l, uint8_t *buf, size_t n)
{
    if (l->udp) CHECK(send(l->fd, buf, n, 0) == (ssize_t)n);
    else if (l->stream) CHECK(BPLib_TCPCLA_Send(&l->tcp, buf, n, WAIT_MS) == BPLIB_SUCCESS);
    else if (l->packet) CHECK(!BP_EppSend(l->packet, buf, n));
    else CHECK(!(l->wrapped ? BP_LtpSendEpp : BP_LtpSend)(HOST, l->port, l->node, buf, n, 1000));
}

/** Read a bounded fixture or endpoint key from the private working directory. */
static size_t load(const char *path, void *buf, size_t cap)
{
    FILE *f = fopen(path, "rb");
    CHECK(f);
    size_t n = fread(buf, 1, cap, f);
    CHECK(n && fgetc(f) == EOF && !ferror(f) && !fclose(f));
    return n;
}

/** Save a private observation for byte comparison by the supervisor. */
static void save(const char *prefix, unsigned index, void *buf, size_t n)
{
    char name[48];
    snprintf(name, sizeof(name), "%s-%u", prefix, index);
    FILE *f = fopen(name, "wb");
    CHECK(f && fwrite(buf, 1, n, f) == n && !fclose(f));
}

/** Close only the handles owned by this hop. */
static void finish(Link *l)
{
    if (l->udp) close(l->fd);
    if (l->stream) BPLib_TCPCLA_Destroy(&l->tcp);
    if (l->rx) BP_LtpClose(l->rx);
    if (l->packet) BP_EppClose(l->packet);
}

/** One writer and one reader walk this ring in FIFO order. A slot belongs
 * to the receiver before read and is released only after the LTP report. */
typedef struct {
    size_t size;
    uint8_t wire[LIMIT];
} ForwardSlot;

/* Hold received blocks until forwarding capacity is available. */
typedef struct {
    Link *out;
    ForwardSlot *ring;
    unsigned capacity, count, width;
    bool timed;
    sem_t space, ready;
} ForwardQueue;

/** Retry interrupted waits without losing or inventing a credit. */
static void acquire(sem_t *sem)
{
    int status;
    do {
        status = sem_wait(sem);
    } while (status && errno == EINTR);
    CHECK(!status);
}

/* Read wall-clock nanoseconds for comparison with recorded timestamps. */
static unsigned long long realtime_ns(void)
{
    struct timespec ts;
    CHECK(!clock_gettime(CLOCK_REALTIME, &ts));
    return (unsigned long long)ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}

/** Only this worker uses the outduct. As in serial mode a CLA failure
 * fails the peer process, including a producer blocked on a full ring. */
static unsigned traffic_mode;

/* Forward queued blocks over the active LTP contact. */
static void *forward_ltp(void *arg)
{
    ForwardQueue *q = arg;
    CHECK(!BP_LtpSetThreadTraffic(traffic_mode));
    for (unsigned i = 0; i < q->count;) {
        acquire(&q->ready);
        unsigned n = 1;
        /* Probe a new contact with one session. Never wait to fill a window. */
        while (i && n < q->width && n < q->count-i) {
            if (sem_trywait(&q->ready)) {
                if (errno == EINTR) continue;
                CHECK(errno == EAGAIN);
                break;
            }
            ++n;
        }
        unsigned long long start = q->timed ? realtime_ns() : 0;
        if (q->width == 1) {
            ForwardSlot *slot = &q->ring[i % q->capacity];
            send_link(q->out, slot->wire, slot->size);
        } else {
            BP_LtpFrame frames[BP_LTP_WINDOW_MAX];
            for (unsigned j = 0; j < n; ++j) {
                ForwardSlot *slot = &q->ring[(i+j) % q->capacity];
                frames[j] = (BP_LtpFrame){slot->wire, slot->size};
            }
            unsigned repeats;
            CHECK(!BP_LtpSendWindow(q->out->wrapped, HOST, q->out->port, q->out->node,
                                    frames, n, 1000, &repeats));
            if (q->timed) printf("sessions %u %u %u %u\n", i, q->width, n, repeats);
        }
        unsigned long long end = q->timed ? realtime_ns() : 0;
        for (unsigned j = 0; j < n; ++j) {
            if (q->timed) printf("forward %u %llu %llu\n", i+j, start, end);
            CHECK(!sem_post(&q->space));
        }
        i += n;
    }
    return NULL;
}

/** Bound all accepted frames, including the active send, without polling. */
static void relay_queued(Link *in, Link *out, unsigned count, unsigned capacity, unsigned width, bool timed, bool capture)
{
    ForwardQueue q = {.out = out, .capacity = capacity, .width = width, .count = count, .timed = timed};
    q.ring = calloc(capacity, sizeof(*q.ring));
    CHECK(q.ring && !sem_init(&q.space, 0, capacity) && !sem_init(&q.ready, 0, 0));
    pthread_t worker;
    CHECK(!pthread_create(&worker, NULL, forward_ltp, &q));
    unsigned stalls = 0;
    for (unsigned i = 0; i < count; ++i) {
        if (sem_trywait(&q.space)) {
            CHECK(errno == EAGAIN || errno == EINTR);
            if (errno == EAGAIN) ++stalls;
            acquire(&q.space);
        }
        ForwardSlot *slot = &q.ring[i % capacity];
        slot->size = receive_link(in, slot->wire);
        if (timed) printf("arrival %u %llu\n", i, realtime_ns());
        if (capture) save("wire", i, slot->wire, slot->size);
        CHECK(!sem_post(&q.ready));
    }
    CHECK(!pthread_join(worker, NULL));
    if (timed) printf("queue %u %u\n", capacity, stalls);
    CHECK(!sem_destroy(&q.ready) && !sem_destroy(&q.space));
    free(q.ring);
}

/** Process one batch. The endpoint identities are fixed by the BSL lab profile. */
int main(int argc, char **argv)
{
    CHECK(argc == 7);
    unsigned node = strtoul(argv[1], NULL, 10), base = strtoul(argv[4], NULL, 10);
    unsigned count = strtoul(argv[5], NULL, 10);
    bool source = !strcmp(argv[2], "file"), sink = !strcmp(argv[3], "file");
    CHECK(node >= 10 && node <= 50 && base >= 1024 && base <= 65000 && count && count <= 100);
    bool relay = !strcmp(argv[6], "relay");
    CHECK(!relay || (!source && !sink));
    CHECK(source == (node == 10) && sink == (node == 50));
    uint8_t buf[LIMIT], transformed[LIMIT], key[64];
    if (!strcmp(argv[2], "ltp") || !strcmp(argv[3], "ltp") ||
        !strcmp(argv[2], "ltpepp") || !strcmp(argv[3], "ltpepp")) place_peer();
    Link in = {0}, out = {0};
    bool reverse = !strcmp(argv[6], "reverse");
    bool timed = reverse || !strcmp(argv[6], "timed");
    CHECK(!timed || (node >= 11 && node <= 28));
    const char *priority = getenv("BPLTP_PRIORITY");
    CHECK(!priority || !strcmp(priority, "0") || !strcmp(priority, "1"));
    traffic_mode = priority && *priority == '1' ? (reverse ? 2 : 1) : 0;
    CHECK(!BP_LtpSetThreadTraffic(traffic_mode));
    const char *slots = getenv("BPLTP_FORWARD_SLOTS");
    unsigned capacity = slots && strcmp(slots, "0") ? setting("BPLTP_FORWARD_SLOTS", 0, 64) : 0;
    unsigned width = setting("BPLTP_TX_SESSIONS", 1, BP_LTP_WINDOW_MAX);
    CHECK(width == 1 || (width <= capacity && !getenv("LAB_ION_REPORT_PORT")));
    bool queued = capacity && !source && !sink && (!strcmp(argv[3], "ltp") || !strcmp(argv[3], "ltpepp"));
    setup(&in, argv[2], node, base, false, reverse);
    setup(&out, argv[3], node, base, true, reverse);
    if (source || sink) {
        bool bib = !strcmp(argv[6], "bib");
        CHECK(bib || !strcmp(argv[6], "bcb"));
        CHECK(load("key", key, sizeof(key)) == (bib ? 64 : 32));
        CHECK(!BPLib_BSL_SecurityInitProfile(bib ? NULL : key, bib ? key : NULL, 0, false));
    }
    puts("ready");
    fflush(stdout);
    connect_link(&in);
    connect_link(&out);
    if (queued) {
        relay_queued(&in, &out, count, capacity, width, timed, !relay);
        finish(&in);
        finish(&out);
        return 0;
    }
    for (unsigned i = 0; i < count; i++) {
        char name[48];
        snprintf(name, sizeof(name), "input-%u", i);
        size_t n = source ? load(name, buf, LIMIT) : receive_link(&in, buf);
        if (timed) printf("arrival %u %llu\n", i, realtime_ns());
        if (!source && !relay) save("wire", i, buf, n);
        if (source || sink) {
            size_t m = 0;
            CHECK(!BPLib_BSL_SecurityTransform(source, buf, n, transformed, LIMIT, &m));
            CHECK(m && m <= LIMIT);
            memcpy(buf, transformed, m);
            n = m;
        }
        if (source) save("wire", i, buf, n);
        if (sink) save("output", i, buf, n);
        else send_link(&out, buf, n);
    }
    finish(&in);
    finish(&out);
    if (source || sink) BPLib_BSL_SecurityClose();
    return 0;
}
