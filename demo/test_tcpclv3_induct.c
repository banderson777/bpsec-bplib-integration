/* SPDX-License-Identifier: Apache-2.0
 * Exercise the optional passive TCPCLv3 reader without running a BPA.
 */
#include "../integration/tcpclv3_induct.h"
#include <assert.h>
#include <unistd.h>

/* Check the observed protocol state against the expected result. */
static void check(const uint8_t *data, size_t size, bool ack,
                  const uint8_t *reply, size_t n, size_t payload)
{
    struct bplab_v3_rx rx = {.ack = ack};
    int pair[2];
    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
    assert(bplab_v3_exact(pair[0], (uint8_t *)data, size, true));
    assert(shutdown(pair[0], SHUT_WR) == 0);
    assert(bplab_v3_record(&rx, pair[1]) == (payload != 0));
    assert(shutdown(pair[1], SHUT_WR) == 0);
    uint8_t actual[8];
    assert(n <= sizeof(actual));
    assert(bplab_v3_exact(pair[0], actual, n, false));
    if (n) assert(!memcmp(actual, reply, n));
    assert(recv(pair[0], actual, 1, 0) == 0);
    if (payload) {
        assert(rx.frame[rx.offset] == 0x13);
        assert(rx.end == payload + BPLAB_V3_HEADER);
        if (payload == 3) {
            assert(rx.end - rx.offset == 5);
            assert(!memcmp(rx.frame + rx.offset, "\x13\x03" "abc", 5));
        } else {
            assert(rx.end - rx.offset == 131);
            assert(!memcmp(rx.frame + rx.offset, data, size));
        }
    }
    close(pair[0]);
    close(pair[1]);
}

#define REJECT(...) do { const uint8_t bad[] = {__VA_ARGS__}; \
    check(bad, sizeof(bad), true, NULL, 0, 0); } while (0)

/* Run the TCPCLv3 receiver regression and report failure to the caller. */
int main(void)
{
    const uint8_t split[] = {0x12, 2, 'a', 'b', 0x40, 0x11, 1, 'c'};
    const uint8_t acks[] = {0x20, 2, 0x20, 3};
    check(split, sizeof(split), true, acks, sizeof(acks), 3);
    check(split, sizeof(split), false, NULL, 0, 3);
    const uint8_t wide[131] = {0x13, 0x81, 0};
    const uint8_t wide_ack[] = {0x20, 0x81, 0};
    check(wide, sizeof(wide), true, wide_ack, sizeof(wide_ack), 128);
    REJECT(0x11, 1, 'x');
    REJECT(0x17, 1, 'x');
    REJECT(0x13, 0);
    REJECT(0x13, 0x80, 1, 'x');
    REJECT(0x13, 0x84, 0x80, 1);
    REJECT(0x13, 0x81, 0x80, 0x80, 0);
    REJECT(0x13, 2, 'a');
    const uint8_t restart[] = {0x12, 2, 'a', 'b', 0x13, 1, 'c'};
    check(restart, sizeof(restart), true, acks, 2, 0);
    const uint8_t over[] = {0x12, 2, 'a', 'b', 0x11, 0x83, 0xff, 0x7f};
    check(over, sizeof(over), true, acks, 2, 0);
    return 0;
}
