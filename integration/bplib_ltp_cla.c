#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
/* SPDX-License-Identifier: Apache-2.0
 * RFC 5326 sections 3 and 6. Bounded all-red BP profile.
 * No wire struct casts. Bound every SDNV and require exact datagram lengths.
 */
#include "bplib_ltp_cla.h"
#include "bplib_ltp_priority.h"
#ifdef BPNODE_ENABLE_EPP
#include "bplib_epp_cla.h"
#endif
#include <arpa/inet.h>
#include <errno.h>
#include <limits.h>
#include <poll.h>
#include <fcntl.h>
#include <sys/epoll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <stdatomic.h>
#include <time.h>
#include <unistd.h>

enum { DATA = 0, REPAIR = 1, RED = 3, REPORT = 8, ACK = 9,
       CS = 12, CAS = 13, CR = 14, CAR = 15, HEADER = 96, CLAIMS = 136,
       CONTROL = HEADER + 6 * CLAIMS };

/* One bounded slot per remote session. A byte map permits out-of-order
 * arrival and byte-for-byte overlap checks without remote allocations. */
typedef struct
{
    struct sockaddr_in addr;
    uint64_t session, checkpoint, serial, trigger, retry, touched, reserved_serial;
    size_t size, high, count, offset, length, report_size[2];
    unsigned remaining;
    int admitted, awaiting, cancelling;
    unsigned reason;
    size_t delivered, next_item;
    uint8_t report[2][HEADER + 3 * CLAIMS], bytes[BP_LTP_MAX], have[BP_LTP_MAX];
} Block;

struct BP_LtpRx
{
    int fd, epp, started, paused, service;
    Block *queued;
    int watch;
    uint64_t peer, pause_start;
    struct in_addr ip;
    BP_LtpOptions options;
    Block *slots, *pending;
    uint8_t data[BP_LTP_MAX + HEADER];
};

/* Select a binding at startup. Never infer it from untrusted bytes. */
static int client_service(void)
{
    const char *value = getenv("BPNODE_LTP_CLIENT_SERVICE");
    if (!value || !strcmp(value,"1")) return 1;
    return !strcmp(value,"4") ? 4 : 0;
}

/* CCSDS 734.20 B2.1.4. The bounded block needs at most a two-byte length. */
static size_t wrap_items(uint8_t *out, const BP_LtpFrame *items, unsigned count)
{
    size_t n = 0;
    if (!items || !count || count > BP_LTP_WINDOW_MAX) return 0;
    for (unsigned i=0; i<count; ++i) {
        size_t len = items[i].size, h = len < 24 ? 1 : len <= 255 ? 2 : 3;
        if (!items[i].wire || !len || len > BP_LTP_MAX || n+h+len > BP_LTP_MAX) return 0;
        out[n++] = (uint8_t)(len < 24 ? 0x40+len : h==2 ? 0x58 : 0x59);
        if (h==3) out[n++] = (uint8_t)(len >> 8);
        if (h>=2) out[n++] = (uint8_t)len;
        memcpy(out+n,items[i].wire,len);
        n += len;
    }
    return n;
}

/* Read the next CBOR byte-string header. Leave the cursor at the data and return zero on error. */
static size_t item(const Block *b, size_t *at)
{
    if (*at >= b->size) return 0;
    unsigned h = b->bytes[(*at)++];
    size_t n;
    if (h>=0x41 && h<=0x57) n=h-0x40;
    else if (h==0x58 && *at < b->size) {
        n=b->bytes[(*at)++];
        if (n<24) return 0;
    } else if (h==0x59 && *at+2<=b->size) {
        n=256u*b->bytes[*at]+b->bytes[*at+1];
        *at+=2;
        if (n<=255) return 0;
    } else return 0;
    return n <= b->size-*at ? n : 0;
}

/* Validate every boundary before exposing the first item. The caller
 * performs BP and security validation before each successful Finish. */
static int deliver(BP_LtpRx *rx, Block *b, void *wire, size_t capacity)
{
    size_t start = b->delivered, n = b->size;
    if (rx->service == 4) {
        unsigned count = 0;
        for (size_t at = 0; at < b->size;) {
            size_t length = item(b,&at);
            if (!length || length > capacity || ++count > BP_LTP_WINDOW_MAX) return -1;
            at += length;
        }
        n = item(b,&start);
    }
    if (!n || n>capacity) return -1;
    b->next_item = start+n;
    memcpy(wire,b->bytes+start,n);
    rx->pending=b;
    return (int)n;
}

/* Use wide arithmetic before narrowing and keep waits within poll limits. */
int BP_LtpResolve(const BP_LtpOptions *input, BP_LtpOptions *out)
{
    if (!input || !out) return -1;
    BP_LtpOptions o = *input;
    uint64_t automatic = 2ULL * o.one_way_ms + o.margin_ms;
    if (automatic > 86400000 || o.checkpoint_ms > 86400000 || o.report_ms > 86400000 ||
        o.max_retries > 32 || o.segment_bytes < 64 || o.segment_bytes > BP_LTP_MAX ||
        !o.sessions || o.sessions > 16 || o.suspend > 1) return -1;
    if (!o.checkpoint_ms) o.checkpoint_ms = (uint32_t)automatic;
    if (!o.report_ms) o.report_ms = (uint32_t)automatic;
    if (!o.checkpoint_ms || !o.report_ms) return -1;
    *out = o;
    return 0;
}

/* Deadlines are independent of wall clock corrections and invalid traffic. */
static uint64_t millis(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

/* CCSDS 734.1 section 3.5. Start at an unpredictable point and avoid
 * reuse across concurrent workers until the nonzero 32-bit space wraps. */
static uint64_t initial(unsigned mask)
{
    uint32_t n;
    do {
        if (getrandom(&n, sizeof(n), 0) != sizeof(n)) return 0;
        n &= mask;
    } while (!n);
    return n;
}

/* Allocate a session identifier for a new outbound block, preserving the engine's numbering policy. */
static uint64_t session_id(void)
{
    static _Atomic uint32_t counter;
    uint32_t current = atomic_load(&counter);
    for (;;)
    {
        uint32_t next = !current ? (uint32_t)initial(UINT32_MAX)
                                 : current == UINT32_MAX ? 1 : current + 1;
        if (!next || atomic_compare_exchange_weak(&counter, &current, next)) return next;
    }
}

/* Allocate the next report serial number for the receiver. */
static uint64_t next_report(const Block *b)
{
    return b->serial ? b->serial + 1 : initial(16383);
}

/* Append one canonical most-significant-group-first SDNV. At most ten bytes. */
static size_t put(uint8_t *p, uint64_t value)
{
    unsigned shift = 0;
    size_t n = 0;
    for (uint64_t x = value; x >= 128; x >>= 7) shift += 7;
    while (shift)
    {
        p[n++] = (uint8_t)(0x80 | (value >> shift));
        shift -= 7;
    }
    p[n++] = value & 127;
    return n;
}

/* Decode a fixed count of fields. Reject overlong, truncated and overflowing values. */
static size_t parse(const uint8_t *p, size_t n, uint64_t *fields, unsigned count)
{
    size_t i = 1;
    for (unsigned j = 0; j < count; ++j)
    {
        if (i >= n || p[i] == 0x80) return 0;
        uint64_t value = 0;
        do
        {
            if (i >= n || value > (UINT64_MAX >> 7)) return 0;
            value = (value << 7) | (p[i++] & 127);
        } while (p[i - 1] & 128);
        fields[j] = value;
        /* The extension-count octet is a byte, not an SDNV. */
        if (j == 1 && (i >= n || p[i++] != 0)) return 0;
    }
    return i;
}

/* Serialize the common header and profile fields. Largest header is <96 bytes
 * (four 64-bit identifiers, two 17,000-byte bounds and small constants). */
static size_t encode(uint8_t *p, unsigned type, const uint64_t *fields, unsigned count)
{
    size_t n = 0;
    p[n++] = type;
    for (unsigned i = 0; i < count; ++i)
    {
        n += put(p + n, fields[i]);
        if (i == 1) p[n++] = 0;
    }
    return n;
}

/* CCSDS 734.1-B-1 B2 maps every LTP segment, including reports and
 * their acknowledgments, to exactly one EPP data unit on enabled links. */
static _Thread_local unsigned traffic_mode;

/* Select traffic marking for subsequent transmissions by the calling thread. */
int BP_LtpSetThreadTraffic(unsigned mode)
{
    if (mode > 2) return -1;
    traffic_mode = mode;
    return 0;
}

/* Send the LTP header and optional body in one datagram with the selected encapsulation. */
static int transmit(int fd, int epp, const struct sockaddr_in *dest, const uint8_t *header,
                    size_t h, const void *body, size_t size)
{
#ifdef BPNODE_ENABLE_EPP
    uint8_t encap[8];
#endif
    struct iovec vec[3];
    size_t count = 0, prefix = 0;
    if (epp)
    {
#ifdef BPNODE_ENABLE_EPP
        /* The EPP header must survive until sendmsg, so it lives outside this block. */
        prefix = BP_EppHeader(encap, BP_EPP_LTP, h + size);
        if (!prefix) return -1;
        vec[count++] = (struct iovec){encap, prefix};
#else
        return -1;
#endif
    }
    vec[count++] = (struct iovec){(void *)header, h};
    if (size) vec[count++] = (struct iovec){(void *)body, size};
    struct msghdr msg = {.msg_iov = vec, .msg_iovlen = count,
                         .msg_name = (void *)dest, .msg_namelen = dest ? sizeof(*dest) : 0};
    /* Tag the native LTP segment before EPP encapsulation. No changes to
     * authenticated bytes, and no socket-wide state leaking between sends. */
    union { struct cmsghdr align; uint8_t bytes[CMSG_SPACE(sizeof(int))]; } aux;
    if (traffic_mode)
    {
        int tos = (header[0] >= REPORT ? BP_LTP_CS5 :
                   (traffic_mode == 2 ? BP_LTP_CS4 : 0)) << 2;
        memset(&aux, 0, sizeof(aux));
        msg.msg_control = aux.bytes;
        msg.msg_controllen = sizeof(aux.bytes);
        struct cmsghdr *item = CMSG_FIRSTHDR(&msg);
        item->cmsg_level = IPPROTO_IP;
        item->cmsg_type = IP_TOS;
        item->cmsg_len = CMSG_LEN(sizeof(tos));
        memcpy(CMSG_DATA(item), &tos, sizeof(tos));
    }
    return sendmsg(fd, &msg, 0) == (ssize_t)(prefix + h + size) ? 0 : -1;
}

/* Strip a validated EPP header in place. A raw peer on an EPP contact
 * cannot negotiate a fallback by omitting the encapsulation header. */
static size_t unwrap(int epp, uint8_t *data, size_t size)
{
    if (!epp) return size;
#ifdef BPNODE_ENABLE_EPP
    size_t offset = BP_EppOffset(data, size, BP_EPP_LTP);
    if (!offset) return 0;
    memmove(data, data + offset, size - offset);
    return size - offset;
#else
    (void)data;
    return 0;
#endif
}

/* Visit bounded TLVs only after locating the exact end of the content.
 * This profile has no LTP authentication provider. Never skip a known
 * authentication or cookie extension as if it were unknown. */
static int read_number(const uint8_t *p, size_t n, size_t *at, uint64_t *out)
{
    if (*at >= n || p[*at] == 128) return 0;
    uint64_t v = 0;
    do {
        if (*at >= n || v > UINT64_MAX >> 7) return 0;
        v = (v << 7) | (p[*at] & 127);
    } while (p[(*at)++] & 128);
    *out = v;
    return 1;
}

/* Advance across exactly count LTP extension TLVs. Reject reserved tags and truncated values. */
static int skip_extensions(const uint8_t *p, size_t n, size_t *pos, unsigned count)
{
    while (count--)
    {
        uint64_t length;
        if (*pos >= n || p[(*pos)++] < 2 || !read_number(p,n,pos,&length) ||
            length > n - *pos) return 0;
        *pos += length;
    }
    return 1;
}

/* Process one segment within its transfer boundaries. */
static size_t segment(int epp, uint8_t *p, size_t size)
{
    size_t n = unwrap(epp,p,size), at = 1;
    uint64_t v, length = 0;
    if (!read_number(p,n,&at,&v) || !read_number(p,n,&at,&v) || at >= n) return 0;
    size_t count_at = at;
    unsigned ext = p[at++];
    if (!ext) return n;
    if (!skip_extensions(p,n,&at,ext >> 4)) return 0;
    size_t body = at;
    unsigned fields;
    switch (p[0]) {
        case DATA: fields = 3; break;
        case RED: case REPAIR: case REPORT: fields = 5; break;
        case ACK: fields = 1; break;
        case CS: case CR: fields = 0; length = 1; break;
        case CAS: case CAR: fields = 0; break;
        default: return 0;
    }
    for (unsigned j = 0; j < fields; ++j) {
        if (!read_number(p,n,&at,&v)) return 0;
        if (j == 2 && p[0] != REPORT) length = v;
    }
    if (p[0] == REPORT) {
        if (v > CLAIMS) return 0;
        unsigned pairs = 2 * (unsigned)v;
        while (pairs--) if (!read_number(p,n,&at,&v)) return 0;
    }
    if (length > n-at) return 0;
    at += length;
    size_t content = at-body;
    if (!skip_extensions(p,n,&at,ext & 15) || at != n) return 0;
    p[count_at] = 0;
    memmove(p+count_at+1,p+body,content);
    return count_at+1+content;
}

/* Encode the complete [0,EOB) scope, coalescing adjacent received bytes.
 * A repair checkpoint can be below EOB (RFC 5326 section 6.11). */
static int prepare_report(BP_LtpRx *rx, Block *b)
{
    /* count tracks distinct bytes and no segment can extend past EOB.
     * A complete block therefore has exactly one claim. */
    size_t scope = b->size ? b->size : b->high;
    int complete = scope && b->count == scope;
    unsigned count = complete ? 1 : 0;
    if (!complete)
        for (size_t i = 0; i < scope; ++i)
            if (b->have[i] && (!i || !b->have[i-1])) ++count;
    uint64_t serial = b->reserved_serial ? b->reserved_serial : next_report(b);
    b->reserved_serial = 0;
    if (!serial || !count || count > CLAIMS) return -1;
    /* Cap each report at 68 claims. Adjacent scopes cover the entire
     * checkpoint, including gaps. Offsets are relative to the lower bound. */
    unsigned parts = count > CLAIMS/2 ? 2 : 1;
    if (serial + parts - 1 > (UINT64_C(1) << 32)) return -1;
    b->report_size[1] = 0;
    size_t lo = 0;
    for (unsigned part = 0; part < parts; ++part)
    {
        unsigned runs = count > CLAIMS/2 ? CLAIMS/2 : count;
        size_t hi = scope;
        if (part+1 < parts)
        {
            unsigned left = runs;
            hi = lo;
            while (hi < scope && left) {
                while (hi < scope && !b->have[hi]) ++hi;
                while (hi < scope && b->have[hi]) ++hi;
                --left;
            }
        }
        uint8_t *packet = b->report[part];
        uint64_t fields[] = {rx->peer, b->session, serial+part, b->checkpoint, hi, lo, runs};
        size_t n = encode(packet, REPORT, fields, 7);
        if (complete)
        {
            n += put(packet+n, 0);
            n += put(packet+n, scope);
        }
        else for (size_t i = lo; i < hi;)
        {
            if (!b->have[i]) { ++i; continue; }
            size_t start = i;
            while (i < hi && b->have[i]) ++i;
            n += put(packet+n, start-lo);
            n += put(packet+n, i-start);
        }
        b->report_size[part] = n;
        lo = hi;
        count -= runs;
    }
    b->serial = serial + parts - 1;
    b->awaiting = parts == 2 ? 3 : 1;
    b->remaining = rx->options.max_retries;
    return 0;
}

/* Retries repeat the same serial and claim set, including after a lost RA. */
static void report(BP_LtpRx *rx, Block *b)
{
    for (unsigned i = 0; i < 2; ++i)
        if (b->report_size[i] && (!b->awaiting || (b->awaiting & (1 << i))))
            (void)transmit(rx->fd,rx->epp,&b->addr,b->report[i],b->report_size[i],NULL,0);
    b->retry = millis() + rx->options.report_ms;
}

/* Configure once, before polling. Allocation failure leaves the previous policy intact. */
int BP_LtpConfigure(BP_LtpRx *rx, const BP_LtpOptions *options)
{
    BP_LtpOptions o;
    if (!rx || rx->started || BP_LtpResolve(options, &o)) return -1;
    Block *slots = calloc(o.sessions, sizeof(Block));
    if (!slots) return -1;
    free(rx->slots);
    rx->slots = slots;
    rx->options = o;
    return 0;
}

/* Freeze report deadlines and inactivity age during a known contact gap. */
void BP_LtpAvailable(BP_LtpRx *rx, int available)
{
    if (!rx || rx->paused == !available) return;
    uint64_t now = millis();
    if (!available) rx->pause_start = now;
    else if (rx->options.suspend)
    {
        uint64_t gap = now - rx->pause_start;
        for (unsigned i = 0; i < rx->options.sessions; ++i)
        {
            Block *b = &rx->slots[i];
            if (!b->session) continue;
            b->retry += gap;
            b->touched += gap;
        }
    }
    rx->paused = !available;
}

/* Create a UDP induct for the chosen engine. Release it with BP_LtpClose after polling stops. */
BP_LtpRx *BP_LtpOpen(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer)
{
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(port)};
    struct in_addr ip;
    if (!bind_ip || !peer_ip || !peer || inet_pton(AF_INET, bind_ip, &local.sin_addr) != 1 ||
        inet_pton(AF_INET, peer_ip, &ip) != 1 || !ip.s_addr) return NULL;
    BP_LtpRx *rx = calloc(1, sizeof(*rx));
    if (!rx) return NULL;
    rx->watch = -1;
    rx->fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (rx->fd < 0 || bind(rx->fd, (struct sockaddr *)&local, sizeof(local)) < 0)
    {
        BP_LtpClose(rx);
        return NULL;
    }
    BP_LtpOptions options = BP_LTP_DEFAULTS;
    if (BP_LtpConfigure(rx, &options)) { BP_LtpClose(rx); return NULL; }
    rx->service = client_service();
    if (!rx->service) { BP_LtpClose(rx); return NULL; }
    rx->peer = peer;
    rx->ip = ip;
    return rx;
}

/* Cap socket sleep at the next protocol deadline. */
static void limit_wait(const BP_LtpRx *rx, unsigned *wait_ms)
{
    if (rx->queued) { *wait_ms = 0; return; }
    /* An idle wait must not suppress a pending report retry or expiry. */
    uint64_t now = millis();
    uint64_t ttl = (uint64_t)(rx->options.checkpoint_ms + rx->options.report_ms) *
                   (rx->options.max_retries + 2);
    for (unsigned i = 0; i < rx->options.sessions; ++i)
    {
        const Block *b = &rx->slots[i];
        if (!b->session) continue;
        uint64_t due = (b->admitted || b->cancelling) ? UINT64_MAX : b->touched + ttl;
        if ((b->awaiting || b->cancelling) && b->retry < due) due = b->retry;
        if (due <= now) { *wait_ms = 0; break; }
        if (due - now < *wait_ms) *wait_ms = (unsigned)(due - now);
    }
}

/* Wait for receive readiness within the caller's deadline before polling the induct. */
int BP_LtpWait(BP_LtpRx *rx, unsigned wait_ms)
{
    if (!rx || rx->pending || rx->paused || wait_ms > INT_MAX) return -1;
    limit_wait(rx, &wait_ms);
    struct pollfd pfd = {.fd = rx->fd, .events = POLLIN};
    int result = poll(&pfd, 1, (int)wait_ms);
    if (result < 0) return errno == EINTR ? 0 : -1;
    if (pfd.revents & (POLLERR | POLLHUP | POLLNVAL)) return -1;
    return (pfd.revents & POLLIN) != 0;
}

/* Borrow readiness, never ownership of the UDP socket. An epoll instance
 * does not pin the bound port after a concurrent contact stop. Duplicating
 * its descriptor under the caller's lock makes the wait safe across close. */
int BP_LtpWatch(BP_LtpRx *rx, unsigned *wait_ms)
{
    if (!rx || !wait_ms || !*wait_ms || rx->pending || rx->paused) return -1;
    if (rx->watch < 0)
    {
        int watch = epoll_create1(EPOLL_CLOEXEC);
        struct epoll_event event = {.events = EPOLLIN};
        if (watch < 0) return -1;
        if (epoll_ctl(watch, EPOLL_CTL_ADD, rx->fd, &event))
        {
            close(watch);
            return -1;
        }
        rx->watch = watch;
    }
    limit_wait(rx, wait_ms);
    return fcntl(rx->watch, F_DUPFD_CLOEXEC, 0);
}

/* Report the actual bound local port for configuring the adjacent engine. */
uint16_t BP_LtpPort(const BP_LtpRx *rx)
{
    struct sockaddr_in addr;
    socklen_t len = sizeof(addr);
    return rx && !getsockname(rx->fd, (struct sockaddr *)&addr, &len) ? ntohs(addr.sin_port) : 0;
}

/* Release socket and session storage after all users have stopped. */
void BP_LtpClose(BP_LtpRx *rx)
{
    if (rx)
    {
        if (rx->watch >= 0) close(rx->watch);
        if (rx->fd >= 0) close(rx->fd);
        free(rx->slots);
        free(rx);
    }
}

/* Send a cancel or its acknowledgment. The session originator is always
 * the data engine. The reason octet is present only on CS and CR. */
static void control(int fd, int epp, const struct sockaddr_in *to, unsigned type,
                    uint64_t engine, uint64_t session, uint8_t reason)
{
    uint8_t buf[HEADER];
    uint64_t fields[] = {engine, session};
    size_t n = encode(buf, type, fields, 2);
    if (type == CS || type == CR) buf[n++] = reason;
    (void)transmit(fd, epp, to, buf, n, NULL, 0);
}

/* Initiate receiver cancellation for the active session. */
static void receiver_cancel(BP_LtpRx *rx, Block *b, unsigned reason)
{
    b->awaiting = 0;
    b->cancelling = 1;
    b->reason = reason;
    b->remaining = rx->options.max_retries;
    b->retry = millis() + rx->options.report_ms;
    control(rx->fd, rx->epp, &b->addr, CR, rx->peer, b->session, reason);
}

/* Admitted receipts can be recycled under pressure, oldest first.
 * Never displace a live incomplete block to satisfy another source port. */
static Block *lookup(BP_LtpRx *rx, uint64_t session, const struct sockaddr_in *from, int create)
{
    Block *free_slot = NULL, *old = NULL;
    for (unsigned i = 0; i < rx->options.sessions; ++i)
    {
        Block *b = &rx->slots[i];
        if (b->session == session) return b->addr.sin_port == from->sin_port ? b : NULL;
        if (!b->session) free_slot = b;
        else if (b->admitted && (!old || b->touched < old->touched)) old = b;
    }
    if (!create) return NULL;
    Block *b = free_slot ? free_slot : old;
    if (!b) return NULL;
    memset(b, 0, sizeof(*b));
    b->session = session;
    b->addr = *from;
    b->touched = millis();
    return b;
}

/* Poll on the owning thread. Keep ACK and retry processing independent of
 * application admission. Reassemble at most one datagram on each call. */
static int poll_one(BP_LtpRx *rx, void *wire, size_t capacity, int *consumed)
{
    *consumed = 0;
    if (!rx || !wire || rx->pending) return -1;
    rx->started = 1;
    if (rx->paused) return 0;
    if (rx->queued) {
        Block *b = rx->queued;
        int result = deliver(rx,b,wire,capacity);
        if (result>0) rx->queued=NULL;
        return result;
    }
    uint64_t now = millis();
    uint64_t ttl = (uint64_t)(rx->options.checkpoint_ms + rx->options.report_ms) *
                   (rx->options.max_retries + 2);
    for (unsigned i = 0; i < rx->options.sessions; ++i)
    {
        Block *b = &rx->slots[i];
        if (!b->session) continue;
        if (b->cancelling) {
            if (now < b->retry) continue;
            if (!b->remaining) {
                b->cancelling = 0;
                if (!b->admitted) b->session = 0;
                continue;
            }
            --b->remaining;
            control(rx->fd, rx->epp, &b->addr, CR, rx->peer, b->session, b->reason);
            b->retry = now + rx->options.report_ms;
        } else if (!b->admitted && now - b->touched >= ttl)
            receiver_cancel(rx,b,2);
        else if (b->awaiting && now >= b->retry) {
            if (!b->remaining) receiver_cancel(rx,b,2);
            else { --b->remaining; report(rx,b); }
        }
    }
    struct sockaddr_in src;
    socklen_t len = sizeof(src);
    ssize_t got = recvfrom(rx->fd, rx->data, sizeof(rx->data), MSG_TRUNC, (struct sockaddr *)&src, &len);
    if (got < 0) return (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) ? 0 : -1;
    *consumed = 1;
    if (!got || (size_t)got > sizeof(rx->data) || src.sin_addr.s_addr != rx->ip.s_addr) return 0;
    size_t n = segment(rx->epp, rx->data, (size_t)got);
    if (!n) return 0;
    uint64_t f[7] = {0};
    unsigned type = rx->data[0];
    unsigned fields = type == ACK ? 3 : (type == CS || type == CAR) ? 2 : type == DATA ? 5 : 7;
    size_t pos = parse(rx->data, n, f, fields);
    if (!pos || f[0] != rx->peer || !f[1]) return 0;
    if (type == ACK || type == CS || type == CAR)
    {
        Block *b = lookup(rx, f[1], &src, 0);
        if (type == CAR && pos == n && b && b->cancelling) {
            b->cancelling = 0;
            if (!b->admitted) b->session = 0;
        }
        if (type == ACK && pos == n && b && f[2]) {
            if (f[2] == b->serial) b->awaiting &= b->report_size[1] ? ~2 : ~1;
            else if (b->report_size[1] && f[2] == b->serial-1) b->awaiting &= ~1;
        }
        if (type == CS && n == pos+1)
        {
            if (b) { b->awaiting = b->cancelling = 0; if (!b->admitted) b->session = 0; }
            control(rx->fd, rx->epp, &src, CAS, rx->peer, f[1], 0);
        }
        return 0;
    }
    if ((type != RED && type != DATA && type != REPAIR) || f[2] != (uint64_t)rx->service || !f[4] ||
        f[3] >= BP_LTP_MAX || f[4] > BP_LTP_MAX - f[3] || f[4] != n-pos ||
        (rx->service == 1 && f[3]+f[4] > capacity) || (type != DATA && !f[5]) ||
        (type == RED && f[6])) return 0;
    size_t start = f[3], end = start + f[4];
    Block *b = lookup(rx, f[1], &src, !f[6]);
    if (!b || b->cancelling || (b->size && (end > b->size || (rx->service == 1 && b->size > capacity))) ||
        (type == RED && (end < b->high || (b->size && end != b->size)))) return 0;
    const uint8_t *part = rx->data + pos;
    /* A replayed checkpoint must match the complete triggering range.
     * A repeated original CP never replaces a newer repair report. */
    if (type != DATA && b->checkpoint == f[5])
    {
        if (b->offset == start && b->length == f[4] && b->trigger == f[6] &&
            !memcmp(b->bytes + start, part, f[4]) && b->serial)
            report(rx, b);
        return 0;
    }
    if (b->admitted || (type == RED && b->size && b->checkpoint) ||
        (type == REPAIR && !f[6] && b->size) ||
        (f[6] && f[6] != b->serial && !(b->report_size[1] && f[6] == b->serial-1))) return 0;
    /* A range above the high-water mark cannot overlap prior data.
     * For all other ranges check every overlap before changing any byte. */
    if (start >= b->high)
    {
        memcpy(b->bytes + start, part, end - start);
        memset(b->have + start, 1, end - start);
        b->count += end - start;
    }
    else
    {
        for (size_t i = start; i < end; ++i)
            if (b->have[i] && b->bytes[i] != part[i-start]) return 0;
        for (size_t i = start; i < end; ++i)
        {
            if (!b->have[i]) ++b->count;
            b->have[i] = 1;
            b->bytes[i] = part[i-start];
        }
    }
    b->touched = now;
    if (end > b->high) b->high = end;
    if (type == DATA) return 0;
    if (b->serial >= (UINT64_C(1) << 32)) { receiver_cancel(rx,b,4); return 0; }
    if (type == RED) b->size = end;
    b->checkpoint = f[5];
    b->trigger = f[6];
    b->offset = start;
    b->length = f[4];
    if (!b->size || b->count != b->size)
    {
        if (prepare_report(rx, b)) { receiver_cancel(rx,b,4); return 0; }
        report(rx, b);
        return 0;
    }
    /* Keep the old report serial through a temporary admission refusal so
     * a repeated repair checkpoint can still be matched. */
    b->awaiting = 0;
    /* Reserve the report identity before the caller commits admission. */
    b->reserved_serial = next_report(b);
    if (!b->reserved_serial) { b->checkpoint = 0; return -1; }
    int result = deliver(rx,b,wire,capacity);
    if (result < 0) { receiver_cancel(rx,b,4); return 0; }
    return result;
}

/* Advance the induct and deliver completed blocks through the admission callback. */
int BP_LtpPoll(BP_LtpRx *rx, void *wire, size_t capacity)
{
    int consumed;
    return poll_one(rx, wire, capacity, &consumed);
}

/* Service a bounded burst of pending LTP traffic before returning to the scheduler. */
int BP_LtpPollBurst(BP_LtpRx *rx, void *wire, size_t capacity)
{
    return BP_LtpPollLimited(rx, wire, capacity, 32);
}

/* Apply the caller's processing budget to one LTP turn. */
int BP_LtpPollLimited(BP_LtpRx *rx, void *wire, size_t capacity, unsigned budget)
{
    if (!budget || budget > 32) return -1;
    /* Charge every dequeued datagram, including control and rejected input.
     * Stop immediately on pending admission, an error or an empty socket. */
    for (unsigned i = 0; i < budget; ++i)
    {
        int consumed;
        int n = poll_one(rx, wire, capacity, &consumed);
        if (n || !consumed) return n;
    }
    return 0;
}

/* Commit the positive receipt only after the BPA accepted the entire ADU. */
void BP_LtpFinish(BP_LtpRx *rx, int accepted)
{
    if (!rx || !rx->pending) return;
    Block *b = rx->pending;
    rx->pending = NULL;
    if (!accepted) { b->checkpoint = b->reserved_serial = 0; return; }
    b->delivered = b->next_item;
    if (b->delivered < b->size) { rx->queued = b; return; }
    b->admitted = 1;
    if (!prepare_report(rx, b)) report(rx, b);
}

/* Represent a contiguous region of received data. */
typedef struct { size_t start, end; } Range;

/* One checkpoint may elicit several disjoint reports in any order.
 * Only complete, independently validated scope coverage authorizes progress. */
enum { PARTS = 32, WAIT_PARTS = CLAIMS + 1 };
/* Retain report state while acknowledgment is outstanding. */
typedef struct {
    struct { uint64_t serial; uint16_t lo, hi; } part[PARTS];
    struct { uint16_t lo, hi; } holes[CLAIMS];
    unsigned parts, gaps;
    size_t covered;
} Reports;

/* Return the gaps still requiring transmission after accounting for reception claims. */
static int missing(const uint8_t *p, size_t n, uint64_t engine, uint64_t session,
                   uint64_t checkpoint, size_t total, Range cp, Range *gaps, uint64_t *serial, Reports *rs)
{
    uint64_t f[7];
    size_t pos = parse(p, n, f, 7);
    if (!pos || p[0] != REPORT || f[0] != engine || f[1] != session || !f[2] ||
        f[3] != checkpoint || f[4] > total || f[5] >= f[4] || !f[6] || f[6] > CLAIMS) return -1;
    const size_t lo = f[5], hi = f[4];
    unsigned count = 0;
    size_t lower = lo;
    for (unsigned i = 0; i < f[6]; ++i)
    {
        /* Two SDNVs per claim with no extension-count byte. */
        uint64_t pair[2] = {0};
        for (unsigned j = 0; j < 2; ++j)
        {
            if (pos == n || p[pos] == 128) return -1;
            do
            {
                if (pos == n || pair[j] > (UINT64_MAX >> 7)) return -1;
                pair[j] = (pair[j] << 7) | (p[pos++] & 127);
            } while (p[pos-1] & 128);
        }
        if (pair[0] >= hi-lo || !pair[1] || pair[1] > hi-lo-pair[0]) return -1;
        size_t start = lo + pair[0];
        if (start < lower || (i && start == lower)) return -1;
        if (start > lower) gaps[count++] = (Range){lower, start};
        lower = start + pair[1];
    }
    if (pos != n || lower != hi) return -1;
    for (unsigned i = 0; i < count; ++i)
        if (gaps[i].start < cp.end && cp.start < gaps[i].end) return -1;
    *serial = f[2];
    if (!lo && hi == total) return (int)count;
    for (unsigned i=0; i<rs->parts; ++i) {
        if (rs->part[i].serial == f[2])
            return rs->part[i].lo == lo && rs->part[i].hi == hi ? WAIT_PARTS : -1;
        if (lo < rs->part[i].hi && hi > rs->part[i].lo) return -1;
    }
    if (rs->parts == PARTS || rs->gaps + count > CLAIMS) return -1;
    unsigned k = rs->parts++;
    rs->part[k].serial = f[2];
    rs->part[k].lo = (uint16_t)lo;
    rs->part[k].hi = (uint16_t)hi;
    rs->covered += hi-lo;
    for (unsigned i=0; i<count; ++i) {
        k = rs->gaps++;
        while (k && rs->holes[k-1].lo > gaps[i].start) {
            rs->holes[k] = rs->holes[k-1];
            --k;
        }
        rs->holes[k].lo = (uint16_t)gaps[i].start;
        rs->holes[k].hi = (uint16_t)gaps[i].end;
    }
    if (rs->covered != total) return WAIT_PARTS;
    count = rs->gaps;
    for (unsigned i=0; i<count; ++i)
        gaps[i] = (Range){rs->holes[i].lo, rs->holes[i].hi};
    return (int)count;
}

/* Gate the data path and poll waits. Temporary closures do not consume
 * attempts. Hard stop always returns promptly, even on a long-delay link. */
static int available(BP_LtpGate gate, void *ctx, const BP_LtpOptions *o, uint64_t *deadline)
{
    if (!gate) return 0;
    int state = gate(ctx);
    if (state) return state < 0 ? -1 : 0;
    uint64_t start = millis();
    while (state == 0)
    {
        if (!o->suspend) return -1;
        (void)poll(NULL, 0, 20);
        state = gate(ctx);
    }
    if (state < 0) return -1;
    if (deadline) *deadline += millis() - start;
    return 0;
}

/* Terminate an exhausted session with a bounded CS/CAS exchange. Never
 * delay a worker stop to wait for this best-effort cleanup. */
static void cancel_sender(int fd, int epp, uint64_t engine, uint64_t session, uint8_t reason,
                          const BP_LtpOptions *o, BP_LtpGate gate, void *ctx)
{
    for (unsigned i = 0; i <= o->max_retries; ++i)
    {
        if (gate && gate(ctx) <= 0) return;
        control(fd, epp, NULL, CS, engine, session, reason);
        uint64_t end = millis() + o->checkpoint_ms, now;
        while ((now = millis()) < end)
        {
            if (gate && gate(ctx) <= 0) return;
            struct pollfd pfd = {.fd = fd, .events = POLLIN};
            int wait = (int)(end - now);
            int ready = poll(&pfd, 1, gate && wait > 25 ? 25 : wait);
            if (!ready || (ready < 0 && errno == EINTR)) continue;
            if (ready < 0) return;
            uint8_t p[HEADER];
            ssize_t n = recv(fd, p, sizeof(p), MSG_TRUNC);
            if (n < 0) return;
            if ((size_t)n > sizeof(p)) continue;
            uint64_t f[2];
            size_t size = segment(epp, p, n);
            if (size && p[0] == CAS && parse(p, size, f, 2) == size &&
                f[0] == engine && f[1] == session) return;
        }
    }
}

/* Send the initial red run or the missing ranges. Only the last data
 * segment carries a checkpoint. A timer expiry repeats just that segment. */
static int exchange(int fd, int epp, unsigned service, uint64_t engine, const uint8_t *wire, size_t size,
                    const BP_LtpOptions *o, BP_LtpGate gate, void *ctx, int cancel)
{
    uint8_t h[HEADER], reply[CONTROL];
    Range ranges[CLAIMS] = {{0, size}}, cp = {0};
    int count = 1;
    uint64_t session = session_id(), checkpoint = initial(16383), trigger = 0;
    if (!session || !checkpoint) return -1;
    for (unsigned cycle = 0; cycle <= o->max_retries; ++cycle)
    {
        size_t len = 0;
        for (int j = 0; j < count; ++j)
        {
            for (size_t start = ranges[j].start; start < ranges[j].end;)
            {
                size_t end = start + o->segment_bytes;
                if (end > ranges[j].end) end = ranges[j].end;
                int last = j == count-1 && end == ranges[j].end;
                uint64_t fields[] = {engine, session, service, start, end-start, checkpoint, trigger};
                len = encode(h, last ? (trigger ? REPAIR : RED) : DATA, fields, last ? 7 : 5);
                if (available(gate, ctx, o, NULL)) goto stop;
                if (transmit(fd, epp, NULL, h, len, wire+start, end-start)) return -1;
                cp = (Range){start, end};
                start = end;
            }
        }
        Reports rs = {0};
        int next = -1;
        for (unsigned attempt = 0; attempt <= o->max_retries && next < 0; ++attempt)
        {
            if (attempt)
            {
                if (available(gate, ctx, o, NULL)) goto stop;
                if (transmit(fd, epp, NULL, h, len, wire+cp.start, cp.end-cp.start)) return -1;
            }
            uint64_t end = millis() + o->checkpoint_ms;
            for (;;)
            {
                if (available(gate, ctx, o, &end)) goto stop;
                uint64_t now = millis();
                if (now >= end) break;
                struct pollfd pfd = {.fd = fd, .events = POLLIN};
                int wait = (int)(end-now);
                int ready = poll(&pfd, 1, gate && wait > 25 ? 25 : wait);
                if (!ready || (ready < 0 && errno == EINTR)) continue;
                if (ready < 0) return -1;
                ssize_t n = recv(fd, reply, sizeof(reply), MSG_TRUNC);
                if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
                if (n < 0) return -1;
                if ((size_t)n > sizeof(reply)) continue;
                size_t size_in = segment(epp, reply, n);
                if (!size_in) continue;
                if (reply[0] == CR)
                {
                    uint64_t f[2];
                    size_t k = parse(reply,size_in,f,2);
                    if (k && k+1 == size_in && f[0] == engine && f[1] == session)
                    {
                        control(fd,epp,NULL,CAR,engine,session,0);
                        return -1;
                    }
                    continue;
                }
                uint64_t serial;
                int result = missing(reply,size_in,engine,session,checkpoint,size,cp,ranges,&serial,&rs);
                if (result < 0 || serial == trigger) continue;
                uint64_t ack[] = {engine,session,serial};
                uint8_t ra[HEADER];
                size_t k = encode(ra, ACK, ack, 3);
                if (transmit(fd,epp,NULL,ra,k,NULL,0)) return -1;
                if (result == WAIT_PARTS) continue;
                if (!result) return 0;
                trigger = serial;
                next = result;
                if (++checkpoint > (UINT64_C(1) << 32)) {
                    cancel_sender(fd,epp,engine,session,4,o,gate,ctx);
                    return -1;
                }
                break;
            }
        }
        if (next < 0) break;
        count = next;
    }
    if (cancel) cancel_sender(fd, epp, engine, session, 2, o, gate, ctx);
    return -1;
stop:
    if (cancel) control(fd,epp,NULL,CS,engine,session,0);
    return -1;
}

/* A connected socket filters reports by source IP and port before parsing. */
static int open_outduct(const char *ip, uint16_t port)
{
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(port)};
    if (!ip || !port || inet_pton(AF_INET, ip, &addr.sin_addr) != 1 || !addr.sin_addr.s_addr) return -1;
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return -1;
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0) return fd;
    close(fd);
    return -1;
}

/* Track work that still needs a response or retransmission. */
typedef struct
{
    uint64_t id, checkpoint, deadline;
    unsigned attempts;
    int complete;
    Reports rs;
} Pending;

/* A single RED segment is the whole checkpoint. Retries reuse the borrowed
 * frame and both identifiers. Validate the whole window before transmission. */
static int run_window(int fd, int epp, unsigned service, uint64_t engine, const BP_LtpFrame *frames,
                      unsigned count, unsigned timeout_ms, unsigned *repeats)
{
    Pending sessions[BP_LTP_WINDOW_MAX] = {0};
    uint8_t h[HEADER], reply[CONTROL];
    Range gaps[CLAIMS];
    for (unsigned i = 0; i < count; ++i)
    {
        if (!frames[i].wire || !frames[i].size || frames[i].size > BP_LTP_MAX) return -1;
        Pending *s = &sessions[i];
        s->id = session_id();
        s->checkpoint = initial(16383);
        if (!s->id || !s->checkpoint) return -1;
        for (unsigned j = 0; j < i; ++j) if (sessions[j].id == s->id) return -1;
    }
    unsigned left = count;
    while (left)
    {
        uint64_t next = UINT64_MAX;
        for (unsigned i = 0; i < count; ++i)
        {
            Pending *s = &sessions[i];
            if (s->complete) continue;
            if (millis() >= s->deadline)
            {
                if (s->attempts >= 3) {
                    BP_LtpOptions o = BP_LTP_DEFAULTS;
                    o.checkpoint_ms = timeout_ms;
                    for (unsigned k = 0; k < count; ++k)
                        if (!sessions[k].complete)
                            cancel_sender(fd,epp,engine,sessions[k].id,2,&o,NULL,NULL);
                    return -1;
                }
                const BP_LtpFrame *frame = &frames[i];
                uint64_t fields[] = {engine, s->id, service, 0, frame->size, s->checkpoint, 0};
                size_t len = encode(h, RED, fields, 7);
                if (transmit(fd, epp, NULL, h, len, frame->wire, frame->size)) return -1;
                if (s->attempts++) ++*repeats;
                s->deadline = millis() + timeout_ms;
            }
            if (s->deadline < next) next = s->deadline;
        }
        uint64_t now = millis();
        if (now >= next) continue;
        struct pollfd event = {.fd = fd, .events = POLLIN};
        int ready = poll(&event, 1, (int)(next - now));
        if (!ready || (ready < 0 && errno == EINTR)) continue;
        if (ready < 0) return -1;
        ssize_t n = recv(fd, reply, sizeof(reply), MSG_TRUNC);
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
        if (n < 0) return -1;
        if ((size_t)n > sizeof(reply)) continue;
        size_t size = segment(epp, reply, n);
        uint64_t key[2];
        if (!size || (reply[0] != CR && reply[0] != REPORT)) continue;
        size_t k = parse(reply, size, key, 2);
        if (!k || key[0] != engine) continue;
        for (unsigned i = 0; i < count; ++i)
        {
            Pending *s = &sessions[i];
            if (key[1] != s->id) continue;
            if (reply[0] == CR)
            {
                if (k+1 != size || s->complete) break;
                control(fd, epp, NULL, CAR, engine, s->id, 0);
                return -1;
            }
            uint64_t serial;
            Range cp = {0, frames[i].size};
            int result = missing(reply, size, engine, s->id, s->checkpoint, cp.end, cp, gaps, &serial, &s->rs);
            if (result != 0 && result != WAIT_PARTS) break;
            uint64_t ack[] = {engine, s->id, serial};
            size_t len = encode(h, ACK, ack, 3);
            if (transmit(fd, epp, NULL, h, len, NULL, 0)) return -1;
            if (result == WAIT_PARTS) break;
            if (!s->complete) --left;
            s->complete = 1;
            break;
        }
    }
    return 0;
}

/* Send the supplied frame window and report transport completion separately from BP custody. */
int BP_LtpSendWindow(int epp, const char *ip, uint16_t port, uint64_t engine,
                     const BP_LtpFrame *frames, unsigned count, unsigned timeout_ms, unsigned *repeats)
{
    if (!engine || (epp != 0 && epp != 1) || !frames || !count || count > BP_LTP_WINDOW_MAX ||
        !timeout_ms || timeout_ms > 60000 || !repeats) return -1;
    int fd = open_outduct(ip, port);
    if (fd < 0) return -1;
    *repeats = 0;
    int service = client_service();
    BP_LtpFrame wrapped[BP_LTP_WINDOW_MAX];
    uint8_t *storage = NULL;
    if (service == 4) {
        storage = malloc(count*BP_LTP_MAX);
        if (!storage) {close(fd); return -1;}
        for (unsigned i=0; i<count; ++i) {
            uint8_t *buf = storage+i*BP_LTP_MAX;
            wrapped[i] = (BP_LtpFrame){buf,wrap_items(buf,frames+i,1)};
        }
        frames=wrapped;
    }
    int result = service ? run_window(fd, epp, service, engine, frames, count, timeout_ms, repeats) : -1;
    free(storage);
    close(fd);
    return result;
}

/* Validate the channel before opening the per-session response socket. */
static int send_block(unsigned service, int epp, const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
               const BP_LtpOptions *options, BP_LtpGate gate, void *context, int cancel)
{
    BP_LtpOptions resolved;
    if (BP_LtpResolve(options, &resolved) || (epp != 0 && epp != 1)) return -1;
    if (!engine || !wire || !size || size > BP_LTP_MAX) return -1;
    int fd = open_outduct(ip, port);
    if (fd < 0) return -1;
    int result = exchange(fd, epp, service, engine, wire, size, &resolved, gate, context, cancel);
    close(fd);
    return result;
}

/* Submit multiple complete BP images under the configured session limits. */
int BP_LtpTransferBundles(int epp, const char *ip, uint16_t port, uint64_t engine,
                          const BP_LtpFrame *frames, unsigned count, const BP_LtpOptions *options,
                          BP_LtpGate gate, void *context)
{
    if (client_service() != 4) return -1;
    uint8_t *data = malloc(BP_LTP_MAX);
    if (!data) return -1;
    size_t n = wrap_items(data,frames,count);
    int result = send_block(4,epp,ip,port,engine,data,n,options,gate,context,1);
    free(data);
    return result;
}

/* Run an LTP block transfer using the selected contact. */
int BP_LtpTransfer(int epp, const char *ip, uint16_t port, uint64_t engine,
                   const void *wire, size_t size, const BP_LtpOptions *options,
                   BP_LtpGate gate, void *context)
{
    if (client_service()==1)
        return send_block(1,epp, ip, port, engine, wire, size, options, gate, context, 1);
    BP_LtpFrame frame = {wire,size};
    return BP_LtpTransferBundles(epp,ip,port,engine,&frame,1,options,gate,context);
}

/* Preserve the original one-datagram API for callers without a link policy. */
static int legacy(int epp, const char *ip, uint16_t port, uint64_t engine,
                  const void *wire, size_t size, unsigned timeout_ms)
{
    if (!timeout_ms || timeout_ms > 60000) return -1;
    BP_LtpOptions o = BP_LTP_DEFAULTS;
    o.segment_bytes = BP_LTP_MAX;
    o.checkpoint_ms = timeout_ms;
    if (client_service()!=1) return BP_LtpTransfer(epp,ip,port,engine,wire,size,&o,NULL,NULL);
    return send_block(1,epp, ip, port, engine, wire, size, &o, NULL, NULL, 0);
}

/* Submit the caller's buffer as an outbound LTP block. */
int BP_LtpSend(const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
               unsigned timeout_ms)
{
    return legacy(0, ip, port, engine, wire, size, timeout_ms);
}

#ifdef BPNODE_ENABLE_EPP
/* Open an LTP contact using the encapsulation packet service. */
BP_LtpRx *BP_LtpOpenEpp(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer)
{
    BP_LtpRx *rx = BP_LtpOpen(bind_ip, port, peer_ip, peer);
    if (rx) rx->epp = 1;
    return rx;
}

/* Send an LTP segment using the configured EPP channel. */
int BP_LtpSendEpp(const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
                  unsigned timeout_ms)
{
    return legacy(1, ip, port, engine, wire, size, timeout_ms);
}
#endif
