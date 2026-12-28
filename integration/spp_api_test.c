/* SPDX-License-Identifier: Apache-2.0 */
#include "bplib_spp_cla.h"
#include <stdint.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

int main(void)
{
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
