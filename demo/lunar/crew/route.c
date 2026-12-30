// SPDX-License-Identifier: Apache-2.0
// Moonbase policy ABI: already visible next hops in mission order, then Earth.
// Return an index, never an arbitrary contact or the identity of a different peer.
#include <stdint.h>

/* Choose the next hop for the scenario destination. */
uint32_t lunar_route(const uint64_t *wait_us, uint32_t count, uint32_t stream,
                     uint64_t tolerance_us)
{
    if (!wait_us || !count || count > 7) return UINT32_MAX;
    uint32_t best = 0, preferred = stream % count;
    for (uint32_t i = 1; i < count; ++i)
        if (wait_us[i] < wait_us[best]) best = i;
    return wait_us[preferred] - wait_us[best] <= tolerance_us ? preferred : best;
}
