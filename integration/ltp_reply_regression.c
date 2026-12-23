/* Exercise the real LTP contact lifecycle with an isolated transport and clock. */
#include "../bpnode/fsw/src/bpnode_ltp.c"
#undef NDEBUG
#include <assert.h>

BPNode_AppData_t BPNode_AppData;
static BPLib_CLA_ContactsTable_t table;
static int64_t now_ms;
static bool fail_send, restart;
struct BP_LtpRx { int token; };
static BP_LtpRx fixture;
static BP_LtpRx *const receiver = &fixture;

/** Provide timestamps independent of scheduler resolution. */
int64_t BPLib_TIME_GetMonotonicTime(void) { return now_ms; }

/** No socket is needed to test send completion, pause and generation invalidation. */
void BP_LtpClose(BP_LtpRx *rx) { assert(rx == receiver); }
void BP_LtpAvailable(BP_LtpRx *rx, int available) { assert(rx == receiver); (void)available; }

/** Simulate a successful report racing teardown or a failed transfer. */
int BP_LtpTransfer(int epp, const char *ip, uint16_t port, uint64_t engine,
                   const void *wire, size_t size, const BP_LtpOptions *policy,
                   BP_LtpGate check, void *context)
{
    (void)epp; (void)ip; (void)port; (void)engine; (void)policy;
    assert(wire && size && check(context) == 1);
    if (restart)
    {
        BPNode_LtpStop(0);
        contacts[0].rx = receiver;
        contacts[0].last_send_ms = -1;
        assert(check(context) == -1);
    }
    return fail_send ? -1 : 0;
}

/** Check timing, retry policy, contact isolation and late completions. */
int main(void)
{
    BPNode_AppData.ConfigPtrs.ContactsConfigPtr = &table;
    contacts[0].rx = receiver;
    contacts[0].last_send_ms = -1;
    now_ms = 100;
    assert(!BPNode_LtpExpectReply(0) && !BPNode_LtpExpectReply(BPLIB_MAX_NUM_CONTACTS));
    assert(BPNode_LtpSend(0, "x", 1) == BPLIB_SUCCESS && !BPNode_LtpExpectReply(0));
    table.ContactSet[0].RetransmitTimeout = 1001;
    assert(BPNode_LtpSend(0, "x", 1) == BPLIB_SUCCESS && !BPNode_LtpExpectReply(0));
    table.ContactSet[0].RetransmitTimeout = 1000;
    fail_send = true;
    assert(BPNode_LtpSend(0, "x", 1) != BPLIB_SUCCESS && !BPNode_LtpExpectReply(0));
    fail_send = false;
    restart = true;
    assert(BPNode_LtpSend(0, "x", 1) == BPLIB_SUCCESS && !BPNode_LtpExpectReply(0));
    restart = false;
    assert(BPNode_LtpSend(0, "x", 1) == BPLIB_SUCCESS && !BPNode_LtpExpectReply(1));
    now_ms = 99;
    assert(!BPNode_LtpExpectReply(0));
    now_ms = 100 + BPNODE_LTP_REPLY_RECHECKS - 1;
    assert(BPNode_LtpExpectReply(0) == (BPNODE_LTP_REPLY_RECHECKS > 0));
    now_ms++;
    assert(!BPNode_LtpExpectReply(0));
    assert(BPNode_LtpSend(0, "x", 1) == BPLIB_SUCCESS);
    BPNode_LtpSetAvailable(0, false);
    assert(!BPNode_LtpExpectReply(0));
    BPNode_LtpSetAvailable(0, true);
    assert(!BPNode_LtpExpectReply(0));
    BPNode_LtpStop(0);
    assert(!BPNode_LtpExpectReply(0));
    return 0;
}
