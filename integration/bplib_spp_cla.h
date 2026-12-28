/* SPDX-License-Identifier: Apache-2.0 */
#ifndef BPLIB_SPP_CLA_H
#define BPLIB_SPP_CLA_H
#include <stddef.h>
#include <stdint.h>

/* CCSDS 133.0-B-2, one complete BP wire image per unsegmented packet.
 * The APID/type pair is a managed channel. No secondary header or padding.
 * The stream provider's record length is never part of the packet. */
#define BP_SPP_HEADER 6u
#define BP_SPP_MAX_DATA 65536u
#define BP_SPP_MAX_PACKET (BP_SPP_HEADER + BP_SPP_MAX_DATA)

/** Serialize a packet. The caller owns the counter per APID and advances
 * it modulo 16384 after local handoff. Payload and output may overlap.
 * Return written bytes, or zero on failure without changing the output. */
size_t BP_SppEncode(uint8_t *out, size_t capacity, unsigned apid, unsigned type,
                    unsigned sequence, const uint8_t *bundle, size_t length);

/** Validate the complete packet before handing its data to the BPA.
 * Returns the borrowed data length or zero. No outputs change on failure. */
size_t BP_SppDecode(const uint8_t *packet, size_t length, unsigned apid,
                    unsigned type, unsigned *sequence, const uint8_t **bundle);
#endif
