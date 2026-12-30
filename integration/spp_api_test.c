/* SPDX-License-Identifier: Apache-2.0 */
#include "bplib_spp_cla.h"
#include <stdint.h>
#ifdef BPNODE_ENABLE_SPP
#include "bplib_epp_cla.h"
#include <arpa/inet.h>
#include <unistd.h>
#endif
#include <string.h>

#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

#ifdef BPNODE_ENABLE_SPP
/* Construct a managed channel fixture for the SPP tests. */
static int managed_link(void)
{
    int peer = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(addr);
    CHECK(peer >= 0 && !bind(peer, (struct sockaddr *)&addr, len));
    CHECK(!getsockname(peer, (struct sockaddr *)&addr, &len));
    BP_EppLink *link = BP_EppOpen("127.0.0.1", 0, "127.0.0.1", ntohs(addr.sin_port));
    CHECK(link && BP_SppConfigure(link, 2047, 0) && BP_SppConfigure(link, 123, 2));
    CHECK(!BP_SppConfigure(link, 123, 0) && BP_SppConfigure(link, 124, 0));
    addr.sin_port = htons(BP_EppPort(link));
    CHECK(!connect(peer, (struct sockaddr *)&addr, len));
    uint8_t packet[9], output[3] = {0};
    for (unsigned seq = 0; seq < 2; ++seq)
    {
        CHECK(!BP_EppSend(link, "adu", 3));
        CHECK(recv(peer, packet, sizeof(packet), 0) == 9 && packet[3] == seq);
        packet[1] = 124;
        CHECK(send(peer, packet, 9, 0) == 9 && BP_EppPoll(link, output, 3) == -1);
        packet[1] = 123;
        CHECK(send(peer, packet, 9, 0) == 9 && BP_EppPoll(link, output, 3) == 3);
        CHECK(!memcmp(output, "adu", 3));
    }
    /* Exercise direct mode, bounded configuration and one-time allocation. */
    CHECK(BP_SppBuffer(NULL, 1, 0) < 0);
    CHECK(BP_SppBuffer(link, BP_SPP_RX_MAX_SLOTS + 1, 0) < 0);
    CHECK(BP_SppBuffer(link, 1, BP_SPP_RX_MAX_BYTES + 1) < 0);
    CHECK(BP_SppBuffer(link, 0, 0) > 0);
    CHECK(BP_SppPrefetch(link) == 0 && !BP_SppQueued(link));
    CHECK(BP_SppBuffer(link, 2, 65536) > 0 && BP_SppBuffer(link, 2, 0) < 0);
    /* Leave the third record in the socket until an older slot is free. */
    for (unsigned i = 0; i < 3; ++i)
    {
        uint8_t body[] = {(uint8_t)i};
        CHECK(BP_SppEncode(packet, sizeof(packet), 123, 0, i, body, 1) == 7);
        CHECK(send(peer, packet, 7, 0) == 7);
    }
    CHECK(BP_SppPrefetch(link) == 2 && BP_SppPrefetch(link) == 2);
    CHECK(BP_EppPoll(link, output, 3) == 1 && output[0] == 0);
    CHECK(BP_SppPrefetch(link) == 2);
    CHECK(BP_EppWait(link, 0) == 1);
    CHECK(BP_EppPoll(link, output, 3) == 1 && output[0] == 1);
    CHECK(BP_EppPoll(link, output, 3) == 1 && output[0] == 2);
    CHECK(!BP_SppQueued(link) && BP_EppWait(link, 0) == 0);
    /* Bad APID cannot leak stale ring contents or consume the next packet. */
    packet[1] = 124;
    CHECK(send(peer, packet, 7, 0) == 7);
    packet[1] = 123;
    CHECK(send(peer, packet, 7, 0) == 7);
    CHECK(BP_SppPrefetch(link) == 1);
    output[0] = 42;
    CHECK(BP_EppPoll(link, output, 3) < 0 && output[0] == 42);
    CHECK(BP_SppPrefetch(link) == 1);
    CHECK(BP_EppPoll(link, output, 3) == 1 && output[0] == 2);
    CHECK(send(peer, packet, 7, 0) == 7 && BP_SppPrefetch(link) == 1);
    uint16_t local = BP_EppPort(link);
    BP_EppClose(link);
    /* The same application reopens its channel. A failed handoff and a
     * packet from a different APID must not advance counter 123. */
    CHECK(!getsockname(peer, (struct sockaddr *)&addr, &len));
    for (unsigned i = 0; i < 2; ++i) {
        link = BP_EppOpen("127.0.0.1", local, "127.0.0.1", ntohs(addr.sin_port));
        CHECK(link && !BP_SppConfigure(link, i ? 123 : 124, 0));
        CHECK(BP_EppSend(link, "adu", 0) < 0);
        CHECK(!BP_EppSend(link, "adu", 3));
        CHECK(recv(peer, packet, sizeof(packet), 0) == 9);
        CHECK(packet[3] == (i ? 2 : 0));
        BP_EppClose(link);
    }
    close(peer);
    return 0;
}
#endif

/* Run the managed SPP API checks and report failure to the caller. */
int main(void)
{
#ifdef BPNODE_ENABLE_SPP
    CHECK(!managed_link());
#endif
    uint8_t data[9] = {1, 2, 3};
    const uint8_t ref[9] = {1, 2, 3};
    const uint8_t *payload = NULL;
    unsigned sequence = 65535;
    CHECK(!BP_SppEncode(data, 8, 123, 0, 0, data, 3));
    CHECK(!BP_SppEncode(data, sizeof(data), 123, 0, 0, data, SIZE_MAX));
    CHECK(!BP_SppEncode(data, sizeof(data), 2047, 0, 0, data, 3));
    CHECK(!BP_SppEncode(data, sizeof(data), 123, 0, 16384, data, 3));
    CHECK(!BP_SppEncode(data, sizeof(data), 123, 0, 1, NULL, 3));
    CHECK(!memcmp(data, ref, sizeof(data)));
    CHECK(BP_SppEncode(data, sizeof(data), 123, 0, 16383, data, 3) == 9);
    CHECK(!BP_SppDecode(data, sizeof(data), 123, 1, &sequence, &payload));
    CHECK(!BP_SppDecode(data, sizeof(data), 123, 0, NULL, &payload));
    CHECK(!BP_SppDecode(data, SIZE_MAX, 123, 0, &sequence, &payload));
    CHECK(!payload && sequence == 65535);
    CHECK(BP_SppDecode(data, sizeof(data), 123, 0, &sequence, &payload) == 3);
    CHECK(sequence == 16383 && payload == data + 6 && !memcmp(payload, ref, 3));
    return 0;
}
