/* SPDX-License-Identifier: Apache-2.0
 * Linux BP LTP/UDP convergence layer. One all-red block per datagram.
 * A receiver has exactly one owner. Serialize poll, finish and close.
 */
#ifndef BPLIB_LTP_CLA_H
#define BPLIB_LTP_CLA_H
#include <stddef.h>
#include <stdint.h>

#define BP_LTP_MAX 17000u
typedef struct BP_LtpRx BP_LtpRx;

/** Bind an IPv4 induct for one sending engine and source IP. Returns NULL on error. */
BP_LtpRx *BP_LtpOpen(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer);
/** Bound UDP port (including a kernel allocation when opened with port zero). */
uint16_t BP_LtpPort(const BP_LtpRx *rx);
/** Release the induct and pending report. NULL is allowed. */
void BP_LtpClose(BP_LtpRx *rx);
/** Nonblocking. Returns bytes copied, zero for idle/control/replay or -1 for I/O failure.
 * After a positive result call BP_LtpFinish exactly once before polling again. */
int BP_LtpPoll(BP_LtpRx *rx, void *wire, size_t capacity);
/** Report only admitted blocks. A rejection permits the next checkpoint retry. */
void BP_LtpFinish(BP_LtpRx *rx, int accepted);
/** Send one block, retry twice, require a matching complete report and send its ACK.
 * Returns zero on success, -1 otherwise. No result is a BP custody signal. */
int BP_LtpSend(const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
               unsigned timeout_ms);
#ifdef BPNODE_ENABLE_EPP
/** Receive LTP segments in EPP and encapsulate every outgoing report. */
BP_LtpRx *BP_LtpOpenEpp(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer);
/** Send an EPP-encapsulated checkpoint and require an EPP-encapsulated report. */
int BP_LtpSendEpp(const char *ip, uint16_t port, uint64_t engine, const void *wire, size_t size,
                  unsigned timeout_ms);
#endif
#endif
