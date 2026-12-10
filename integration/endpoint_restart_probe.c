/** Test-only cFS app. Linking the bridge keeps its global state resident while BPNode reloads. */
#include "cfe.h"
#include "bplib_bsl_security.h"
#include <string.h>
#include <unistd.h>

/** Wait for the test driver to finish observing a BPNode startup, or exit on cFS shutdown. */
static bool wait_for_driver(const char *marker, uint32 *run_status)
{
    while (CFE_ES_RunLoop(run_status))
    {
        if (access(marker, F_OK) == 0) return true;
        OS_TaskDelay(100);
    }
    return false;
}

/** Protect a minimal BPv7 payload, restart BPNode through ES, and verify the new key took effect. */
void RestartCheck_Main(void)
{
    static const uint8_t bundle[] = {
        0x9f, 0x89, 7, 4, 2, 0x82, 2, 0x82, 0x18, 50, 1, 0x82, 2, 0x82, 10, 1,
        0x82, 2, 0x82, 10, 0, 0x82, 1, 1, 0x19, 0x10, 0x00, 0x44, 0xcd, 0xa1, 0xe2, 0xdd, 0x85, 1, 1, 0, 0, 0x41, 42, 0xff
    };
    uint8_t old_wire[512], new_wire[512], decoded[512];
    size_t old_size, new_size, size;
    CFE_ES_AppId_t id;
    uint32 run_status = CFE_ES_RunStatus_APP_RUN;
    CFE_ES_WaitForStartupSync(10000);
    if (wait_for_driver("restart.request", &run_status) &&
        !BPLib_BSL_SecurityTransform(true, bundle, sizeof(bundle), old_wire, sizeof(old_wire), &old_size) &&
        !BPLib_BSL_SecurityTransform(false, old_wire, old_size, decoded, sizeof(decoded), &size) &&
        CFE_ES_GetAppIDByName(&id, "BPNODE") == CFE_SUCCESS && CFE_ES_RestartApp(id) == CFE_SUCCESS &&
        wait_for_driver("restart.verify", &run_status) &&
        BPLib_BSL_SecurityTransform(false, old_wire, old_size, decoded, sizeof(decoded), &size) != 0 && size == 0 &&
        !BPLib_BSL_SecurityTransform(true, bundle, sizeof(bundle), new_wire, sizeof(new_wire), &new_size) &&
        !BPLib_BSL_SecurityTransform(false, new_wire, new_size, decoded, sizeof(decoded), &size) &&
        size == sizeof(bundle) && !memcmp(decoded, bundle, size))
    {
        OS_printf("RESTART VERIFY PASS: old key rejected and new key round-tripped\n");
    }
    else
    {
        OS_printf("RESTART VERIFY FAIL\n");
    }
    CFE_ES_ExitApp(CFE_ES_RunStatus_APP_EXIT);
}
