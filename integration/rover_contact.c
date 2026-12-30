/* SPDX-License-Identifier: Apache-2.0 */
#include "rover_contact.h"
/* Keep single-file builds of the historical driver working. */
#include "contact_policy.inc"

/* Delegate to the same scheduler used by role-neutral deployments. */
Decision rover_select(Service state, Heads heads, Policy policy)
{
    return contact_select(state, heads, policy);
}
