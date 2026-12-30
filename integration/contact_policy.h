/* SPDX-License-Identifier: Apache-2.0 */
#ifndef CONTACT_POLICY_H
#define CONTACT_POLICY_H
#include <stdint.h>

/* Use three traffic classes with the reserve assigned to index 2. Charge replies
 * to the same class. Exactly one scheduler owns a contact's state. */
typedef struct { uint64_t debt[3]; } Service;
/* Pass zero bytes for an empty queue, otherwise its next packet size. */
typedef struct { uint32_t bytes[3]; } Heads;
/* Choose weights in 1..100 and a reserved share in 0..95 percent. */
typedef struct { uint32_t weights[3], reserve; } Policy;
/* Retain state after each choice. Negative indices denote idle (-1) or invalid input (-2). */
typedef struct { Service state; int32_t selected; } Decision;
/* Select one head for dispatch using the current byte debts. */
Decision contact_select(Service state, Heads heads, Policy policy);
#endif
