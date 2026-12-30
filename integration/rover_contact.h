/* SPDX-License-Identifier: Apache-2.0 */
#ifndef ROVER_CONTACT_H
#define ROVER_CONTACT_H
#include "contact_policy.h"
/* Original ABI with source, transit and command traffic at indices 0, 1 and 2. */
Decision rover_select(Service state, Heads heads, Policy policy);
#endif
