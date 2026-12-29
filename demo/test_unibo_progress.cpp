// SPDX-License-Identifier: Apache-2.0
// Compile with -I pointing at the patched Unibo-BP TCPCLA source directory.
#include "tcpclav3_ack.h"
#include <cassert>

using unibo::cla::tcpclav3_ack;

static tcpclav3_ack first_segment()
{
    tcpclav3_ack a{};
    a.length = 4156;
    assert(a.begin(4096));
    assert(a.commit(4096));
    assert(a.observe(4096));
    assert(!a.complete());
    return a;
}

int main()
{
    for (bool early : {false, true}) {
        auto a = first_segment();
        assert(a.begin(60));
        if (early) {
            assert(a.observe(4156));
            assert(!a.complete());
            assert(a.acked == 4096);
        }
        assert(a.commit(4156));
        if (!early) assert(a.observe(4156));
        assert(a.complete());
    }

    auto both = tcpclav3_ack{};
    both.length = 4156;
    assert(both.begin(4096) && both.observe(4096) && both.commit(4096));
    assert(both.begin(60) && both.observe(4156) && both.commit(4156));
    assert(both.complete());

    auto unstarted = first_segment();
    assert(!unstarted.observe(4156));
    assert(!unstarted.complete());
    for (auto bad : {0, 4095, 4096, 4157}) {
        auto a = first_segment();
        assert(a.begin(60));
        assert(!a.observe(bad));
        assert(!a.commit(4156) && !a.complete());
    }
    auto repeated = first_segment();
    assert(repeated.begin(60) && repeated.observe(4156));
    assert(!repeated.observe(4156) && !repeated.commit(4156) && !repeated.complete());
    auto short_write = first_segment();
    assert(short_write.begin(60) && short_write.observe(4156));
    assert(!short_write.commit(4155) && !short_write.complete());
    auto overrun = first_segment();
    assert(!overrun.begin(61) && !overrun.complete());
}
