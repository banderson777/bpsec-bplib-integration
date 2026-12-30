/* SPDX-License-Identifier: Apache-2.0 */
#include "bplib_bsl_security.h"
#include <stdio.h>
#include <string.h>
#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "flow check failed at %d\n", __LINE__); return 1; } } while (0)

/** Verify topology, role-specific keys, slot assignment and legacy compatibility. */
int main(void)
{
    const char *path = "101,4021,77";
    unsigned char aes[32] = {1}, up[64] = {2}, down[64] = {3};
    BPLib_FlowPath p;
    CHECK(!BPLib_BSL_FlowPath(path, 1, &p) && p.local == 101 && !p.previous && p.next == 77);
    CHECK(!BPLib_BSL_FlowPath(path, 2, &p) && p.local == 77 && p.previous == 101 && p.next == 4021);
    CHECK(!BPLib_BSL_FlowPath(path, 5, &p) && p.local == 4021 && p.previous == 77 && !p.next);
    CHECK(!BPLib_BSL_FlowPath("101,4021", 5, &p) && p.previous == 101);
    CHECK(BPLib_BSL_FlowPath("101,4021", 2, &p));
    CHECK(!BPLib_BSL_RoverPath("suit", 2, &p) && p.local == 20 && p.previous == 10 && p.next == 40);
    const char *bad[] = {NULL,"", "0,2","1,0","-1,2","1,+2","1,02","1,2,","1,2,3,4",
                         "1,1","1,2,1","1,2,2","1,4294967296","1,2,0","science"};
    for (size_t i = 0; i < sizeof bad / sizeof bad[0]; ++i)
        CHECK(BPLib_BSL_FlowPath(bad[i], 1, &p));
    CHECK(BPLib_BSL_FlowInit(path, 2, aes, up, down));
    CHECK(BPLib_BSL_FlowInit(path, 2, NULL, up, up));
    CHECK(BPLib_BSL_FlowInit(path, 1, aes, up, down));
    CHECK(BPLib_BSL_FlowInit(path, 5, NULL, up, NULL));
    CHECK(!BPLib_BSL_FlowInit(path, 1, aes, NULL, down));
    CHECK(BPLib_BSL_FlowInit(path, 2, NULL, up, down));
    BPLib_BSL_SecurityClose();
    CHECK(!BPLib_BSL_FlowInit(path, 2, NULL, up, down));
    BPLib_BSL_SecurityClose();
    CHECK(!BPLib_BSL_FlowInit(path, 5, aes, up, NULL));
    BPLib_BSL_SecurityClose();
    return 0;
}
