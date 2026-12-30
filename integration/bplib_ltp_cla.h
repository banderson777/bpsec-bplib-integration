/* SPDX-License-Identifier: Apache-2.0
 * Linux BP LTP/UDP convergence layer. One all-red block per BP transfer.
 * A receiver has exactly one owner. Serialize poll, finish and close.
 */
#ifndef BPLIB_LTP_CLA_H
#define BPLIB_LTP_CLA_H
#include <stddef.h>
#include <stdint.h>

/** Opt in on each socket owner. Use custody only on a dedicated signal route.
 * 0 disables marking, 1 selects data, 2 selects custody. Control is automatic. */
int BP_LtpSetThreadTraffic(unsigned mode);

#define BP_LTP_MAX 17000u
/* Keep receiver session state between successive polls. */
typedef struct BP_LtpRx BP_LtpRx;

/** All durations use milliseconds. Zero checkpoint/report settings derive
 * independent timers from 2 * one_way_ms + margin_ms. Segment capacity
 * excludes transport headers. Sessions bounds concurrent receive blocks. */
typedef struct
{
    uint32_t one_way_ms, margin_ms, checkpoint_ms, report_ms;
    uint32_t max_retries, segment_bytes, sessions, suspend;
} BP_LtpOptions;
#define BP_LTP_DEFAULTS {0, 1000, 0, 0, 2, 1024, 2, 1}

/** Resolve derived intervals and validate limits. Input and output may alias. */
int BP_LtpResolve(const BP_LtpOptions *input, BP_LtpOptions *out);
/** Configure a newly opened induct before its first poll. */
int BP_LtpConfigure(BP_LtpRx *rx, const BP_LtpOptions *options);
/** Report temporary link availability, retaining incomplete sessions. */
void BP_LtpAvailable(BP_LtpRx *rx, int available);
/** Called without a CLA lock. Positive = open, zero = suspended, negative = stop. */
typedef int (*BP_LtpGate)(void *context);
/** One reliable all-red block. Set epp to 1 for EPI 1. A NULL gate is always open. */
int BP_LtpTransfer(int epp, const char *ip, uint16_t port, uint64_t engine,
                   const void *wire, size_t size, const BP_LtpOptions *options,
                   BP_LtpGate gate, void *context);

/** Bind an IPv4 induct for one sending engine and source IP. Returns NULL on error. */
BP_LtpRx *BP_LtpOpen(const char *bind_ip, uint16_t port, const char *peer_ip, uint64_t peer);
/** Under the receive lock, obtain a pollable readiness descriptor and
 * shorten wait_ms for pending deadlines. Close the returned fd after the
 * wait. A negative result allows the caller to fall back to polling. */
int BP_LtpWatch(BP_LtpRx *rx, unsigned *wait_ms);
/** Single owner only. Wait at most wait_ms (0..INT_MAX) for input,
 * shortened for report and expiry deadlines. Return 1 for data, 0 for
 * timeout or interrupt (poll again), -1 for errors, pending or paused.
 * Do not hold a shared lock during this wait. See BP_LtpWatch for shared use. */
int BP_LtpWait(BP_LtpRx *rx, unsigned wait_ms);
/** Bound UDP port (including a kernel allocation when opened with port zero). */
uint16_t BP_LtpPort(const BP_LtpRx *rx);
/** Release the induct and pending report. NULL is allowed. */
void BP_LtpClose(BP_LtpRx *rx);
/** Nonblocking. Returns bytes copied, zero for idle/control/replay or -1 for I/O failure.
 * After a positive result call BP_LtpFinish exactly once before polling again. */
int BP_LtpPoll(BP_LtpRx *rx, void *wire, size_t capacity);
/** Charge each received datagram against budget (1..32), including
 * rejected and control packets. Stop at first delivery, empty queue or
 * error. Call BP_LtpFinish once for each positive result. */
int BP_LtpPollLimited(BP_LtpRx *rx, void *wire, size_t capacity, unsigned budget);
/** Nonblocking BP_LtpPoll variant. Consume at most 32 queued datagrams
 * through the first complete block. The same BP_LtpFinish rule applies. */
int BP_LtpPollBurst(BP_LtpRx *rx, void *wire, size_t capacity);
/** Report only admitted blocks. A rejection permits the next checkpoint retry. */
void BP_LtpFinish(BP_LtpRx *rx, int accepted);
/** Concurrent single-segment sessions on one connected socket. Frames
 * remain owned by the caller until all reports validate or an error occurs.
 * On failure some frames may have arrived. Never release BP custody here. */
#define BP_LTP_WINDOW_MAX 16u
/* Describe one block submitted to the transmission window. */
typedef struct { const void *wire; size_t size; } BP_LtpFrame;
/** Service 4 only. Wrap 1..16 already serialized bundles as a CBOR sequence. */
int BP_LtpTransferBundles(int epp, const char *ip, uint16_t port, uint64_t engine,
                          const BP_LtpFrame *frames, unsigned count, const BP_LtpOptions *options,
                          BP_LtpGate gate, void *context);
/* Send the supplied frame window and report transport completion separately from BP custody. */
int BP_LtpSendWindow(int epp, const char *ip, uint16_t port, uint64_t engine,
                     const BP_LtpFrame *frames, unsigned count, unsigned timeout_ms, unsigned *repeats);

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
