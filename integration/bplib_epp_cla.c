/* SPDX-License-Identifier: Apache-2.0
 * CCSDS 133.1-B-3 and 734.20-O-1 B2.1.6. Keep wire encoding independent
 * of Linux channel emulation. Packet Length includes the entire header.
 */
#include "bplib_epp_cla.h"
#include <arpa/inet.h>
#include <errno.h>
#include <limits.h>
#include <poll.h>
#include <sys/epoll.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Build the encapsulation header for the selected protocol and payload length. */
size_t BP_EppHeader(uint8_t header[8], unsigned epi, size_t size)
{
    if (!header || (epi != BP_EPP_BUNDLE && epi != BP_EPP_LTP) ||
        !size || size > UINT32_MAX - 8u) return 0;
    unsigned code = size <= 253 ? 1 : size <= 65531 ? 2 : 3;
    size_t h = 1u << code;
    uint32_t total = (uint32_t)(size + h);
    memset(header, 0, h);
    header[0] = (uint8_t)(0xe0u | (epi << 2) | code);
    for (size_t i = h; i > h / 2; --i)
    {
        header[i - 1] = (uint8_t)total;
        total >>= 8;
    }
    return h;
}

/* Validate the inclusive length and reserved fields once, including idle. */
static size_t packet_header(const uint8_t *packet, size_t size)
{
    if (!packet || !size || size > UINT32_MAX || packet[0] >> 5 != 7) return 0;
    size_t h = 1u << (packet[0] & 3u);
    if (h == 1) return size == 1 ? 1 : 0;
    if (size < h || (h >= 4 && (packet[1] & 15u)) ||
        (h == 8 && (packet[2] || packet[3]))) return 0;
    uint32_t total = 0;
    for (size_t i = h / 2; i < h; ++i) total = (total << 8) | packet[i];
    return total == size ? h : 0;
}

/* Validate packet framing and determine where the encapsulated payload starts. */
size_t BP_EppOffset(const uint8_t *packet, size_t size, unsigned expected)
{
    size_t h = packet_header(packet, size);
    if (h <= 1 || size == h || (expected != BP_EPP_BUNDLE && expected != BP_EPP_LTP) ||
        (packet[0] >> 2) != (0x38u | expected)) return 0;
    return h;
}

/* One UDP datagram models a packet-service indication. The connected
 * socket restricts the source IP and port. No length prefix or reply. */
#ifdef BPNODE_ENABLE_SPP
#include "bplib_spp_cla.h"
#include <pthread.h>

/* One sending application namespace per process. Keep the counter across
 * contact teardown and serialize successful handoffs sharing an APID. */
static pthread_mutex_t spp_lock = PTHREAD_MUTEX_INITIALIZER;
static uint16_t spp_sequence[2047];

/* Keep received data and length together in a queued slot. */
typedef struct
{
    int length;
    uint8_t data[BP_EPP_LINK_MAX];
} BP_SppSlot;
#endif
struct BP_EppLink
{
#ifdef BPNODE_ENABLE_SPP
    unsigned spp, apid, type;
    BP_SppSlot *queue;
    unsigned slots, head, pending;
#endif
    int fd;
    uint8_t packet[BP_EPP_LINK_MAX + 8];
};

/* Bind a managed UDP packet channel before starting the poll loop. */
BP_EppLink *BP_EppOpen(const char *bind_ip, uint16_t port, const char *peer_ip, uint16_t peer_port)
{
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(port)};
    struct sockaddr_in peer = {.sin_family = AF_INET, .sin_port = htons(peer_port)};
    if (!bind_ip || !peer_ip || !peer_port || inet_pton(AF_INET, bind_ip, &local.sin_addr) != 1 ||
        inet_pton(AF_INET, peer_ip, &peer.sin_addr) != 1 || !peer.sin_addr.s_addr) return NULL;
    BP_EppLink *link = calloc(1, sizeof(*link));
    if (!link) return NULL;
    link->fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (link->fd < 0 || bind(link->fd, (struct sockaddr *)&local, sizeof(local)) ||
        connect(link->fd, (struct sockaddr *)&peer, sizeof(peer)))
    {
        BP_EppClose(link);
        return NULL;
    }
    return link;
}

#ifdef BPNODE_ENABLE_SPP
/* Maintain the bounded receive buffer for one SPP contact. */
int BP_SppBuffer(BP_EppLink *link, unsigned slots, unsigned bytes)
{
    if (!link || !link->spp || link->queue || slots > BP_SPP_RX_MAX_SLOTS ||
        bytes > BP_SPP_RX_MAX_BYTES) return -1;
    int effective = (int)bytes;
    socklen_t size = sizeof(effective);
    if ((bytes && setsockopt(link->fd, SOL_SOCKET, SO_RCVBUF, &effective, size)) ||
        getsockopt(link->fd, SOL_SOCKET, SO_RCVBUF, &effective, &size)) return -1;
    if (slots && !(link->queue = calloc(slots, sizeof(*link->queue)))) return -1;
    link->slots = slots;
    return effective;
}

/* Report queued space packets still available for processing. */
unsigned BP_SppQueued(const BP_EppLink *link)
{
    return link ? link->pending : 0;
}

/* Apply managed channel and buffering settings before receiving packets. */
int BP_SppConfigure(BP_EppLink *link, unsigned apid, unsigned type)
{
    if (!link || link->spp || apid >= 2047 || type > 1) return -1;
    link->apid = apid;
    link->type = type;
    link->spp = 1;
    return 0;
}
#endif

/* Report the port assigned when the packet channel was bound. */
uint16_t BP_EppPort(const BP_EppLink *link)
{
    struct sockaddr_in addr;
    socklen_t len = sizeof(addr);
    return link && !getsockname(link->fd, (struct sockaddr *)&addr, &len) ? ntohs(addr.sin_port) : 0;
}

/* Release the managed channel after all readers and writers have stopped. */
void BP_EppClose(BP_EppLink *link)
{
    if (link)
    {
#ifdef BPNODE_ENABLE_SPP
        free(link->queue);
#endif
        close(link->fd);
        free(link);
    }
}

/* Send one payload using the configured packet service. */
int BP_EppSend(BP_EppLink *link, const void *wire, size_t size)
{
#ifdef BPNODE_ENABLE_SPP
    if (link && link->spp)
    {
        if (size > BP_EPP_LINK_MAX) return -1;
        if (pthread_mutex_lock(&spp_lock)) return -1;
        uint16_t *sequence = &spp_sequence[link->apid];
        size_t n = BP_SppEncode(link->packet, sizeof(link->packet), link->apid, link->type,
                                *sequence, wire, size);
        int ok = n && send(link->fd, link->packet, n, 0) == (ssize_t)n;
        if (ok) *sequence = (*sequence + 1) & 16383u;
        pthread_mutex_unlock(&spp_lock);
        return ok ? 0 : -1;
    }
#endif
    uint8_t header[8];
    size_t h = BP_EppHeader(header, BP_EPP_BUNDLE, size);
    if (!link || !wire || !h || size > BP_EPP_LINK_MAX) return -1;
    struct iovec vec[] = {{header, h}, {(void *)wire, size}};
    struct msghdr msg = {.msg_iov = vec, .msg_iovlen = 2};
    return sendmsg(link->fd, &msg, 0) == (ssize_t)(h + size) ? 0 : -1;
}

/* Unlike a duplicated socket, an epoll watch does not pin the local port
 * during a concurrent channel stop. Ownership transfers to the caller. */
int BP_EppWatch(const BP_EppLink *link)
{
    if (!link) return -1;
    int fd = epoll_create1(EPOLL_CLOEXEC);
    struct epoll_event event = {.events = EPOLLIN};
    if (fd < 0) return -1;
    if (epoll_ctl(fd, EPOLL_CTL_ADD, link->fd, &event))
    {
        close(fd);
        return -1;
    }
    return fd;
}

/* Wait on either of two managed channels within a single receive deadline. */
int BP_EppWaitPair(const BP_EppLink *first, const BP_EppLink *second, unsigned wait_ms)
{
    if (!first || wait_ms > INT_MAX) return -1;
#ifdef BPNODE_ENABLE_SPP
    if (BP_SppQueued(first) || BP_SppQueued(second)) return 1;
#endif
    struct pollfd fds[] = {{.fd = first->fd, .events = POLLIN},
                           {.fd = second ? second->fd : -1, .events = POLLIN}};
    if (poll(fds, second ? 2 : 1, (int)wait_ms) < 0) return errno == EINTR ? 0 : -1;
    int events = fds[0].revents | fds[1].revents;
    if (events & (POLLERR | POLLHUP | POLLNVAL)) return -1;
    return (events & POLLIN) != 0;
}

/* Wait for readable packets without consuming the next datagram. */
int BP_EppWait(const BP_EppLink *link, unsigned wait_ms)
{
    return BP_EppWaitPair(link, NULL, wait_ms);
}

/* Keep the legacy single-packet API's silent discard behavior. A drain
 * distinguishes a valid idle packet from an invalid or misdirected SDU. */
static int read_socket(BP_EppLink *link, const uint8_t **wire, int strict)
{
    ssize_t n = recv(link->fd, link->packet, sizeof(link->packet), MSG_TRUNC);
    *wire = NULL;
    if (n < 0) return (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) ? 0 : -1;
    if ((size_t)n > sizeof(link->packet)) return -1;
#ifdef BPNODE_ENABLE_SPP
    if (link->spp)
    {
        unsigned seq;
        size_t length = BP_SppDecode(link->packet, n, link->apid, link->type, &seq, wire);
        if (!length || length > BP_EPP_LINK_MAX) return -1;
        return (int)length;
    }
#endif
    size_t h = BP_EppOffset(link->packet, n, BP_EPP_BUNDLE);
    if (!h)
    {
        if (!strict) return 0;
        const uint8_t *p = link->packet;
        if (!packet_header(p, n) || p[0] >> 2 != 0x38u) return -1;
        *wire = p; /* A consumed idle packet still costs one credit. */
        return 0;
    }
    if ((size_t)n - h > BP_EPP_LINK_MAX) return -1;
    *wire = link->packet + h;
    return (int)((size_t)n - h);
}

#ifdef BPNODE_ENABLE_SPP
/* Fill the bounded read-ahead queue without exceeding the configured packet budget. */
unsigned BP_SppPrefetch(BP_EppLink *link)
{
    if (!link) return 0;
    /* Keep full slots intact. Excess traffic stays in the socket. Bound
     * lock residence even on a large configured ring or invalid traffic. */
    for (unsigned i = 0; i < 32 && link->pending < link->slots; ++i)
    {
        const uint8_t *data;
        int n = read_socket(link, &data, 1);
        if (!n) break;
        unsigned tail = (link->head + link->pending) % link->slots;
        BP_SppSlot *slot = &link->queue[tail];
        slot->length = n;
        if (n > 0) memcpy(slot->data, data, (size_t)n);
        ++link->pending;
        if (n < 0) break;
    }
    return link->pending;
}
#endif

/* Read a complete packet and check its framing before handing it up. */
static int receive_packet(BP_EppLink *link, const uint8_t **wire, int strict)
{
#ifdef BPNODE_ENABLE_SPP
    if (link->pending)
    {
        BP_SppSlot *slot = &link->queue[link->head];
        link->head = (link->head + 1) % link->slots;
        --link->pending;
        *wire = slot->length > 0 ? slot->data : NULL;
        return slot->length;
    }
#endif
    return read_socket(link, wire, strict);
}

/* Process queued packets up to the supplied turn budget and propagate admission failure. */
int BP_EppDrain(BP_EppLink *link, unsigned budget, BP_EppAdmit admit, void *context)
{
    if (!link || !admit || !budget || budget > 32) return -1;
    int count = 0;
    for (unsigned i = 0; i < budget; ++i)
    {
        const uint8_t *wire;
        int n = receive_packet(link, &wire, 1);
        if (n < 0) return -1;
        if (!wire) break;
        if (!n) continue;
        if (admit(context, wire, (size_t)n)) return -1;
        ++count;
    }
    return count;
}

/* Process one available packet and pass a complete payload to the configured consumer. */
int BP_EppPoll(BP_EppLink *link, void *wire, size_t capacity)
{
    if (!link || !wire) return -1;
    const uint8_t *data;
    int n = receive_packet(link, &data, 0);
    if (n <= 0) return n;
    if ((size_t)n > capacity) return -1;
    memcpy(wire, data, (size_t)n);
    return n;
}
