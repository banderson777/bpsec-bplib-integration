/* SPDX-License-Identifier: Apache-2.0 */
/* Exercise the production sample policy parser through its public API. */
#include "DefaultScUtils.h"
#include <bsl/sample_pp/PolicyParser.h>
#include <bsl/mock_bpa/MockBPA.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/** Require exact status and population, including incremental parsing of a
 * valid first rule followed by a rejected rule. Never activate a failed policy.
 * Remove alternating keys to exercise rebalancing and validate the survivors. */
static void check_file(const char *path, int expected)
{
    BSLP_PolicyProvider_t *p = BSLP_PolicyProvider_New(1);
    assert(p != NULL);
    int status = BSLP_PolicyParser_LoadFile(path, p);
    int retained = expected < 0 ? -1 - expected : expected;
    size_t count = BSLP_PolicyProvider_RuleCount(p);
    if ((status == BSL_SUCCESS) != (expected >= 0) ||
        count != (size_t)retained)
    {
        fprintf(stderr, "policy fixture %s returned %d with %zu rules, expected %d\n",
                path, status, count, expected);
        abort();
    }
    for (int pass = 1; pass <= 2; ++pass)
    {
        for (int i = pass; i <= retained; i += 2)
        {
            assert(BSLP_PolicyProvider_GetRuleById(p, i) != NULL);
            assert(BSLP_PolicyProvider_RemoveRuleById(p, i) == BSL_SUCCESS);
            assert(BSLP_PolicyProvider_GetRuleById(p, i) == NULL);
            assert(BSLP_PolicyProvider_RuleCount(p) == --count);
        }
    }
    BSLP_PolicyProvider_ClearRules(p);
    assert(BSLP_PolicyProvider_RuleCount(p) == 0);
    BSLP_PolicyProvider_Destroy(p);
}

/** Exercise bit-field policy combinations independently of the JSON path. */
static void check_bits(void)
{
    BSLP_PolicyProvider_t *p = BSLP_PolicyProvider_New(2);
    assert(p);
    for (unsigned int n = 0; n < 256; ++n)
    {
        char bits[24];
        snprintf(bits, sizeof(bits), "0x%x,%u", n, 255 - n);
        assert(BSLP_PolicyParser_FromBitstringList(bits, p) == BSL_SUCCESS);
        assert(BSLP_PolicyProvider_RuleCount(p) == 2);
        BSLP_PolicyProvider_ClearRules(p);
    }
    BSLP_PolicyProvider_Destroy(p);
}

/** Use the component runner's descriptors and allocator lifecycle. Each
 * fixture name starts with its expected rule count or -(retained + 1) for rejection. */
int main(int argc, char **argv)
{
    BSL_TestContext_t ctx = {0};
    assert(argc > 1);
    assert(BSL_HostDescriptors_Set(MockBPA_Agent_Descriptors(NULL)) == BSL_SUCCESS);
    mock_bpa_LogOpen();
    assert(setenv("BSL_TEST_LOCAL_IPN_EID", "ipn:2.1", 1) == 0);
    assert(BSL_TestContext_Init(&ctx) == BSL_SUCCESS);
    for (int i = 1; i < argc; ++i)
    {
        if (strcmp(argv[i], "bits") == 0)
            check_bits();
        else
        {
            char *suffix;
            long expected = strtol(argv[i], &suffix, 10);
            assert(suffix != argv[i] && *suffix == '_' && expected >= -2 && expected <= 2048);
            check_file(argv[i], (int)expected);
        }
    }
    assert(BSL_TestContext_Deinit(&ctx) == BSL_SUCCESS);
    mock_bpa_LogClose();
    BSL_HostDescriptors_Clear();
    printf("policy fixtures checked %d\n", argc - 1);
    return 0;
}
