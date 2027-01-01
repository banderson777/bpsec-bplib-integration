/* SPDX-License-Identifier: Apache-2.0 */
/* Test-only cFE bus producer. No direct BPNode symbol calls or replacement bindings. */
#include "cfe.h"
#include "bpnode_app.h"
#include "bpnode_msgids.h"
#include "bpnode_msg.h"
#include "bpnode_fcncodes.h"
#include <stdio.h>
#include <string.h>

/* Build a command using the real mission headers and send it on the software bus. */
static bool emit(uint32 mid, uint8 code, size_t length)
{
    CFE_SB_Buffer_t buf;
    memset(&buf, 0, sizeof(buf));
    return length <= sizeof(buf) &&
        CFE_MSG_Init(&buf.Msg, CFE_SB_ValueToMsgId(mid), length) == CFE_SUCCESS &&
        CFE_MSG_SetFcnCode(&buf.Msg, code) == CFE_SUCCESS &&
        CFE_SB_TransmitMsg(&buf.Msg, true) == CFE_SUCCESS;
}

/* Exercise both length outcomes on housekeeping requests and local counters. */
void Probe_Main(void)
{
    static const struct { uint8 code; size_t length; } requests[] = {
        {BPNODE_NOOP_CC, sizeof(BPNode_NoopCmd_t)},
        {BPNODE_RESET_ALL_COUNTERS_CC, sizeof(BPNode_ResetAllCountersCmd_t)},
        {BPNODE_RESET_BUNDLE_COUNTERS_CC, sizeof(BPNode_ResetBundleCountersCmd_t)},
        {BPNODE_SEND_NODE_MIB_CONFIG_HK_CC, sizeof(BPNode_SendNodeMibConfigHkCmd_t)},
        {BPNODE_SEND_SOURCE_MIB_CONFIG_HK_CC, sizeof(BPNode_SendSourceMibConfigHkCmd_t)},
        {BPNODE_SEND_NODE_MIB_COUNTERS_HK_CC, sizeof(BPNode_SendNodeMibCountersHkCmd_t)},
        {BPNODE_SEND_SOURCE_MIB_COUNTERS_HK_CC, sizeof(BPNode_SendSourceMibCountersHkCmd_t)},
        {BPNODE_SEND_STORAGE_HK_CC, sizeof(BPNode_SendStorageHkCmd_t)},
        {BPNODE_SEND_CHANNEL_CONTACT_STAT_HK_CC, sizeof(BPNode_SendChannelContactStatHkCmd_t)},
        {BPNODE_SEND_NODE_MIB_REPORTS_HK_CC, sizeof(BPNode_SendNodeMibReportsHkCmd_t)}
    };
    uint32 status = CFE_ES_RunStatus_APP_RUN;
    CFE_ES_WaitForStartupSync(5000);
    for (size_t i = 0; i < sizeof(requests)/sizeof(requests[0]); ++i)
    {
        for (size_t offset = 0; offset <= 1; ++offset)
        {
            if (!emit(BPNODE_CMD_MID, requests[i].code, requests[i].length + offset) ||
                !emit(BPNODE_WAKEUP_MID, 0, sizeof(CFE_MSG_CommandHeader_t)))
            {
                printf("PROBE bus failure\n");
                CFE_ES_ExitApp(CFE_ES_RunStatus_APP_ERROR);
                return;
            }
            OS_TaskDelay(55);
        }
    }
    if (emit(BPNODE_CMD_MID, 127, sizeof(BPNode_NoopCmd_t)) &&
        emit(BPNODE_WAKEUP_MID, 0, sizeof(CFE_MSG_CommandHeader_t)))
    {
        printf("PROBE sent 21 commands\n");
    }
    while (CFE_ES_RunLoop(&status))
    {
        OS_TaskDelay(100);
    }
    CFE_ES_ExitApp(status);
}
