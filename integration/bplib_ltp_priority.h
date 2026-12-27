/* SPDX-License-Identifier: Apache-2.0 */
#ifndef BPLIB_LTP_PRIORITY_H
#define BPLIB_LTP_PRIORITY_H

/* Local IPv4 DSCP policy. Traffic class does not imply authorization. */
enum { BP_LTP_BULK = 0, BP_LTP_CUSTODY = 1, BP_LTP_CONTROL = 2, BP_LTP_IDLE = 3 };
enum { BP_LTP_CS4 = 32, BP_LTP_CS5 = 40 };

/* Select the next FIFO at a packet boundary. Bit n means class n has work.
 * Count consecutive priority and control dispatches on this physical lane.
 * Waiting data gets service after eight priority packets. A waiting custody
 * signal precedes the fifth consecutive control, except at the data bound. */
static inline unsigned BP_LtpSelect(unsigned ready, unsigned urgent, unsigned controls)
{
    if ((ready & 1u) && urgent >= 8) return BP_LTP_BULK;
    if ((ready & 2u) && controls >= 4) return BP_LTP_CUSTODY;
    if (ready & 4u) return BP_LTP_CONTROL;
    if (ready & 2u) return BP_LTP_CUSTODY;
    return (ready & 1u) ? BP_LTP_BULK : BP_LTP_IDLE;
}
#endif
