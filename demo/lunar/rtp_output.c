/* SPDX-License-Identifier: Apache-2.0
 * Publish ordered, authenticated BPD1 outputs over loopback RTP/UDP.
 * Run in a fresh Houston output directory. Never read staging or receipt files.
 */
#define _POSIX_C_SOURCE 200809L
#include <arpa/inet.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

/* Decode a 16-bit field from the incoming packet. */
static unsigned read16(const unsigned char *p)
{
    return ((unsigned)p[0] << 8) | p[1];
}

/* Run the RTP output adapter and report failure to the caller. */
int main(void)
{
    const char *index = getenv("SUIT_INDEX");
    if (index && (strlen(index) != 1 || *index < '1' || *index > '3')) return 1;
    unsigned suit = index ? (unsigned)(*index - '0') : 0;
    const char *transport = getenv("LUNAR_LOCAL_RTP");
    int local = transport && !strcmp(transport, "1");
    int fd = local ? STDIN_FILENO : socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in dst = {.sin_family = AF_INET, .sin_port = htons(46721 + 2 * suit),
                              .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    if (fd < 0 || (!local && connect(fd, (struct sockaddr *)&dst, sizeof(dst)))) return 1;
    const char *mode = getenv("LUNAR_CREW");
    int crew = mode && !strcmp(mode, "3");
    unsigned count = 0, next[3] = {0}, seen[3] = {0}, packets = 0, idle = 0;
    unsigned char buf[7581], ssrc[3][4] = {{0}};
    for (;;) {
        char path[64];
        snprintf(path, sizeof(path), "ground-%06u.ts", count);
        FILE *f = fopen(path, "rb");
        if (!f) {
            if (errno != ENOENT || ++idle > 15000) return 2;
            FILE *end = fopen("complete", "rb");
            if (end) {
                size_t n = fread(buf, 1, sizeof(buf), end);
                if (ferror(end) || fclose(end) || n != 40 || memcmp(buf, "BPE1", 4)) return 3;
                unsigned total = (read16(buf + 20) << 16) | read16(buf + 22);
                if (count == total && packets) break;
                if (count > total || total > 100000) return 4;
            }
            nanosleep(&(struct timespec){.tv_nsec=4000000}, NULL);
            continue;
        }
        size_t n = fread(buf, 1, sizeof(buf), f);
        if (ferror(f) || fclose(f) || !n || n == sizeof(buf) || ++count > 100000) return 5;
        idle = 0;
        for (size_t pos = 0; pos < n;) {
            if (n - pos < 2) return 6;
            unsigned len = read16(buf + pos);
            pos += 2;
            unsigned char *rtp = buf + pos;
            if (len < 13 || len > 1500 || len > n - pos ||
                rtp[0] != 0x80 || (rtp[1] & 127) != 96) return 7;
            unsigned seq = read16(rtp + 2);
            unsigned source = (read16(rtp + 8) << 16) | read16(rtp + 10);
            if (suit && source != 1000 + suit) return 8;
            if (crew && (source < 1001 || source > 1003)) return 8;
            unsigned ch = crew ? source - 1001 : 0;
            if (seen[ch] && (seq != next[ch] || memcmp(ssrc[ch], rtp + 8, 4))) return 8;
            memcpy(ssrc[ch], rtp + 8, 4);
            seen[ch] = 1;
            next[ch] = (seq + 1) & 65535;
            if (send(fd, rtp, len, 0) != (ssize_t)len) return 9;
            packets++;
            pos += len;
            nanosleep(&(struct timespec){.tv_nsec=100000}, NULL);
        }
    }
    printf("%u segments, %u packets\n", count, packets);
    return close(fd) != 0;
}
