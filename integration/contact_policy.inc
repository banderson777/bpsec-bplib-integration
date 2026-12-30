/* SPDX-License-Identifier: Apache-2.0 */
#include "contact_policy.h"

/* Weighted stride scheduling in bytes. Reserve the requested percentage for
 * class 2 and share the rest by weight. Debit the full packet on dispatch.
 * Inactive classes retain unpaid debt, but cannot accumulate idle credit. */
Decision contact_select(Service state, Heads heads, Policy policy)
{
    Decision result = {state, -2};
    if (policy.reserve > 95) return result;
    uint32_t weight[3], sum = 0;
    for (unsigned i = 0; i < 3; ++i)
    {
        if (!policy.weights[i] || policy.weights[i] > 100 || heads.bytes[i] > 65535) return result;
        sum += policy.weights[i];
        weight[i] = policy.weights[i] * (100 - policy.reserve);
    }
    weight[2] += sum * policy.reserve;
    int pick = -1;
    for (int i = 0; i < 3; ++i)
    {
        if (heads.bytes[i] && (pick < 0 || state.debt[i] < state.debt[pick] ||
            (state.debt[i] == state.debt[pick] && weight[i] > weight[pick]))) pick = i;
    }
    result.selected = pick;
    if (pick < 0) return result;
    uint64_t floor = state.debt[pick];
    for (unsigned i = 0; i < 3; ++i)
        result.state.debt[i] = state.debt[i] > floor ? state.debt[i] - floor : 0;
    result.state.debt[pick] = ((uint64_t)heads.bytes[pick] << 32) / weight[pick];
    return result;
}
