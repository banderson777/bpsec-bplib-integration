/* SPDX-License-Identifier: Apache-2.0
 * Single-channel packet provider. Both sides use 32-bit BE record lengths.
 * Truncation or an invalid packet closes the stream without publishing it. */
#include "bplib_spp_cla.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Parse a numeric setting within the supported range. */
static unsigned number(const char *s, unsigned limit)
{
    if (!*s || strspn(s, "0123456789") != strlen(s)) exit(2);
    unsigned long value = strtoul(s, NULL, 10);
    if (value > limit) exit(2);
    return (unsigned)value;
}

/* Run the configured SPP peer and report failure to the caller. */
int main(int argc, char **argv)
{
    if (argc != 5 || (strcmp(argv[1], "tx") && strcmp(argv[1], "rx")))
    {
        fputs("usage: spp_peer tx|rx APID TYPE INITIAL_SEQUENCE\n", stderr);
        return 2;
    }
    const int tx = !strcmp(argv[1], "tx");
    const unsigned apid = number(argv[2], 2046), type = number(argv[3], 1);
    unsigned seq = number(argv[4], 16383);
    static uint8_t buf[BP_SPP_MAX_PACKET];
    for (;;)
    {
        uint8_t size[4];
        size_t n = fread(size, 1, 4, stdin);
        if (!n && feof(stdin) && !ferror(stdin)) return 0;
        if (n != 4) return 1;
        uint32_t length = ((uint32_t)size[0] << 24) | ((uint32_t)size[1] << 16) |
                          ((uint32_t)size[2] << 8) | size[3];
        if (!length || length > (tx ? BP_SPP_MAX_DATA : BP_SPP_MAX_PACKET) ||
            fread(buf, 1, length, stdin) != length)
            return 1;
        const uint8_t *output = buf;
        n = tx ? BP_SppEncode(buf, sizeof(buf), apid, type, seq, buf, length)
               : BP_SppDecode(buf, length, apid, type, &seq, &output);
        if (!n) return 1;
        for (unsigned i = 0; i < 4; ++i) size[i] = (uint8_t)(n >> (24 - i * 8));
        if (fwrite(size, 1, 4, stdout) != 4 || fwrite(output, 1, n, stdout) != n || fflush(stdout))
            return 1;
        seq = (seq + 1) & 16383;
    }
}
