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
    BP_EppClose(link);
    close(peer);
    return 0;
}
#endif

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
