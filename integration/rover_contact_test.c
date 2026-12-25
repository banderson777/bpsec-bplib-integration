/* SPDX-License-Identifier: Apache-2.0 */
#include "rover_contact.h"
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

/* Run identically against both implementations. Exercise a permanently
 * backlogged command queue with much smaller packets than the data streams. */
int main(void)
{
    Service state = {{0}};
    Policy p = {{1,2,1},20};
    Heads heads = {{1052,532,96}};
    int64_t bytes[3] = {0};
    assert(rover_select(state,(Heads){{0}},p).selected == -1);
    for (int turn=0; turn<50000; turn++)
    {
        Decision d = rover_select(state,heads,p);
        assert(d.selected >= 0 && d.selected < 3);
        state = d.state;
        bytes[d.selected] += heads.bytes[d.selected];
    }
    assert(llabs(bytes[1]-2*bytes[0]) < 4096 && llabs(bytes[2]-bytes[1]) < 4096);
    printf("bytes %" PRId64 " %" PRId64 " %" PRId64 "\n",bytes[0],bytes[1],bytes[2]);
    for (int n=0; n<128; ++n)
    {
        Decision d = rover_select(state,(Heads){{0,512,0}},p);
        assert(d.selected == 1);
        state = d.state;
    }
    assert(rover_select(state,(Heads){{1024,0,128}},p).selected == 2);
    assert(rover_select(state,heads,(Policy){{1,1,0},1}).selected == -2);
    assert(rover_select(state,heads,(Policy){{1,1,1},96}).selected == -2);
    assert(rover_select(state,(Heads){{65536,0,0}},p).selected == -2);

    /* Compare a deterministic byte-for-byte decision transcript including
     * idle periods, changing priorities and class arrivals. */
    uint32_t r=17;
    for (int n=0; n<4096; ++n)
    {
        for (unsigned i=0; i<3; ++i)
        {
            r = r*1664525u + 1013904223u;
            heads.bytes[i] = r & 4 ? 0 : r%1440+32;
            p.weights[i] = r%100+1;
        }
        p.reserve = r%96;
        Decision d = rover_select(state,heads,p);
        state = d.state;
        assert(d.selected == -1 ? !heads.bytes[0] && !heads.bytes[1] && !heads.bytes[2] :
               d.selected >= 0 && d.selected <= 2 && heads.bytes[d.selected]);
        printf("%d %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",d.selected,
               state.debt[0],state.debt[1],state.debt[2]);
    }
    return 0;
}
