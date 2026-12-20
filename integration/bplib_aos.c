/* SPDX-License-Identifier: Apache-2.0 */
#include "bplib_aos.h"
#include "bplib_epp_cla.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#define COUNT_MASK 0xffffffu
#define IDLE_ZONE 0x7feu
#define CONTINUATION 0x7ffu

/* Never allocate from a wire length. A channel holds at most one partial packet. */
struct BP_Aos
{
    unsigned channel, epi;
    uint32_t tx, expected;
    bool acquired;
    size_t zone, used, total;
    uint8_t pending[BP_AOS_MAX_PACKET];
};

BP_Aos *BP_AosOpen(unsigned scid, unsigned vcid, size_t frame, unsigned epi, uint32_t initial)
{
    if (scid > 255 || vcid > 62 || frame < 16 || frame > BP_AOS_MAX_FRAME ||
        (epi != BP_EPP_BUNDLE && epi != BP_EPP_LTP) || initial > COUNT_MASK) return NULL;
    BP_Aos *a = calloc(1, sizeof(*a));
    if (a)
    {
        a->channel = 0x4000u | (scid << 6) | vcid;
        a->zone = frame - 8;
        a->tx = initial;
        a->epi = epi;
    }
    return a;
}

void BP_AosClose(BP_Aos *a)
{
    free(a);
}

/** A packet always starts at zero in this profile. A short final continuation
 * points to the first one-octet idle packet. No header starts in a full one. */
static unsigned pointer(size_t used, size_t n, size_t zone)
{
    if (!used) return 0;
    return n == zone ? CONTINUATION : (unsigned)n;
}

size_t BP_AosEncode(BP_Aos *a, const uint8_t *packet, size_t size,
                    uint8_t *frames, size_t capacity)
{
    if (!a || !frames || size > BP_AOS_MAX_PACKET ||
        (size ? !BP_EppOffset(packet, size, a->epi) : packet != NULL)) return 0;
    size_t count = size ? (size + a->zone - 1) / a->zone : 1;
    size_t bytes = count * (a->zone + 8);
    if (bytes > capacity) return 0;
    size_t used = 0;
    for (size_t i = 0; i < count; ++i)
    {
        size_t n = size - used < a->zone ? size - used : a->zone;
        unsigned fhp = size ? pointer(used, n, a->zone) : IDLE_ZONE;
        uint8_t *f = frames + i * (a->zone + 8);
        f[0] = (uint8_t)(a->channel >> 8);
        f[1] = (uint8_t)a->channel;
        f[2] = (uint8_t)(a->tx >> 16);
        f[3] = (uint8_t)(a->tx >> 8);
        f[4] = (uint8_t)a->tx;
        f[5] = 0;
        f[6] = (uint8_t)(fhp >> 8);
        f[7] = (uint8_t)fhp;
        a->tx = (a->tx + 1) & COUNT_MASK;
        if (n) memcpy(f + 8, packet + used, n);
        memset(f + 8 + n, size ? 0xe0 : 0, a->zone - n);
        used += n;
    }
    return bytes;
}

int BP_AosReceive(BP_Aos *a, const uint8_t *f, size_t size, uint8_t *packet, size_t capacity)
{
    if (!a || !f || !packet || size < 2) return -1;
    if (((unsigned)f[0] << 8 | f[1]) != a->channel) return 0;
    if (size != a->zone + 8) goto reject;
    uint32_t seq = ((uint32_t)f[2] << 16) | ((uint32_t)f[3] << 8) | f[4];
    if (a->acquired)
    {
        /* Half-range ordering is a lab policy. Duplicates cannot rewind or
         * destroy an in-progress assembly. A new packet can follow a gap. */
        uint32_t gap = (seq - a->expected) & COUNT_MASK;
        if (gap >= 0x800000u) return -1;
        if (gap) a->used = 0;
    }
    a->expected = (seq + 1) & COUNT_MASK;
    a->acquired = true;
    if (f[5]) goto reject;
    unsigned fhp = (unsigned)f[6] << 8 | f[7];
    const uint8_t *zone = f + 8;
    if (fhp == IDLE_ZONE)
    {
        a->used = 0;
        return 0;
    }
    if (!fhp)
    {
        /* Minimum zone size covers even the longest EPP header. */
        a->used = 0;
        size_t h = (size_t)1 << (zone[0] & 3u);
        if (h == 1 || (zone[0] >> 2) != (0x38u | a->epi)) goto reject;
        a->total = 0;
        for (size_t i = h / 2; i < h; ++i) a->total = (a->total << 8) | zone[i];
        if (a->total <= h || a->total > BP_AOS_MAX_PACKET) goto reject;
    }
    else if (!a->used) goto reject;
    size_t n = a->total - a->used;
    if (n > a->zone) n = a->zone;
    if (fhp != pointer(a->used, n, a->zone)) goto reject;
    for (size_t i = n; i < a->zone; ++i)
        if (zone[i] != 0xe0) goto reject;
    memcpy(a->pending + a->used, zone, n);
    a->used += n;
    if (a->used != a->total) return 0;
    a->used = 0;
    if (capacity < a->total || !BP_EppOffset(a->pending, a->total, a->epi)) return -1;
    memcpy(packet, a->pending, a->total);
    return (int)a->total;
reject:
    a->used = 0;
    return -1;
}
