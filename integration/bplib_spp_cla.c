/* SPDX-License-Identifier: Apache-2.0 */
#include "bplib_spp_cla.h"
#include <string.h>

/* Check the managed parameters before processing a space packet. */
static int managed(unsigned apid, unsigned type)
{
    return apid < 0x7ffu && type <= 1;
}

/* Frame a payload with the managed APID and sequence fields within caller capacity. */
size_t BP_SppEncode(uint8_t *out, size_t capacity, unsigned apid, unsigned type,
                    unsigned sequence, const uint8_t *bundle, size_t length)
{
    if (!out || !bundle || !managed(apid, type) || sequence >= 16384 ||
        !length || length > BP_SPP_MAX_DATA || capacity < length + BP_SPP_HEADER)
        return 0;
    memmove(out + BP_SPP_HEADER, bundle, length);
    out[0] = (uint8_t)((type << 4) | (apid >> 8));
    out[1] = (uint8_t)apid;
    out[2] = (uint8_t)(0xc0 | (sequence >> 8));
    out[3] = (uint8_t)sequence;
    out[4] = (uint8_t)((length - 1) >> 8);
    out[5] = (uint8_t)(length - 1);
    return length + BP_SPP_HEADER;
}

/* Check managed packet identity, framing and sequence data before exposing payload bytes. */
size_t BP_SppDecode(const uint8_t *packet, size_t length, unsigned apid,
                    unsigned type, unsigned *sequence, const uint8_t **bundle)
{
    if (!packet || !sequence || !bundle || !managed(apid, type) ||
        length <= BP_SPP_HEADER || length > BP_SPP_MAX_PACKET)
        return 0;
    unsigned id = ((unsigned)packet[0] << 8) | packet[1];
    size_t data = ((size_t)packet[4] << 8) + packet[5] + 1;
    if (id != ((type << 12) | apid) || (packet[2] & 0xc0) != 0xc0 ||
        data != length - BP_SPP_HEADER)
        return 0;
    *sequence = ((packet[2] & 63u) << 8) | packet[3];
    *bundle = packet + BP_SPP_HEADER;
    return data;
}
