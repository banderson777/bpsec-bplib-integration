/** Exercise the same parser and per-tick quota used by BPNode_DemoTick. */
#include "bpnode_demo_window.h"
#include <stdio.h>
#include <stdint.h>
#undef NDEBUG
#include <assert.h>

/** Verify role defaults, strict parsing and arithmetic at native type boundaries. */
int main(void)
{
    unsigned long w;
    assert(BPNode_DemoParseWindow(NULL, false, &w) && w == 1024UL);
    assert(BPNode_DemoParseWindow(NULL, true, &w) && w == ULONG_MAX);
    assert(BPNode_DemoParseWindow("0", true, &w) && w == 0);
    assert(BPNode_DemoParseWindow("64", false, &w) && w == 64);
    assert(BPNode_DemoParseWindow("max", false, &w) && w == ULONG_MAX);
    char text[sizeof(unsigned long) * CHAR_BIT + 2];
    snprintf(text, sizeof(text), "%lu", ULONG_MAX);
    assert(BPNode_DemoParseWindow(text, false, &w) && w == ULONG_MAX);
    strcat(text, "0");
    const char *bad[] = {text, "", "-1", "+1", " 32", "32 ", "1.2", "1x"};
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); ++i)
        assert(!BPNode_DemoParseWindow(bad[i], true, &w) && w == ULONG_MAX);
    assert(BPNode_DemoFeedAllowance(8, 0, 0) == 0);
    assert(BPNode_DemoFeedAllowance(8, 33, 32) == 0);
    assert(BPNode_DemoFeedAllowance(8, 32, 32) == 0);
    assert(BPNode_DemoFeedAllowance(8, 31, 32) == 1);
    assert(BPNode_DemoFeedAllowance(8, 0, ULONG_MAX) == 8);
#if SIZE_MAX >= ULONG_MAX
    assert(BPNode_DemoFeedAllowance(8, ULONG_MAX - 1, ULONG_MAX) == 1);
    assert(BPNode_DemoFeedAllowance(8, ULONG_MAX, ULONG_MAX) == 0);
#endif
    unsigned batch;
    assert(BPNode_DemoParseBatch(NULL, &batch) && batch == 8);
    assert(BPNode_DemoParseBatch("  +8", &batch) && batch == 8);
    assert(BPNode_DemoParseBatch("1", &batch) && batch == 1);
    assert(BPNode_DemoParseBatch("64", &batch) && batch == 64);
    assert(BPNode_DemoFeedAllowance(batch, 2, 32) == 30);
    snprintf(text, sizeof(text), "%u", UINT_MAX);
    assert(BPNode_DemoParseBatch(text, &batch) && batch == UINT_MAX);
    strcat(text, "0");
    const char *bad_batch[] = {text, "", "0", "-1", "++8", "max", "8 ", "8.5"};
    for (size_t i = 0; i < sizeof(bad_batch) / sizeof(bad_batch[0]); ++i)
        assert(!BPNode_DemoParseBatch(bad_batch[i], &batch) && batch == UINT_MAX);
    return 0;
}
