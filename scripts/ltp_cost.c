/* SPDX-License-Identifier: Apache-2.0
 * Single-threaded loopback measurement process. No keys or packets logged.
 * These Linux wrappers are linked only into the isolated test worker. */
#define _GNU_SOURCE
#include "bplib_ltp_cla.h"
#include "bplib_bsl_security.h"
#include <stdint.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <unistd.h>

#define HOST "127.0.0.1"
static uint64_t bytes, packets;

/* Update traffic counters for this measurement. */
static ssize_t count(ssize_t n)
{
    if (n > 0) { bytes += n; ++packets; }
    return n;
}

/* Observe sendmsg calls while forwarding them to the system implementation. */
ssize_t sendmsg(int fd, const struct msghdr *msg, int flags)
{
    return count(syscall(SYS_sendmsg, fd, msg, flags));
}

/* Observe sendto calls while forwarding them to the system implementation. */
ssize_t sendto(int fd, const void *buf, size_t n, int flags,
               const struct sockaddr *addr, socklen_t len)
{
    return count(syscall(SYS_sendto, fd, buf, n, flags, addr, len));
}

/* Observe send calls while forwarding them to the system implementation. */
ssize_t send(int fd, const void *buf, size_t n, int flags)
{
    return sendto(fd, buf, n, flags, NULL, 0);
}

/* Read the measured outbound byte count. */
uint64_t iso_bytes(void) { return bytes; }
/* Read the measured outbound packet count. */
uint64_t iso_packets(void) { return packets; }

static const BP_LtpOptions options = {0, 1000, 1000, 1000, 2, 1024, 2, 1};

/* Initialize the native contact for the selected trial. */
BP_LtpRx *iso_open(uint16_t port, uint64_t peer)
{
    BP_LtpRx *rx = BP_LtpOpen(HOST, port, HOST, peer);
    if (!rx || BP_LtpConfigure(rx, &options)) abort();
    return rx;
}

/* Submit the current test payload to the native contact. */
int iso_send(uint16_t port, uint64_t engine, const void *wire, size_t size)
{
    return BP_LtpTransfer(0, HOST, port, engine, wire, size, &options, NULL, NULL);
}

/* Poll the test contact for incoming traffic. */
int iso_poll(BP_LtpRx *rx, void *out, size_t cap, unsigned wait_ms)
{
    if (BP_LtpWait(rx, wait_ms) < 0) return -1;
    return BP_LtpPollBurst(rx, out, cap);
}

/* Initialize the measurement or protection context for this run. */
int iso_init(int source, const uint8_t *aes, const uint8_t *mac)
{
    return BPLib_BSL_EppInit(source ? 10 : 50, aes, source ? NULL : mac, source ? mac : NULL);
}

/* The direct mission build binds CCS from ipn:50.0 to ipn:10.0. */
size_t iso_transform(int ccs, int protect, const void *in, size_t len, void *out, size_t cap)
{
    size_t used = 0;
    int rc = ccs ? BPLib_BSL_EppCcs(protect, in, len, out, cap, &used)
                 : BPLib_BSL_SecurityTransform(protect, in, len, out, cap, &used);
    return rc == 0 ? used : 0;
}
