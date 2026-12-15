/* SPDX-License-Identifier: Apache-2.0
 * Loopback-only CLA fixture for the native Rust cFS Software Bus smoke test.
 * This is a wire echo peer, not a forwarding BPA or a custody agent.
 */
#include "bplib_ltp_cla.h"
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

/** Advertise an ephemeral port, then relay three complete BP blocks unchanged.
 * The bounded lifetime also covers a failed native application startup. */
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    char *end;
    long dest = strtol(argv[1], &end, 10);
    if (*end || dest < 1 || dest > 65535) return 2;
    /* The independent C induct must enforce EPI 1 in the mixed EPP case. */
    BP_LtpRx *rx;
#ifdef BPNODE_ENABLE_EPP
    if (getenv("BP_TEST_EPP"))
        rx = BP_LtpOpenEpp("127.0.0.1", 0, "127.0.0.1", 2097153);
    else
#else
    if (getenv("BP_TEST_EPP")) return 2;
#endif
        rx = BP_LtpOpen("127.0.0.1", 0, "127.0.0.1", 2097153);
    if (!rx) return 1;
    printf("port %u\n", (unsigned)BP_LtpPort(rx));
    fflush(stdout);
    uint8_t wire[BP_LTP_MAX];
    unsigned count = 0;
    for (unsigned i = 0; i < 12000 && count < 3; ++i)
    {
        int n = BP_LtpPoll(rx, wire, sizeof(wire));
        if (n < 0) break;
        if (n == 0)
        {
            usleep(1000);
            continue;
        }
        BP_LtpFinish(rx, 1);
        int status;
#ifdef BPNODE_ENABLE_EPP
        if (getenv("BP_TEST_EPP"))
            status = BP_LtpSendEpp("127.0.0.1", (uint16_t)dest, 2097154, wire, (size_t)n, 1000);
        else
#endif
            status = BP_LtpSend("127.0.0.1", (uint16_t)dest, 2097154, wire, (size_t)n, 1000);
        if (status) break;
        printf("C LTP peer returned %d bytes\n", n);
        ++count;
    }
    BP_LtpClose(rx);
    return count == 3 ? 0 : 1;
}
