/* SPDX-License-Identifier: Apache-2.0
 * Independent AOS wire vector and receiver fault checks. */
#include "bplib_aos.h"
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr,"check failed at %d\n",__LINE__); return 1; } } while (0)

/** A 12-byte EPI 4 packet crosses the counter wrap in two 16-byte frames.
 * Check first idle position, wrong VC isolation, duplicate and gap behavior. */
int main(void)
{
    const uint8_t packet[] = {0xf1,12,1,2,3,4,5,6,7,8,9,10};
    const uint8_t expected[] = {
        0x4a,0x83,255,255,255,0,0,0, 0xf1,12,1,2,3,4,5,6,
        0x4a,0x83,0,0,0,0,0,4, 7,8,9,10,0xe0,0xe0,0xe0,0xe0
    };
    CHECK(!BP_AosOpen(42,63,16,4,0));
    CHECK(!BP_AosOpen(42,3,15,4,0));
    BP_Aos *a = BP_AosOpen(42,3,16,4,0xffffff);
    uint8_t frames[32], out[12];
    CHECK(a);
    CHECK(!BP_AosEncode(a,packet,12,frames,31));
    CHECK(BP_AosEncode(a,packet,12,frames,32)==32);
    CHECK(!memcmp(frames,expected,32));
    CHECK(!BP_AosReceive(a,frames,16,out,12));
    CHECK(BP_AosReceive(a,frames,16,out,12)<0);
    frames[17] ^= 1;
    CHECK(!BP_AosReceive(a,frames+16,16,out,12));
    frames[17] ^= 1;
    CHECK(BP_AosReceive(a,frames+16,16,out,12)==12);
    CHECK(!memcmp(out,packet,12));
    CHECK(BP_AosEncode(a,packet,12,frames,32)==32);
    CHECK(!BP_AosReceive(a,frames,16,out,12));
    frames[20]++;
    CHECK(BP_AosReceive(a,frames+16,16,out,12)<0);
    CHECK(BP_AosEncode(a,NULL,0,frames,32)==16);
    CHECK(frames[6]==7 && frames[7]==254);
    CHECK(BP_AosEncode(a,packet,12,frames,32)==32);
    CHECK(!BP_AosReceive(a,frames,16,out,12));
    CHECK(BP_AosReceive(a,frames+16,16,out,11)<0);
    BP_AosClose(a);
    return 0;
}
