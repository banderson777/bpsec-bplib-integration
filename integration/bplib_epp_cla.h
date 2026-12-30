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
#ifdef BPNODE_ENABLE_SPP
/** Select SPP framing before publishing the newly opened packet channel. */
int BP_SppConfigure(BP_EppLink *link, unsigned apid, unsigned type);
#define BP_SPP_RX_MAX_SLOTS 256u
#define BP_SPP_RX_MAX_BYTES (16u * 1024u * 1024u)
/** Set the optional SPP FIFO depth and socket receive request before publishing
 * the channel. Zero uses direct reads or the kernel default respectively.
 * Returns the actual SO_RCVBUF (including Linux bookkeeping), or -1. */
int BP_SppBuffer(BP_EppLink *link, unsigned slots, unsigned bytes);
/** Drain at most 32 datagrams into free slots, without running BP or changing
 * custody. Returns pending entries. A malformed packet costs one entry. */
unsigned BP_SppPrefetch(BP_EppLink *link);
/* Report queued space packets still available for processing. */
unsigned BP_SppQueued(const BP_EppLink *link);
#endif
/** Return the local port or zero on failure. */
uint16_t BP_EppPort(const BP_EppLink *link);
/** Release all resources. A null handle is permitted. */
void BP_EppClose(BP_EppLink *link);
/** Send a single serialized bundle. Zero denotes local handoff, -1 failure. */
int BP_EppSend(BP_EppLink *link, const void *wire, size_t size);
/** Nonblocking. Return bytes copied, zero on idle/no data, -1 on error. */
int BP_EppPoll(BP_EppLink *link, void *wire, size_t capacity);
/** Wait for either connected channel without consuming data. second may be
 * NULL. Return 1 on readiness, 0 on timeout/interruption, -1 on error.
 * The owner must keep the channels open. wait_ms may be 0..INT_MAX. */
int BP_EppWaitPair(const BP_EppLink *first, const BP_EppLink *second, unsigned wait_ms);
/* Wait for readable packets without consuming the next datagram. */
int BP_EppWait(const BP_EppLink *link, unsigned wait_ms);
/** Create an independent Linux readiness watch or return -1. The caller
 * closes the descriptor. Detach on channel close without pinning the port. */
int BP_EppWatch(const BP_EppLink *link);

/** Borrow one validated bundle only until the callback returns. Do not
 * reenter or close the link. Return zero to continue or nonzero to stop
 * with an error. Earlier admissions remain committed. */
typedef int (*BP_EppAdmit)(void *context, const uint8_t *wire, size_t size);
/** Process up to 1..32 datagrams including idle input. Stop on empty,
 * malformed input, socket or admission failure. Return admissions or -1. */
int BP_EppDrain(BP_EppLink *link, unsigned budget, BP_EppAdmit admit, void *context);
#endif
