/* SPDX-License-Identifier: Apache-2.0
 * CCSDS 133.1-B-3 packet boundary. SDLP_Channel is selected by the caller,
 * never serialized in the packet. One BP bundle or one LTP segment per SDU.
 */
#ifndef BPLIB_EPP_CLA_H
#define BPLIB_EPP_CLA_H
#include <stddef.h>
#include <stdint.h>

#define BP_EPP_LTP 1u
#define BP_EPP_BUNDLE 4u
#define BP_EPP_LINK_MAX 17000u

/** ENCAPSULATION.request, §§3.3.2, 4.1.2 and 4.2. Write a minimal header
 * for a nonempty SDU into eight writable octets. Returns header size or
 * zero on invalid EPI or size. Append the original bytes without a prefix. */
size_t BP_EppHeader(uint8_t header[8], unsigned epi, size_t size);

/** ENCAPSULATION.indication, §§3.3.3 and 4.3. Return the payload offset
 * after checking the complete packet and managed protocol. Zero means idle
 * or invalid. The returned slice remains owned by the packet provider. */
size_t BP_EppOffset(const uint8_t *packet, size_t size, unsigned expected);

/** Linux packet-service simulator for one managed, duplex UDP channel.
 * The caller serializes calls and supplies the expected neighbor endpoint.
 * Direct EPP has no delivery acknowledgment and never transfers BP custody. */
typedef struct BP_EppLink BP_EppLink;
/** Bind a channel. Port zero selects a temporary local port for lab peers. */
BP_EppLink *BP_EppOpen(const char *bind_ip, uint16_t port, const char *peer_ip, uint16_t peer_port);
/** Return the local port or zero on failure. */
uint16_t BP_EppPort(const BP_EppLink *link);
/** Release all resources. A null handle is permitted. */
void BP_EppClose(BP_EppLink *link);
/** Send a single serialized bundle. Zero denotes local handoff, -1 failure. */
int BP_EppSend(BP_EppLink *link, const void *wire, size_t size);
/** Nonblocking. Return bytes copied, zero on idle/no data, -1 on error. */
int BP_EppPoll(BP_EppLink *link, void *wire, size_t capacity);
#endif
