/* SPDX-License-Identifier: Apache-2.0
 * Test-only ION EPP provider. One IP loopback datagram represents one
 * CCSDS packet indication. Use ION's provider entry points and EPI 4. */
#include "bplib_epp_cla.h"
#include <stdlib.h>
#include <unistd.h>

static BP_EppLink *link_handle;

static void open_channel(int receiver)
{
    const char *value = getenv("PAIR_EPP_PORT");
    char *end;
    long port = value ? strtol(value, &end, 10) : 0;
    if (port < 1025 || port > 65535 || *end) return;
    link_handle = BP_EppOpen("127.0.0.1", port - !receiver, "127.0.0.1", port - receiver);
}

void init_epp_sender(void) { open_channel(0); }
void epp_provider_init(void) { open_channel(1); }
void finalize_epp_sender(void) { BP_EppClose(link_handle); link_handle = NULL; }
void epp_provider_cleanup(void) { finalize_epp_sender(); }

int encapsulation_request(unsigned char *data, size_t size, int channel, int epi)
{
    if (channel != 1 || epi != BP_EPP_BUNDLE || BP_EppSend(link_handle, data, size)) return -1;
    return (int)size;
}

size_t encapsulation_indication(char *buffer, int *channel, int *epi)
{
    /* ION's EPPCLA_BUFSZ is 1 MiB. Only admit the smaller lab limit. */
    int n = BP_EppPoll(link_handle, buffer, BP_EPP_LINK_MAX);
    if (n == 0) usleep(1000);
    *channel = 1;
    *epi = BP_EPP_BUNDLE;
    return (size_t)n;
}
