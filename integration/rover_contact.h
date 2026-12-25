/* SPDX-License-Identifier: Apache-2.0 */
#ifndef ROVER_CONTACT_H
#define ROVER_CONTACT_H
#include <stdint.h>

/* In order: science, suit transit, command, with return traffic charged
 * to the same class. Exactly one scheduler owns a contact's state. */
typedef struct { uint64_t debt[3]; } Service;
typedef struct { uint32_t bytes[3]; } Heads;
typedef struct { uint32_t weights[3], reserve; } Policy;
typedef struct { Service state; int32_t selected; } Decision;
Decision rover_select(Service state, Heads heads, Policy policy);
#endif
