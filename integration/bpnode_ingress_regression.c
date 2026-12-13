#include "bpnode_app.h"
#include "bpnode_cla_in.h"
#undef NDEBUG
#include <assert.h>
#include <stdio.h>

BPNode_AppData_t BPNode_AppData;
static unsigned calls;
static const BPLib_Status_t *responses;
static unsigned response_count;
static unsigned delays;
static int32 delay_status;

/** Verify that burst follow-ups yield one millisecond per recheck outside transport code. */
int32 OS_TaskDelay(uint32 milliseconds)
{
    assert(milliseconds == 1);
    ++delays;
    return delay_status;
}
/** Report a started contact so the ingress task reaches the receive path. */
BPLib_Status_t BPLib_CLA_GetContactRunState(uint32_t id, BPLib_CLA_ContactRunState_t *state)
{ (void)id; *state = BPLIB_CLA_STARTED; return BPLIB_SUCCESS; }
/** Check the TCP-specific receive timeout and return the fixture transport result. */
BPLib_Status_t BPLib_TCPCLA_TryReceive(BPLib_TCPCLA_t *cla, void *buf, size_t capacity, size_t *size, uint32_t timeout)
{
    (void)cla; (void)buf; (void)capacity;
    assert(timeout == BPNODE_TCPCLA_IO_TIMEOUT_MSEC);
    /* Bound the old infinite loop so the regression fails immediately. */
    assert(calls < response_count);
    BPLib_Status_t status = responses[calls++];
    *size = status == BPLIB_SUCCESS ? 1 : 0;
    return status;
}
/** Stub bundle enqueueing; the failure cases exercise the transport before queue insertion. */
BPLib_Status_t BPLib_CLA_Ingress(BPLib_Instance_t *inst, uint32_t id, const void *buf, size_t len, uint32_t timeout)
{ (void)inst; (void)id; (void)buf; (void)len; (void)timeout; return BPLIB_SUCCESS; }
/** Accept the ingress performance entry without cFS instrumentation. */
BPLib_Status_t BPLib_PL_PerfLogEntry(uint32_t id) { (void)id; return BPLIB_SUCCESS; }
/** Accept the matching performance exit without cFS instrumentation. */
BPLib_Status_t BPLib_PL_PerfLogExit(uint32_t id) { (void)id; return BPLIB_SUCCESS; }
/** Accept test events without starting flight telemetry services. */
BPLib_Status_t BPLib_EM_SendEvent(uint16_t id, BPLib_EM_EventType_t type, const char *format, ...)
{ (void)id; (void)type; (void)format; return BPLIB_SUCCESS; }
/** Return a software-bus timeout with no received message. */
CFE_Status_t CFE_SB_ReceiveBuffer(CFE_SB_Buffer_t **buf, CFE_SB_PipeId_t id, int32 timeout)
{ (void)id; (void)timeout; *buf = NULL; return CFE_SB_TIME_OUT; }
/** Report a zero-length fixture message without decoding a cFS header. */
CFE_Status_t CFE_MSG_GetSize(const CFE_MSG_Message_t *msg, CFE_MSG_Size_t *size)
{ (void)msg; *size = 0; return CFE_SUCCESS; }
/** Treat the fixture message itself as its user data. */
void *CFE_SB_GetUserData(CFE_MSG_Message_t *msg) { return msg; }
#ifdef DEFAULT_UDP_CLA
/** Return a synthetic timeout when the UDP driver path is compiled in. */
int32 CFE_PSP_IODriver_Command(const CFE_PSP_IODriver_Location_t *location, uint32 cmd, CFE_PSP_IODriver_Arg_t arg)
{ (void)location; (void)cmd; (void)arg; return CFE_PSP_ERROR_TIMEOUT; }
#endif
static unsigned unsubscribe_calls;
static CFE_Status_t unsubscribe_result;

/** Count operational unsubscribe requests and simulate a Software Bus failure on demand. */
CFE_Status_t CFE_SB_Unsubscribe(CFE_SB_MsgId_t msg, CFE_SB_PipeId_t pipe)
{
    (void)msg;
    (void)pipe;
    ++unsubscribe_calls;
    return unsubscribe_result;
}

/** The SB contact stop cases must never tear down TCP or the video sink. */
void BPLib_TCPCLA_Close(BPLib_TCPCLA_t *cla) { (void)cla; assert(0); }
/** Fail if stopping this Software Bus fixture attempts to close an unrelated video sink. */
void BPNode_VideoSink_Close(void) { assert(0); }

/** Verify normal stops report bus errors and only app deletion skips retired subscriptions. */
static void check_subscription_cleanup(void)
{
    BPNode_AppData.AduInData[0].NumRecvFromMsgIds = 1;
    BPNode_AppData.BplibInst.ContCtxt[0].Config.CLAType = BPLib_SB_CLA;
    unsubscribe_result = CFE_SUCCESS;
    assert(BPA_ADUP_StopApplication(0) == BPLIB_SUCCESS);
    assert(BPNode_ClaIn_Stop(0) == BPLIB_SUCCESS);
    assert(unsubscribe_calls == 2);

    unsubscribe_result = CFE_SB_BAD_ARGUMENT;
    assert(BPA_ADUP_StopApplication(0) == BPLIB_ERROR);
    assert(BPNode_ClaIn_Stop(0) == BPLIB_CLA_IO_ERROR);
    assert(unsubscribe_calls == 4);

    atomic_store(&BPNode_AppData.InDeleteHandler, true);
    assert(BPA_ADUP_StopApplication(0) == BPLIB_SUCCESS);
    assert(BPNode_ClaIn_Stop(0) == BPLIB_SUCCESS);
    assert(unsubscribe_calls == 4);
    atomic_store(&BPNode_AppData.InDeleteHandler, false);
}

/** Exercise one scheduler invocation and bound both receive calls and sleep time. */
static void check_polls(const BPLib_Status_t *script, unsigned length, unsigned expected_delays)
{
    responses = script;
    response_count = length;
    calls = 0;
    delays = 0;
    BPNode_AppData.ClaInData[0].BitsIngressed = 0;
    BPNode_ClaIn_TaskMain(0);
    assert(calls == length);
    assert(delays == expected_delays);
}

/** Run the actual ingress task against instrumented transport and framework boundaries. */
int main(void)
{
    check_subscription_cleanup();
    BPNode_AppData.BplibInst.ContCtxt[0].Config.CLAType = BPLib_TCP_CLA;
    BPNode_AppData.BplibInst.ContCtxt[0].Config.IngressBitsPerCycle = 100;
    BPNode_AppData.ClaInData[0].TcpCla.Protocol = BPLib_TCPCLA_TCPCLV4;
    delay_status = OS_SUCCESS;
    BPLib_Status_t cases[] = {BPLIB_CLA_TIMEOUT, BPLIB_OS_ERROR, BPLIB_APP_STATE_ERR, BPLIB_BUF_LEN_ERROR};
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i)
    {
        check_polls(&cases[i], 1, 0);
    }
    /* Accept the next transfer on the last permitted recheck, and verify
     * the budget resets exactly once for each nonempty admission. */
    BPLib_Status_t burst[2 * BPNODE_TCPCLA_BURST_RECHECKS + 3];
    const unsigned count = sizeof(burst) / sizeof(burst[0]);
    for (unsigned i = 0; i < count; ++i) burst[i] = BPLIB_CLA_TIMEOUT;
    burst[0] = BPLIB_SUCCESS;
    if (BPNODE_TCPCLA_BURST_RECHECKS) burst[BPNODE_TCPCLA_BURST_RECHECKS + 1] = BPLIB_SUCCESS;
    const BPLib_Status_t disconnect[] = {BPLIB_SUCCESS, BPLIB_OS_ERROR};
    check_polls(burst, BPNODE_TCPCLA_BURST_RECHECKS ? count : 2, 2 * BPNODE_TCPCLA_BURST_RECHECKS);
    check_polls(disconnect, 2, 0);
    delay_status = OS_ERROR;
    check_polls(burst, 2, BPNODE_TCPCLA_BURST_RECHECKS ? 1 : 0);
    delay_status = OS_SUCCESS;
    BPNode_AppData.BplibInst.ContCtxt[0].Config.IngressBitsPerCycle = 8;
    check_polls(burst, 1, 0);
    BPNode_AppData.BplibInst.ContCtxt[0].Config.IngressBitsPerCycle = 100;
    BPNode_AppData.ClaInData[0].TcpCla.Protocol = BPLib_TCPCLA_STCP;
    check_polls(burst, 2, 0);
    puts("PASS actual BPNode ingress task returns after timeout, disconnect, closed stream, and malformed frame");
    return 0;
}
