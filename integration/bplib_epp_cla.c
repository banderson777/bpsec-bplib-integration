/* SPDX-License-Identifier: Apache-2.0
 * CCSDS 133.1-B-3 and 734.20-O-1 B2.1.6. Keep wire encoding independent
 * of Linux channel emulation. Packet Length includes the entire header.
 */
#include "bplib_epp_cla.h"
#include <arpa/inet.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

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

size_t BP_EppOffset(const uint8_t *packet, size_t size, unsigned expected)
{
    if (!packet || !size || size > UINT32_MAX ||
        (expected != BP_EPP_BUNDLE && expected != BP_EPP_LTP) ||
        (packet[0] >> 2) != (0x38u | expected)) return 0;
    size_t h = 1u << (packet[0] & 3u);
    /* Length code 00 and absent SDUs are idle only. Accept user metadata
     * in the high nibble. This profile reserves the defined field as zero. */
    if (h == 1 || size <= h || (h >= 4 && (packet[1] & 15u)) ||
        (h == 8 && (packet[2] || packet[3]))) return 0;
    uint32_t total = 0;
    for (size_t i = h / 2; i < h; ++i) total = (total << 8) | packet[i];
    return total == size ? h : 0;
}

/* One UDP datagram models a packet-service indication. The connected
 * socket restricts the source IP and port. No length prefix or reply. */
struct BP_EppLink
{
    int fd;
    uint8_t packet[BP_EPP_LINK_MAX + 8];
};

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

uint16_t BP_EppPort(const BP_EppLink *link)
{
    struct sockaddr_in addr;
    socklen_t len = sizeof(addr);
    return link && !getsockname(link->fd, (struct sockaddr *)&addr, &len) ? ntohs(addr.sin_port) : 0;
}

void BP_EppClose(BP_EppLink *link)
{
    if (link)
    {
        close(link->fd);
        free(link);
    }
}

int BP_EppSend(BP_EppLink *link, const void *wire, size_t size)
{
    uint8_t header[8];
    size_t h = BP_EppHeader(header, BP_EPP_BUNDLE, size);
    if (!link || !wire || !h || size > BP_EPP_LINK_MAX) return -1;
    struct iovec vec[] = {{header, h}, {(void *)wire, size}};
    struct msghdr msg = {.msg_iov = vec, .msg_iovlen = 2};
    return sendmsg(link->fd, &msg, 0) == (ssize_t)(h + size) ? 0 : -1;
}

int BP_EppPoll(BP_EppLink *link, void *wire, size_t capacity)
{
    if (!link || !wire) return -1;
    ssize_t n = recv(link->fd, link->packet, sizeof(link->packet), MSG_TRUNC);
    if (n < 0) return (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) ? 0 : -1;
    if ((size_t)n > sizeof(link->packet)) return -1;
    size_t h = BP_EppOffset(link->packet, n, BP_EPP_BUNDLE);
    if (!h) return 0;
    size_t size = (size_t)n - h;
    if (size > capacity || size > BP_EPP_LINK_MAX) return -1;
    memcpy(wire, link->packet + h, size);
    return (int)size;
}
