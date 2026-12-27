/* SPDX-License-Identifier: Apache-2.0
 * Independent native Rust/cFE smoke peer. Each direction uses EPI 4.
 * Echoing the same bundle here is a test fixture, never a routing policy.
 */
#include "bplib_epp_cla.h"
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

/** Announce a private loopback port. Return three bundles or fail within
 * the startup budget so a missing endpoint cannot hang the test runner. */
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    char *end;
    long port = strtol(argv[1], &end, 10);
    if (*end || port < 1 || port > 65535) return 2;
    BP_EppLink *link = BP_EppOpen("127.0.0.1", 0, "127.0.0.1", (uint16_t)port);
    if (!link) return 1;
    printf("port %u\n", (unsigned)BP_EppPort(link));
    fflush(stdout);
    uint8_t wire[BP_EPP_LINK_MAX];
    unsigned count = 0;
    for (unsigned i = 0; i < 12000 && count < 3; ++i)
    {
        int n = BP_EppPoll(link, wire, sizeof(wire));
        if (n < 0) break;
        if (!n)
        {
            if (BP_EppWait(link, 1) < 0) break;
            continue;
        }
        if (BP_EppSend(link, wire, (size_t)n)) break;
        printf("C EPP peer returned %d bytes\n", n);
        ++count;
    }
    BP_EppClose(link);
    return count == 3 ? 0 : 1;
}
