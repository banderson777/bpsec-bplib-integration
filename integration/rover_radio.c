/* SPDX-License-Identifier: Apache-2.0
 * Linux rover LTP gateway. One serialization clock for all four duplex links.
 * The radio owns no BP or custody keys. Only loopback peers are supported. */
#define _GNU_SOURCE
#include "rover_contact.h"
#include <arpa/inet.h>
#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum { PORTS = 8, CLASSES = 3, MAP = 128, MTU = 1472, OVERHEAD = 28 };
/* Keep per-session state until the contact completes or fails. */
typedef struct {
    uint64_t engine, id;
    uint16_t port;
} Session;

/* Keep queued datagram bytes with their length. */
typedef struct {
    uint64_t arrival, due;
    unsigned link, size;
    uint16_t dest;
    unsigned char data[MTU];
} Packet;

/* Hold pending work in insertion order. */
typedef struct {
    Packet *ring;
    unsigned start, size, cap;
} Queue;

static Session table[PORTS][MAP];
static unsigned cursor[PORTS];
static struct pollfd fds[PORTS];
static const unsigned offset[] = {2,12,22,32,23,33,42,52};
static const unsigned classes[] = {0,0,1,1,1,1,2,2};
static const uint64_t engines[] = {2100000,2100001,2100010,2100011,2100011,2100012,2100020,2100021};
static unsigned base, latency[4];
static Queue queued[CLASSES], flight[4];

/* Report the configuration or I/O failure and stop the driver. */
static void fail(const char *reason)
{
    fprintf(stderr, "contact: %s\n", reason);
    exit(2);
}

/* Read the clock for the current operation. */
static uint64_t now(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) fail("clock");
    return (uint64_t)t.tv_sec*1000000000 + t.tv_nsec;
}

/* Parse a numeric setting within the supported range. */
static unsigned number(const char *s, unsigned lo, unsigned hi)
{
    if (!*s || s[strspn(s,"0123456789")]) fail("expected decimal number");
    unsigned long n = strtoul(s, NULL, 10);
    if (n < lo || n > hi) fail("parameter outside range");
    return (unsigned)n;
}

/* Allocate storage for a bounded packet queue. */
static Queue make_queue(unsigned cap)
{
    Packet *slots = calloc(cap, sizeof(Packet));
    if (!slots) fail("packet queue allocation");
    return (Queue){slots, 0, 0, cap};
}

/* Inspect the next packet without consuming it. */
static Packet *front(Queue *q)
{
    return q->size ? &q->ring[q->start] : NULL;
}

/* Retire the current packet after processing it. */
static void pop(Queue *q)
{
    q->start = (q->start + 1) % q->cap;
    --q->size;
}

/* Append the next packet subject to available capacity. */
static void push(Queue *q, const Packet *p)
{
    if (q->size >= q->cap) fail("queue accounting");
    q->ring[(q->start + q->size++) % q->cap] = *p;
}

/* Process a self-delimiting numeric value in the LTP header. */
static int sdnv(const uint8_t **p, const uint8_t *end, uint64_t *out)
{
    uint64_t n = 0;
    for (int i = 0; i < 10 && *p < end && n <= (UINT64_MAX >> 7); ++i)
    {
        uint8_t c = *(*p)++;
        n = (n << 7) | (c & 127);
        if (!(c & 128)) { *out = n; return 1; }
    }
    return 0;
}

/* Reports and cancellations must return to the originating UDP socket.
 * Each ingress port is provisioned for exactly one sender engine. */
static int route(Packet *p, uint16_t from)
{
    unsigned k = p->link;
    const uint8_t *b = p->data + 1, *end = p->data + p->size;
    uint64_t engine, id;
    if (p->size < 4 || p->data[0] > 15 || !sdnv(&b,end,&engine) ||
        !sdnv(&b,end,&id) || engine != engines[k] || b >= end) return 0;
    uint16_t target = base + offset[k];
    int reply = from == target;
    unsigned type = p->data[0];
    if (reply ? !(type == 8 || type == 13 || type == 14) :
                !(type == 0 || type == 1 || type == 3 || type == 9 || type == 12 || type == 15)) return 0;
    for (unsigned j = 0; j < MAP; ++j)
    {
        Session *s = &table[k][j];
        if (s->engine == engine && s->id == id)
        {
            if (!reply && from != s->port) return 0;
            p->dest = reply ? s->port : target;
            return 1;
        }
    }
    /* A type-1 repair uses its original session mapping. Only initial
     * data or the end-of-block checkpoint can create a mapping. */
    if (reply || (type != 0 && type != 3)) return 0;
    table[k][cursor[k]++ % MAP] = (Session){engine,id,from};
    p->dest = target;
    return 1;
}

/* Resolve the selected peer or endpoint for this exchange. */
static struct sockaddr_in endpoint(unsigned port)
{
    return (struct sockaddr_in){.sin_family=AF_INET, .sin_port=htons(port),
                               .sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
}

/* Read incoming data for the current exchange. */
static void receive(unsigned k)
{
    for (unsigned i = 0; i < 16; ++i)
    {
        Packet p = {.link=k};
        struct sockaddr_in src;
        socklen_t len = sizeof(src);
        ssize_t n = recvfrom(fds[k].fd, p.data, MTU, MSG_TRUNC | MSG_DONTWAIT,
                             (struct sockaddr *)&src, &len);
        if (n < 0)
        {
            if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) return;
            fail("receive");
        }
        p.arrival = now();
        p.size = (unsigned)n;
        Queue *q = &queued[classes[k]];
        if (n > MTU || src.sin_addr.s_addr != htonl(INADDR_LOOPBACK) ||
            !route(&p,ntohs(src.sin_port)) || q->size == q->cap)
        {
            printf("drop %u type=%u depth=%u\n",k,p.data[0],q->size);
            continue;
        }
        push(q,&p);
    }
}

/* Run the shared contact scheduler and report failure to the caller. */
int main(int argc, char **argv)
{
    if (argc != 14) fail("base gateway bit/s slots science suit command reserve earth_ms suit_ms orbit_ms command_ms fifo");
    base = number(argv[1],1024,65480);
    unsigned gateway = number(argv[2],1024,65480);
    if (base+55 >= gateway && gateway+55 >= base) fail("overlapping ports");
    uint64_t bps = number(argv[3],8000,1000000000);
    unsigned cap = number(argv[4],8,4096);
    Policy policy = {{0},number(argv[8],0,95)};
    Service state = {{0}};
    for (int i = 0; i < CLASSES; ++i)
    {
        policy.weights[i] = number(argv[5+i],1,100);
        queued[i] = make_queue(cap);
    }
    for (int i = 0; i < 4; ++i)
    {
        latency[i] = number(argv[9+i],0,60000);
        flight[i] = make_queue(cap);
    }
    unsigned fifo = number(argv[13],0,1);
    if (fifo && policy.reserve) fail("FIFO cannot reserve service");
    for (int i = 0; i < PORTS; ++i)
    {
        fds[i].fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
        fds[i].events = POLLIN;
        struct sockaddr_in addr = endpoint(gateway+offset[i]);
        if (fds[i].fd < 0 || bind(fds[i].fd,(struct sockaddr *)&addr,sizeof(addr))) fail("bind");
    }
    setvbuf(stdout,NULL,_IOLBF,0);
    puts("ready");
    uint64_t available = 0;
    for (;;)
    {
        uint64_t t = now(), wake = t + 1000000000;
        for (int i = 0; i < 4; ++i)
        {
            Packet *p;
            while ((p = front(&flight[i])) != NULL && p->due <= t)
            {
                struct sockaddr_in dst = endpoint(p->dest);
                if (sendto(fds[p->link].fd,p->data,p->size,0,(struct sockaddr *)&dst,
                           sizeof(dst)) != (ssize_t)p->size) fail("send");
                pop(&flight[i]);
            }
            if (p && p->due < wake) wake = p->due;
        }
        Heads h = {{0}};
        int oldest = -1;
        for (int i = 0; i < CLASSES; ++i)
        {
            Packet *p = front(&queued[i]);
            if (!p || flight[p->link/2].size == cap) continue;
            h.bytes[i] = p->size+OVERHEAD;
            if (oldest < 0 || p->arrival < front(&queued[oldest])->arrival) oldest = i;
        }
        if (oldest >= 0 && t >= available)
        {
            int k = oldest;
            if (!fifo)
            {
                Decision d = rover_select(state,h,policy);
                if (d.selected < 0 || d.selected >= CLASSES || !h.bytes[d.selected]) fail("scheduler");
                k = d.selected;
                state = d.state;
            }
            Packet *p = front(&queued[k]);
            t = now();
            available = t + ((uint64_t)h.bytes[k]*8000000000ULL + bps-1)/bps;
            p->due = available + (uint64_t)latency[p->link/2]*1000000;
            printf("tx %u %u %llu %llu %u %u %u\n",p->link,h.bytes[k],
                   (unsigned long long)t,(unsigned long long)(t-p->arrival),
                   queued[0].size,queued[1].size,queued[2].size);
            push(&flight[p->link/2],p);
            pop(&queued[k]);
            continue;
        }
        if (oldest >= 0 && available < wake) wake = available;
        t = now();
        uint64_t ns = wake > t ? wake-t : 0;
        struct timespec timeout = {ns/1000000000,ns%1000000000};
        int rc = ppoll(fds,PORTS,&timeout,NULL);
        if (rc < 0 && errno != EINTR) fail("poll");
        if (rc > 0)
            for (unsigned i = 0; i < PORTS; ++i)
                if (fds[i].revents & POLLIN) receive(i);
    }
}
