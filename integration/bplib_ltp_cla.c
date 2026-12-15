/* SPDX-License-Identifier: Apache-2.0
 * RFC 5326 sections 3 and 6. Single-checkpoint, single-claim BP profile.
 * No wire struct casts. Bound every SDNV and require exact datagram lengths.
 */
#include "bplib_ltp_cla.h"
#ifdef BPNODE_ENABLE_EPP
#include "bplib_epp_cla.h"
#endif
#include <arpa/inet.h>
#include <errno.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <time.h>
#include <unistd.h>

enum { RED = 3, REPORT = 8, ACK = 9, HEADER = 96, RETRIES = 2 };
typedef struct
{
    struct sockaddr_in addr;
    uint64_t session, checkpoint, serial;
    size_t size;
} Block;

struct BP_LtpRx
{
    int fd;
    int epp;
    uint64_t peer;
    struct in_addr ip;
    Block pending, last;
    uint64_t retry;
    unsigned remaining;
    uint8_t data[BP_LTP_MAX + HEADER];
    uint8_t previous[BP_LTP_MAX];
};

/* Deadlines are independent of wall clock corrections and invalid traffic. */
static uint64_t millis(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

/* Unpredictable session/serial values prevent reuse across quick restarts.
 * They are not peer authentication. Fail closed if the system RNG fails. */
static uint64_t random_id(void)
{
    uint64_t id;
    if (getrandom(&id, sizeof(id), 0) != sizeof(id)) return 0;
    return (id >> 1) + 1;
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
    return sendmsg(fd, &msg, 0) == (ssize_t)(prefix + h + size) ? 0 : -1;
}

/* Strip a validated EPP header in place. A raw peer on an EPP contact
 * cannot negotiate a fallback by omitting the encapsulation header. */
static size_t segment(int epp, uint8_t *data, size_t size)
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

/* Respond to the actual UDP source port. Keep the last admitted block so
 * report loss cannot duplicate admission within this stop-and-wait session. */
static void report(BP_LtpRx *rx)
{
    Block *b = &rx->last;
    uint8_t bytes[HEADER];
    uint64_t fields[] = {rx->peer, b->session, b->serial, b->checkpoint, b->size, 0, 1, 0, b->size};
    size_t n = encode(bytes, REPORT, fields, 9);
    (void)transmit(rx->fd, rx->epp, &b->addr, bytes, n, NULL, 0);
    rx->retry = millis() + 1000;
}

BP_LtpRx *BP_LtpOpen(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer)
{
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(port)};
    struct in_addr ip;
    if (!bind_ip || !peer_ip || !peer || inet_pton(AF_INET, bind_ip, &local.sin_addr) != 1 ||
        inet_pton(AF_INET, peer_ip, &ip) != 1 || !ip.s_addr) return NULL;
    BP_LtpRx *rx = calloc(1, sizeof(*rx));
    if (!rx) return NULL;
    rx->fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (rx->fd < 0 || bind(rx->fd, (struct sockaddr *)&local, sizeof(local)) < 0)
    {
        BP_LtpClose(rx);
        return NULL;
    }
    rx->peer = peer;
    rx->ip = ip;
    return rx;
}

uint16_t BP_LtpPort(const BP_LtpRx *rx)
{
    struct sockaddr_in addr;
    socklen_t len = sizeof(addr);
    return rx && !getsockname(rx->fd, (struct sockaddr *)&addr, &len) ? ntohs(addr.sin_port) : 0;
}

void BP_LtpClose(BP_LtpRx *rx)
{
    if (rx)
    {
        if (rx->fd >= 0) close(rx->fd);
        free(rx);
    }
}

int BP_LtpPoll(BP_LtpRx *rx, void *wire, size_t capacity)
{
    if (!rx || !wire || rx->pending.size) return -1;
    if (rx->remaining && millis() >= rx->retry)
    {
        --rx->remaining;
        report(rx);
    }
    Block b = {0};
    socklen_t len = sizeof(b.addr);
    ssize_t n = recvfrom(rx->fd, rx->data, sizeof(rx->data), MSG_TRUNC, (struct sockaddr *)&b.addr, &len);
    if (n < 0) return (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) ? 0 : -1;
    if (!n || (size_t)n > sizeof(rx->data) || b.addr.sin_addr.s_addr != rx->ip.s_addr) return 0;
    n = (ssize_t)segment(rx->epp, rx->data, (size_t)n);
    if (!n) return 0;
    uint64_t f[7];
    if (rx->data[0] == ACK)
    {
        if (parse(rx->data, n, f, 3) == (size_t)n && f[0] == rx->peer && f[1] == rx->last.session &&
            f[2] == rx->last.serial && b.addr.sin_port == rx->last.addr.sin_port)
            rx->remaining = 0;
        return 0;
    }
    size_t pos = parse(rx->data, n, f, 7);
    if (rx->data[0] != RED || !pos || f[0] != rx->peer || !f[1] || f[2] != 1 || f[3] ||
        !f[4] || f[4] > BP_LTP_MAX || f[4] > capacity || f[4] != (size_t)n - pos || !f[5] || f[6]) return 0;
    if (rx->last.session == f[1])
    {
        if (rx->last.checkpoint == f[5] && rx->last.size == f[4] &&
            b.addr.sin_port == rx->last.addr.sin_port && !memcmp(rx->previous, rx->data + pos, f[4]))
            report(rx);
        return 0;
    }
    b.session = f[1];
    b.checkpoint = f[5];
    b.size = f[4];
    b.serial = random_id();
    if (!b.serial) return -1;
    rx->pending = b;
    memcpy(wire, rx->data + pos, b.size);
    return (int)b.size;
}

void BP_LtpFinish(BP_LtpRx *rx, int accepted)
{
    if (!rx || !rx->pending.size) return;
    if (accepted)
    {
        rx->last = rx->pending;
        /* Keep the original bytes even when the application modified its own buffer. */
        uint64_t f[7];
        size_t pos = parse(rx->data, sizeof(rx->data), f, 7);
        memcpy(rx->previous, rx->data + pos, rx->last.size);
        rx->remaining = RETRIES;
        report(rx);
    }
    rx->pending.size = 0;
}

/* Ignore unrelated or partial reports without restarting the response timer. */
static int exchange(int fd, int epp, uint64_t engine, const void *wire, size_t size, unsigned timeout)
{
    uint8_t header[HEADER], reply[HEADER];
    uint64_t fields[] = {engine, random_id(), 1, 0, size, random_id(), 0};
    if (!fields[1] || !fields[5]) return -1;
    size_t h = encode(header, RED, fields, 7);
    for (unsigned i = 0; i <= RETRIES; ++i)
    {
        if (transmit(fd, epp, NULL, header, h, wire, size)) return -1;
        uint64_t end = millis() + timeout, now;
        while ((now = millis()) < end)
        {
            struct pollfd pollfd = {.fd = fd, .events = POLLIN};
            int ready = poll(&pollfd, 1, (int)(end - now));
            if (ready < 0 && errno == EINTR) continue;
            if (ready <= 0) break;
            ssize_t n = recv(fd, reply, sizeof(reply), MSG_TRUNC);
            if (n < 0) break;
            if ((size_t)n > sizeof(reply)) continue;
            n = (ssize_t)segment(epp, reply, (size_t)n);
            uint64_t f[9];
            if (!n || (size_t)n > sizeof(reply) || reply[0] != REPORT ||
                parse(reply, n, f, 9) != (size_t)n || f[0] != engine || f[1] != fields[1] ||
                !f[2] || f[3] != fields[5] || f[4] != size || f[5] || f[6] != 1 || f[7] || f[8] != size)
                continue;
            h = encode(header, ACK, f, 3);
            return transmit(fd, epp, NULL, header, h, NULL, 0);
        }
    }
    return -1;
}

/* Validate the channel before opening the per-session response socket. */
static int send_block(int epp, const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
               unsigned timeout_ms)
{
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(port)};
    if (!ip || !port || !engine || !wire || !size || size > BP_LTP_MAX || !timeout_ms ||
        timeout_ms > 60000 || inet_pton(AF_INET, ip, &addr.sin_addr) != 1 || !addr.sin_addr.s_addr) return -1;
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return -1;
    int result = -1;
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0)
        result = exchange(fd, epp, engine, wire, size, timeout_ms);
    close(fd);
    return result;
}

int BP_LtpSend(const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
               unsigned timeout_ms)
{
    return send_block(0, ip, port, engine, wire, size, timeout_ms);
}

#ifdef BPNODE_ENABLE_EPP
BP_LtpRx *BP_LtpOpenEpp(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer)
{
    BP_LtpRx *rx = BP_LtpOpen(bind_ip, port, peer_ip, peer);
    if (rx) rx->epp = 1;
    return rx;
}

int BP_LtpSendEpp(const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
                  unsigned timeout_ms)
{
    return send_block(1, ip, port, engine, wire, size, timeout_ms);
}
#endif
