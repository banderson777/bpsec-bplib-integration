/* SPDX-License-Identifier: Apache-2.0
 * Receive-only RFC 7242 contact. Keep the BP decoder and its validation
 * unchanged. A complete transfer is presented as one logical DATA segment.
 */
#ifndef BPLAB_TCPCLV3_INDUCT_H
#define BPLAB_TCPCLV3_INDUCT_H

#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <sys/socket.h>

#define BPLAB_V3_LIMIT 65536u
#define BPLAB_V3_HEADER 4u

struct bplab_v3_rx {
    bool ack;
    size_t offset, end;
    uint8_t frame[BPLAB_V3_HEADER + BPLAB_V3_LIMIT];
};

/* Transfer the requested byte count or report a stream failure. */
static bool bplab_v3_exact(int fd, uint8_t *bytes, size_t n, bool writing)
{
    while (n) {
        ssize_t k = writing ? send(fd, bytes, n, MSG_NOSIGNAL) : recv(fd, bytes, n, 0);
        if (k < 0 && errno == EINTR) continue;
        if (k <= 0) return false;
        n -= (size_t)k;
        bytes += k;
    }
    return true;
}

/* The configured limit fits in three base-128 digits. */
static size_t bplab_v3_encode(uint8_t *p, size_t n)
{
    size_t used = 0;
    if (n >= 16384) p[used++] = (uint8_t)(0x80 | (n >> 14));
    if (n >= 128) p[used++] = (uint8_t)(0x80 | ((n >> 7) & 127));
    p[used++] = (uint8_t)(n & 127);
    return used;
}

/* Process the record framing for an incoming TCPCLv3 transfer. */
static bool bplab_v3_record(struct bplab_v3_rx *rx, int fd)
{
    size_t total = 0;
    for (;;) {
        uint8_t type, byte;
        if (!bplab_v3_exact(fd, &type, 1, false)) return false;
        if (type == 0x40) continue; /* KEEPALIVE */
        if ((type & 0xfc) != 0x10 || !!(type & 2) != !total) return false;
        size_t n = 0;
        for (unsigned i = 0; ; ++i) {
            if (i >= 3 || !bplab_v3_exact(fd, &byte, 1, false)) return false;
            if (!i && byte == 0x80) return false;
            n = (n << 7) | (byte & 127);
            if (!(byte & 128)) break;
        }
        if (!n || n > BPLAB_V3_LIMIT - total) return false;
        if (!bplab_v3_exact(fd, rx->frame + BPLAB_V3_HEADER + total, n, false)) return false;
        total += n;
        if (!(type & 1) && total == BPLAB_V3_LIMIT) return false;
        if (rx->ack) {
            /* Link receipt only. No custody or BP admission is implied. */
            uint8_t reply[4] = {0x20};
            size_t size = 1 + bplab_v3_encode(reply + 1, total);
            if (!bplab_v3_exact(fd, reply, size, true)) return false;
        }
        if (type & 1) break;
    }
    uint8_t header[BPLAB_V3_HEADER] = {0x13};
    size_t length = 1 + bplab_v3_encode(header + 1, total);
    rx->offset = BPLAB_V3_HEADER - length;
    rx->end = BPLAB_V3_HEADER + total;
    memcpy(rx->frame + rx->offset, header, length);
    return true;
}
#endif
