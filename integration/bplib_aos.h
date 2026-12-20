/* SPDX-License-Identifier: Apache-2.0
 * Fixed AOS M_PDU lab profile, CCSDS 732.0-B-4 §§4.1.2, 4.1.4.2.
 * One ordered channel per direction. No optional frame fields or coding.
 */
#ifndef BP_AOS_H
#define BP_AOS_H
#include <stddef.h>
#include <stdint.h>

#define BP_AOS_MAX_FRAME 2054u
#define BP_AOS_MAX_PACKET 17104u /* Native LTP block plus LTP and EPP headers. */
typedef struct BP_Aos BP_Aos;

/** Allocate bounded state for one duplex test channel. SCID is 0..255,
 * VCID 0..62, frame size 16..2054, EPI 1 or 4. Initial local counter is
 * 24 bits. First inbound counter is acquired independently. NULL on error. */
BP_Aos *BP_AosOpen(unsigned scid, unsigned vcid, size_t frame, unsigned epi, uint32_t initial);
/** Release partial data and counters. Calls on one handle must be serialized. */
void BP_AosClose(BP_Aos *channel);
/** Encode one complete EPP packet into consecutive fixed-length frames.
 * NULL with zero bytes explicitly requests an idle-only frame. Input and
 * output must not overlap. Zero indicates failure without consuming a count. */
size_t BP_AosEncode(BP_Aos *channel, const uint8_t *packet, size_t size,
                    uint8_t *frames, size_t capacity);
/** Consume exactly one frame. Returns complete EPP bytes copied, zero for
 * idle, continuation or another channel, -1 for invalid/stale input or
 * insufficient output capacity. A gap abandons a partial packet. */
int BP_AosReceive(BP_Aos *channel, const uint8_t *frame, size_t size,
                  uint8_t *packet, size_t capacity);
#endif
