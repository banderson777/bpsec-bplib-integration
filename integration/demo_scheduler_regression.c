/* Exercise BPNode's real demo link loop with a deterministic OSAL delay and
 * disconnected contact. No wall-clock thresholds or network peers are needed. */
#include "../bpnode/fsw/src/bpnode_demo.c"
#undef NDEBUG
#include <assert.h>

BPNode_AppData_t BPNode_AppData;
static unsigned elapsed_ms, polls, wakes, exits, expected_contact, wake_period;

/** Advance virtual time by the actual delay requested by the link worker. */
int32 OS_TaskDelay(uint32 milliseconds)
{
    assert(milliseconds > 0 && milliseconds <= 200);
    elapsed_ms += milliseconds;
    assert(elapsed_ms <= 400);
    return OS_SUCCESS;
}

/** Verify that scheduled work runs at the requested instants and on contact zero only. */
void BPNode_NotifSet(BPNode_Notif_t *notification)
{
    assert(notification == &BPNode_AppData.ChildStartWorkNotif);
    assert(expected_contact == 0 && elapsed_ms == wakes * wake_period);
    ++wakes;
}

/** Accept initial contact setup for the isolated worker. */
BPLib_Status_t BPLib_CLA_ContactSetup(BPLib_Instance_t *instance, uint32_t contact)
{
    assert(instance == &BPNode_AppData.BplibInst && contact == expected_contact);
    return BPLIB_SUCCESS;
}

/** Simulate an unavailable neighbor and stop the test after two full poll intervals. */
BPLib_Status_t BPLib_CLA_GetContactRunState(uint32_t contact, BPLib_CLA_ContactRunState_t *state)
{
    assert(contact == expected_contact && elapsed_ms == polls * 200);
    ++polls;
    *state = BPLIB_CLA_STOPPED;
    return elapsed_ms == 400 ? BPLIB_ERROR : BPLIB_SUCCESS;
}

/** Leave the disconnected neighbor unavailable for the next contact poll. */
BPLib_Status_t BPLib_CLA_ContactStart(BPLib_Instance_t *instance, uint32_t contact)
{
    return BPLib_CLA_ContactSetup(instance, contact);
}

/** An unavailable contact cannot transition from started to stopped in this fixture. */
BPLib_Status_t BPLib_CLA_ContactStop(BPLib_Instance_t *instance, uint32_t contact)
{
    (void)instance;
    (void)contact;
    abort();
}

/** The fixture uses a relay with no local application input. */
BPLib_Status_t BPLib_PI_TryIngress(BPLib_Instance_t *instance, uint32_t channel, void *adu, size_t size)
{
    (void)instance;
    (void)channel;
    (void)adu;
    (void)size;
    abort();
}

/** Record termination after the final simulated contact check. */
void CFE_ES_ExitChildTask(void)
{
    ++exits;
}

/** Validate worker and contact cadence for a scheduler owner or a secondary contact. */
static void check_schedule(bool four, unsigned contact, unsigned period)
{
    four_mocs = four;
    expected_contact = contact;
    wake_period = period;
    elapsed_ms = polls = wakes = exits = 0;
    link_loop(contact);
    assert(polls == 3 && exits == 1);
    assert(wakes == (contact == 0 ? 1 + 400 / period : 0));
}

/* Run the scheduler assertions and report failure to the caller. */
int main(void)
{
    unsetenv("BPNODE_DEMO_DISABLE_CONTACT");
    lunar = true;
    check_schedule(true, 0, 100);
    check_schedule(false, 0, 200);
    check_schedule(true, 1, 200);
    check_schedule(false, 1, 200);
    lunar = false;
    check_schedule(false, 0, 25);
    check_schedule(false, 1, 200);
    feed_delay_ms = 50;
    check_schedule(false, 0, 100);
    check_schedule(false, 1, 200);
    return 0;
}
