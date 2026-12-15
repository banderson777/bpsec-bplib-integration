/* SPDX-License-Identifier: Apache-2.0
 * Optional independent cross-check. See docs/epp.md for prerequisites.
 * Only the comparison executable needs HDTN headers.
 */
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>
#include "CcsdsEncapEncode.h"
extern "C" {
#include "bplib_epp_cla.h"
}

/* Exercise both sides of both header-width changes for every supported
 * protocol. Fail on the first byte or length disagreement. No payload
 * allocation is needed because neither encoder reads the payload. */
int main()
{
    unsigned matches = 0;
    for (unsigned id : {1u, 4u})
    {
        auto protocol = id == 4 ? ENCAP_PACKET_TYPE::BP : ENCAP_PACKET_TYPE::LTP;
        for (uint32_t size = 1; size <= 65540; ++size)
        {
            uint8_t ours[8] = {}, theirs[8] = {}, length = 0;
            size_t header = BP_EppHeader(ours, id, size);
            if (!GetCcsdsEncapHeader(protocol, theirs, size, length) ||
                !header || header != length || std::memcmp(ours, theirs, header))
            {
                std::fprintf(stderr, "Header mismatch at EPI %u, size %u\n", id, unsigned(size));
                return 1;
            }
            ++matches;
        }
    }
    std::printf("%u matching EPP headers\n", matches);
    return 0;
}
