#include <bsl/dynamic/BundleRefState.h>
#include "bplib_bsl_security.h"
#include "bplib_cfg.h"
#include <bsl/BPSecLib_Private.h>
#include <bsl/dynamic/PublicInterfaceImpl.h>
#include <bsl/dynamic/SecurityActionSet.h>
#include <bsl/dynamic/AbsSecBlock.h>
#include <bsl/dynamic/CBOR.h>
#include <bsl/default_sc/DefaultSecContext.h>
#include <bsl/mock_bpa/MockBPA.h>
#include <bsl/mock_bpa/ctr.h>
#include <bsl/mock_bpa/agent.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static BSL_LibCtx_t library;
static bool initialized;
static bool integrity_enabled;
static bool integrity_only;
/* Sample the demo source preference once before workers start. Per-call
 * ProtectBCB overrides it. Acceptors always use the received ASB. */
static bool demo_append_tag;
static uint32_t destination_allocator, destination_node;
/* The ordinary endpoint profile pins node 10. The lunar lab provisions a
 * source interval at startup and pins each ASB to the current primary source
 * throughout a transform under mutex. */
static unsigned first_source = 10, last_source = 10, wire_source = 10;
static bool creating_bib_bcb;
static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
static const char key_name[] = "five-node-video";
static const char integrity_name[] = "five-node-integrity";
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
/* Protected by mutex during each transform. Never select keys by a
 * security-source value supplied in the received packet. */
static const char upstream_name[] = "epp-ccs-sign";
static const char downstream_name[] = "epp-ccs-verify";
static unsigned epp_node, next_custodian;
static BPLib_FlowPath path_policy;
#endif

/** Mock BPA callback that constructs the security-source EID pinned for the current transform. */
static int security_source(void *unused, BSL_HostEID_t *eid)
{
    (void)unused;
    char text[32];
    snprintf(text, sizeof(text), "ipn:%u.0", wire_source);
    return mock_bpa_eid_from_text(eid, text, NULL);
}

/** Match the decoded endpoint against an allocator, node, and service tuple. */
static bool ipn(const BSL_HostEID_t *eid, uint32_t allocator, uint64_t node, uint64_t service)
{
    const bsl_mock_eid_t *value = eid->handle;
    return value && value->scheme == BSL_MOCK_EID_IPN &&
        value->ssp.as_ipn.auth_num == allocator && value->ssp.as_ipn.node_num == node &&
        value->ssp.as_ipn.svc_num == service;
}

/** Create a security block with the lab flags before BSL computes its AAD. */
static int create_security_block(BSL_BundleRef_t *ref, uint64_t type, uint64_t *number)
{
    int status = MockBPA_CreateBlock(ref, type, number);
    if (!status && creating_bib_bcb && type == BSL_SECBLOCKTYPE_BCB)
    {
        MockBPA_Bundle_t *bundle = ref->handle;
        (*MockBPA_BlockByNum_get(bundle->blocks_num, *number))->flags = 0;
    }
    return status;
}

/** Load a dedicated key and release the temporary handle on every path. */
static int load_key(const uint8_t *key, size_t size, const char *label)
{
    BSL_Crypto_KeyHandle_t handle = NULL;
    BSL_Data_t name = BSL_DATA_INIT_VIEW((uint8_t *)label, strlen(label));
    int result = BSL_Crypto_LoadKey(key, size, &handle);
    if (!result) result = MockBPA_KeyStore_AddKey(&name, handle);
    BSL_Crypto_ReleaseKeyHandle(handle);
    return result;
}

/** Select the confidentiality-only lab profile (DIG DTN.3.00080) for allocator zero. */
int BPLib_BSL_SecurityInit(const uint8_t key[32])
{
    return BPLib_BSL_SecurityInitWithIntegrity(key, NULL);
}

/** RFC 9172 §3.9: a single source may not manufacture a plaintext
 * integrity result by silently stacking BIB and BCB. Require explicit
 * experimental selection for old lab captures and interoperability tests. */
int BPLib_BSL_SecurityInitWithIntegrity(const uint8_t key[32], const uint8_t integrity_key[64])
{
    return BPLib_BSL_SecurityInitForAllocator(key, integrity_key, 0);
}

/** Strict initializer. A second key is a policy error, never permission
 * to drop a requested service. Use the dedicated BIB API for integrity only. */
int BPLib_BSL_SecurityInitForAllocator(const uint8_t key[32], const uint8_t integrity_key[64], uint32_t allocator)
{
    if (!key || integrity_key) return -1;
    return BPLib_BSL_SecurityInitProfile(key, NULL, allocator, false);
}

/** Register just the requested operations. Key ownership stays with the
 * caller. No profile is inferred from incoming security blocks. */
static int init_profile(const uint8_t key[32], const uint8_t integrity_key[64],
                        uint32_t allocator, bool experimental_combined,
                        const uint8_t *upstream, const uint8_t *downstream)
{
    if (initialized || (!key && !integrity_key && !upstream && !downstream) ||
        experimental_combined != (key != NULL && integrity_key != NULL)) return -1;
    const char *placement = getenv("BPNODE_DEMO_APPEND_AUTHTAG");
    if (placement && strcmp(placement, "0") && strcmp(placement, "1")) return -1;
    const bool append = placement && !strcmp(placement, "1");
    if (append && integrity_key) return -1;
    BSL_HostDescriptors_t descriptors = MockBPA_Agent_Descriptors(NULL);
    descriptors.get_sec_src_eid_fn = security_source;
    descriptors.block_create_fn = create_security_block;
    descriptors.block_remove_fn = MockBPA_RemoveBlock;
    if (BSL_HostDescriptors_Set(descriptors)) return -1;
    MockBPA_KeyStore_Init();
    int result = key ? load_key(key, 32, key_name) : 0;
    if (!result && integrity_key) result = load_key(integrity_key, 64, integrity_name);
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
    if (!result && upstream) result = load_key(upstream, 64, upstream_name);
    if (!result && downstream) result = load_key(downstream, 64, downstream_name);
#endif
    if (!result) result = BSL_API_InitLib(&library);
    if (!result)
    {
        BSL_SecCtxDesc_t bcb = {.execute = BSLX_BCB_Execute, .validate = BSLX_BCB_Validate};
        BSL_SecCtxDesc_t bib = {.execute = BSLX_BIB_Execute, .validate = BSLX_BIB_Validate};
        if (key) result = BSL_API_RegisterSecurityContext(&library, RFC9173_CONTEXTID_BCB_AES_GCM, bcb);
        if (!result && (integrity_key || upstream || downstream))
            result = BSL_API_RegisterSecurityContext(&library, RFC9173_CONTEXTID_BIB_HMAC_SHA2, bib);
        if (result) { int cleanup = BSL_API_DeinitLib(&library); (void)cleanup; }
    }
    if (result) { MockBPA_KeyStore_Deinit(); BSL_HostDescriptors_Clear(); return -1; }
    first_source = last_source = wire_source = 10;
    destination_allocator = allocator;
    destination_node = 50;
    integrity_enabled = integrity_key != NULL;
    integrity_only = !key;
    demo_append_tag = append;
    initialized = true;
    return 0;
}

/** Preserve the independent data-security policy for existing callers. */
int BPLib_BSL_SecurityInitProfile(const uint8_t key[32], const uint8_t integrity_key[64],
                                   uint32_t allocator, bool experimental_combined)
{
    return init_profile(key, integrity_key, allocator, experimental_combined, NULL, NULL);
}

#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
/** Build one directed service-1 flow with distinct endpoints and an optional custodian. */
static int assign_path(unsigned src, unsigned dst, unsigned via, unsigned slot, BPLib_FlowPath *path)
{
    if (!path || !src || !dst || src == dst || via == src || via == dst) return -1;
    if (slot == 1) *path = (BPLib_FlowPath){src, dst, src, 0, via ? via : dst, 0};
    else if (slot == 2 && via) *path = (BPLib_FlowPath){src, dst, via, src, dst, 2};
    else if (slot == 5) *path = (BPLib_FlowPath){src, dst, dst, via ? via : src, 0, via ? 3 : 2};
    else return -1;
    return 0;
}

/** Parse canonical unsigned decimal IDs. Reject empty fields, signs and overflow. */
static int node_number(const char **text, unsigned *out)
{
    const char *p = *text;
    if (*p < '1' || *p > '9') return -1;
    unsigned n = 0;
    do {
        unsigned digit = (unsigned)(*p++ - '0');
        if (n > (UINT32_MAX - digit) / 10) return -1;
        n = 10 * n + digit;
    } while (*p >= '0' && *p <= '9');
    *text = p;
    *out = n;
    return 0;
}

/** Resolve source,destination[,relay] without consulting received traffic. */
int BPLib_BSL_FlowPath(const char *text, unsigned slot, BPLib_FlowPath *path)
{
    unsigned src, dst, via = 0;
    if (!text || node_number(&text, &src) || *text++ != ',' || node_number(&text, &dst)) return -1;
    if (*text && (*text++ != ',' || node_number(&text, &via))) return -1;
    return *text ? -1 : assign_path(src, dst, via, slot, path);
}

/** Bind keys exclusively to the active sides of a validated flow. */
static int init_path(BPLib_FlowPath p, const uint8_t *aes, const uint8_t *up, const uint8_t *down)
{
    if ((aes != NULL) != (p.local == p.source || p.local == p.destination) ||
        (up != NULL) != (p.previous != 0) ||
        (down != NULL) != (p.next != 0) || (up && down && !memcmp(up, down, 64)) ||
        init_profile(aes, NULL, 0, false, up, down)) return -1;
    path_policy = p;
    epp_node = p.local;
    first_source = last_source = p.source;
    destination_node = p.destination;
    return 0;
}

/** Initialize one numeric path before any ingress or egress thread starts. */
int BPLib_BSL_FlowInit(const char *flow, unsigned slot, const uint8_t *aes,
                       const uint8_t *up, const uint8_t *down)
{
    BPLib_FlowPath p;
    return BPLib_BSL_FlowPath(flow, slot, &p) ? -1 : init_path(p, aes, up, down);
}

/** The linear lab numbers its IPN nodes 10 through 50 in steps of ten.
 * Only endpoints receive an AES key. A relay has distinct per-hop keys. */
int BPLib_BSL_EppInit(unsigned local, const uint8_t *aes, const uint8_t *up, const uint8_t *down)
{
    if (local < 10 || local > 50 || local % 10 ||
        (aes != NULL) != (local == 10 || local == 50) ||
        (up != NULL) != (local != 10) || (down != NULL) != (local != 50) ||
        (up && down && !memcmp(up, down, 64))) return -1;
    if (init_profile(aes, NULL, 0, false, up, down)) return -1;
    epp_node = local;
    next_custodian = local + 10;
    return 0;
}

/* Pin the permitted downstream custodian for the existing transit profile before starting workers. */
int BPLib_BSL_NextCustodian(unsigned next)
{
    if (!initialized || path_policy.local || epp_node != 20 || next != 40) return -1;
    next_custodian = next;
    return 0;
}
#endif

/** Explicit compatibility entry point for the pinned historical lab.
 * With no MAC key, use the normal authenticated-encryption profile. */
int BPLib_BSL_SecurityInitExperimental(const uint8_t key[32], const uint8_t integrity_key[64])
{
    return key ? BPLib_BSL_SecurityInitProfile(key, integrity_key, 0, integrity_key != NULL) : -1;
}

#include "legacy_profiles.inc"

/** Release the process-local context, key store, and host descriptors once workers have
 * stopped. */
void BPLib_BSL_SecurityClose(void)
{
    pthread_mutex_lock(&mutex);
    if (!initialized)
    {
        pthread_mutex_unlock(&mutex);
        return;
    }
    int cleanup_status = BSL_API_DeinitLib(&library); (void)cleanup_status;
    MockBPA_KeyStore_Deinit();
    BSL_HostDescriptors_Clear();
    integrity_enabled = false;
    integrity_only = false;
    initialized = false;
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
    epp_node = 0;
    path_policy = (BPLib_FlowPath){0};
#endif
    pthread_mutex_unlock(&mutex);
}

/** Check that a required abstract security block parameter exists and has the expected integer
 * value. */
static bool parameter(const BSL_AbsSecBlock_t *asb, int64_t id, int64_t expected)
{
    BSLB_VariantPtr_t *const *entry = BSLB_VariantPtrMap_cget(asb->params, id);
    int64_t value;
    return entry && !BSL_Variant_GetAsInt64(BSLB_VariantPtr_cref(*entry), &value) && value == expected;
}

/** Validate the context, source, and single target, and extract the GCM nonce. */
static bool accept_bcb(const MockBPA_CanonicalBlock_t *block, uint64_t *number, uint8_t iv[12])
{
    if (!block) return false;
    BSL_AbsSecBlock_t asb;
    BSL_AbsSecBlock_Init(&asb);
    BSL_Data_t data = BSL_DATA_INIT_VIEW(block->btsd, block->btsd_len);
    BSL_Data_t nonce = BSL_DATA_INIT_NULL;
    bool valid = !BSL_CBOR_Decode(&data, (BSL_CBOR_Decode_f)BSL_AbsSecBlock_Decode, &asb);
    valid = valid && asb.sec_context_id == RFC9173_CONTEXTID_BCB_AES_GCM &&
        ipn(&asb.source_eid, 0, wire_source, 0) && BSL_AbsSecBlock_TargetList_size(asb.target_results) == 1 &&
        parameter(&asb, RFC9173_BCB_SECPARAM_AESVARIANT, RFC9173_BCB_AES_VARIANT_A256GCM) &&
        parameter(&asb, RFC9173_BCB_SECPARAM_AADSCOPE, 7);
    if (valid)
    {
        BSL_AbsSecBlock_TargetPtr_t *const *target = BSL_AbsSecBlock_TargetList_cget(asb.target_results, 0);
        BSLB_VariantPtr_t *const *entry = BSLB_VariantPtrMap_cget(asb.params, RFC9173_BCB_SECPARAM_IV);
        valid = entry && !BSL_Variant_GetAsBytestr(BSLB_VariantPtr_cref(*entry), &nonce) &&
            nonce.len == 12;
        if (valid)
        {
            *number = BSL_AbsSecBlock_TargetPtr_cref(*target)->target_block_num;
            memcpy(iv, nonce.ptr, 12);
        }
    }
    BSL_Data_Deinit(&nonce);
    BSL_AbsSecBlock_Deinit(&asb);
    return valid;
}

/** Check the decrypted BIB against the endpoint's full-scope payload policy. */
static bool accept_bib(const MockBPA_CanonicalBlock_t *block)
{
    if (!block) return false;
    BSL_AbsSecBlock_t asb;
    BSL_AbsSecBlock_Init(&asb);
    BSL_Data_t data = BSL_DATA_INIT_VIEW(block->btsd, block->btsd_len);
    bool valid = !BSL_CBOR_Decode(&data, (BSL_CBOR_Decode_f)BSL_AbsSecBlock_Decode, &asb);
    valid = valid && asb.sec_context_id == RFC9173_CONTEXTID_BIB_HMAC_SHA2 &&
        ipn(&asb.source_eid, 0, wire_source, 0) && BSL_AbsSecBlock_TargetList_size(asb.target_results) == 1 &&
        parameter(&asb, RFC9173_BIB_PARAMID_SHA_VARIANT, RFC9173_BIB_SHA_HMAC512) &&
        parameter(&asb, RFC9173_BIB_PARAMID_INTEG_SCOPE_FLAG, 7) &&
        !BSLB_VariantPtrMap_cget(asb.params, RFC9173_BIB_PARAMID_WRAPPED_KEY);
    if (valid)
    {
        BSL_AbsSecBlock_TargetPtr_t *const *target = BSL_AbsSecBlock_TargetList_cget(asb.target_results, 0);
        valid = BSL_AbsSecBlock_TargetPtr_cref(*target)->target_block_num == 1;
    }
    BSL_AbsSecBlock_Deinit(&asb);
    return valid;
}

/** Execute one security operation and require its individual conclusion. */
static bool apply_security(mock_bpa_ctr_t *container, bool protect, bool integrity,
                           uint64_t target, uint64_t security, bool append_tag)
{
    BSL_SecOper_t operation;
    BSL_SecurityAction_t action;
    BSL_SecurityActionSet_t actions;
    BSL_SecOper_Init(&operation);
    BSL_SecurityAction_Init(&action);
    BSL_SecurityActionSet_Init(&actions);
    BSL_SecOper_Populate(&operation,
        integrity ? RFC9173_CONTEXTID_BIB_HMAC_SHA2 : RFC9173_CONTEXTID_BCB_AES_GCM,
        target, security, integrity ? BSL_SECBLOCKTYPE_BIB : BSL_SECBLOCKTYPE_BCB,
        protect ? BSL_SECROLE_SOURCE : BSL_SECROLE_ACCEPTOR, BSL_POLICYACTION_DROP_BUNDLE, 0);
    if (integrity)
    {
        const char *label = integrity_name;
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
        if (epp_node) label = protect ? upstream_name : downstream_name;
#endif
        BSL_Variant_SetTextstr(BSL_SecOper_AddOption(&operation, BSLX_BIB_OPT_KEY_ID), label);
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&operation, BSLX_BIB_OPT_SCOPE), 7);
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&operation, BSLX_BIB_OPT_SHA_VARIANT), RFC9173_BIB_SHA_HMAC512);
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&operation, BSLX_BIB_OPT_USE_KEY_WRAP), 0);
    }
    else
    {
        BSL_Variant_SetTextstr(BSL_SecOper_AddOption(&operation, BSLX_BCB_OPT_KEY_ID), key_name);
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&operation, BSLX_BCB_OPT_SCOPE), 7);
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&operation, BSLX_BCB_OPT_AES_VARIANT), RFC9173_BCB_AES_VARIANT_A256GCM);
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&operation, BSLX_BCB_OPT_USE_KEY_WRAP), 0);
    }
    bool success = false;
    if (append_tag)
    {
        /* Never silently fall back to a different wire format on failure. */
        BSL_Variant_t *option = BSL_SecOper_AddOption(&operation, BSLX_BCB_OPT_APPEND_AUTHTAG);
        if (!option) goto cleanup;
        BSL_Variant_SetInt64(option, 1);
    }
    int appended = BSL_SecurityAction_AppendSecOper(&action, &operation);
    /* AppendSecOper moves ownership into the action. */
    if (!appended) BSL_SecOper_Init(&operation);
    if (!appended && !BSL_SecurityActionSet_AppendAction(&actions, &action))
    {
        creating_bib_bcb = protect && !integrity && target != 1;
        int status = BSL_SecCtx_ExecutePolicyActionSet(&library, &container->bundle_ref, &actions);
        creating_bib_bcb = false;
        if (!status)
        {
            const BSL_SecurityAction_t *executed = BSL_SecurityActionSet_GetActionAtIndex(&actions, 0);
            success = BSL_SecOper_GetConclusion(BSL_SecurityAction_GetSecOperAtIndex(executed, 0)) ==
                BSL_SECOP_CONCLUSION_SUCCESS;
        }
    }
cleanup:
    BSL_SecurityActionSet_Deinit(&actions);
    BSL_SecurityAction_Deinit(&action);
    BSL_SecOper_Deinit(&operation);
    return success;
}

/** Find the block by its validated bundle-local number. */
static MockBPA_CanonicalBlock_t *find_block(MockBPA_Bundle_t *bundle, uint64_t number)
{
    MockBPA_CanonicalBlock_t **block = MockBPA_BlockByNum_get(bundle->blocks_num, number);
    return block ? *block : NULL;
}

/* Optional demo-only audit trail used to compare source IVs across restarts. */
static int audit_source_iv(const MockBPA_Bundle_t *bundle)
{
    const char *path = getenv("BPNODE_DEMO_IV_AUDIT");
    if (!path || !path[0]) return 0;
    FILE *stream = fopen(path, "a");
    if (!stream) return -1;
    unsigned written = 0;
    MockBPA_BlockList_it_t iterator;
    for (MockBPA_BlockList_it(iterator, bundle->blocks); !MockBPA_BlockList_end_p(iterator); MockBPA_BlockList_next(iterator))
    {
        const MockBPA_CanonicalBlock_t *block = MockBPA_CanonicalBlockPtr_ref(*MockBPA_BlockList_ref(iterator));
        if (block->blk_type != BSL_SECBLOCKTYPE_BCB) continue;
        uint64_t target;
        uint8_t iv[12];
        if (!accept_bcb(block, &target, iv)) break;
        for (size_t i = 0; i < sizeof(iv); ++i) fprintf(stream, "%02x", iv[i]);
        fputc('\n', stream);
        ++written;
    }
    int failed = ferror(stream);
    if (fclose(stream)) failed = 1;
    return !failed && written == (integrity_enabled ? 2u : 1u) ? 0 : -1;
}

/** Order the three security blocks for the mixed Rust/legacy wire profile.
 * The mock encoder already places payload last. Reordering happens after the
 * final security operation, so the number index is no longer consulted. */
static bool order_combined_blocks(MockBPA_Bundle_t *bundle, uint64_t bib_number)
{
    MockBPA_CanonicalBlock_t *slots[3];
    unsigned count = 0;
    MockBPA_BlockList_it_t iterator;
    for (MockBPA_BlockList_it(iterator, bundle->blocks); !MockBPA_BlockList_end_p(iterator);
         MockBPA_BlockList_next(iterator))
    {
        MockBPA_CanonicalBlock_t *block = MockBPA_CanonicalBlockPtr_ref(*MockBPA_BlockList_ref(iterator));
        if (block->blk_num >= bib_number && block->blk_num <= bib_number + 2)
        {
            if (count == 3) return false;
            slots[count++] = block;
        }
    }
    if (count != 3 || slots[0]->blk_num != bib_number + 2 ||
        slots[1]->blk_num != bib_number + 1 || slots[2]->blk_num != bib_number) return false;
    MockBPA_CanonicalBlock_t encrypted_bib_bcb = *slots[0];
    *slots[0] = *slots[2];
    *slots[2] = encrypted_bib_bcb;
    return true;
}

/** Serialize one protect or accept operation under the bridge mutex. Publish encoded bytes only
 * after policy, crypto, and capacity checks pass. */
static int transform(bool protect, bool bcb_only, bool append_tag, const void *input, size_t input_size,
                              void *output, size_t capacity, size_t *output_size)
{
    if (output_size) *output_size = 0;
    if (!input || !output || !output_size || !input_size || input_size > BPLIB_MAX_BUNDLE_LEN) return -1;
    pthread_mutex_lock(&mutex);
    if (!initialized ||
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
        (path_policy.local ? (protect ? path_policy.local != path_policy.source : path_policy.local != path_policy.destination)
                     : (epp_node && epp_node != 10 && epp_node != 50)) ||
#endif
        (bcb_only && (integrity_only || integrity_enabled)))
    {
        pthread_mutex_unlock(&mutex);
        return -1;
    }
    int result = -1;
    mock_bpa_ctr_t container;
    mock_bpa_ctr_init(&container);
    if (BSL_Data_CopyFrom(&container.encoded, input_size, input) || mock_bpa_ctr_decode(&container)) goto done;
    MockBPA_Bundle_t *bundle = container.bundle;
    /* RFC 9171 section 4.3.1 permits omission only for a primary-target BIB.
     * Both supported endpoint profiles protect the payload. The mock decoder
     * already validates the value of any supplied CRC before this check. */
    if (bundle->primary_block.crc_type == BSL_BUNDLECRCTYPE_NONE) goto done;
    wire_source = first_source;
    while (!ipn(&bundle->primary_block.src_node_id, 0, wire_source, 1))
    {
        if (wire_source == last_source) goto done;
        ++wire_source;
    }
    if (!ipn(&bundle->primary_block.dest_eid, destination_allocator, destination_node, 1) || bundle->primary_block.flags & 3) goto done;
    uint64_t next_number = 2, bib_number = 0;
    uint64_t bcb_numbers[2], bcb_targets[2];
    uint8_t nonces[2][12];
    unsigned payloads = 0, bcbs = 0;
    MockBPA_BlockList_it_t iterator;
    for (MockBPA_BlockList_it(iterator, bundle->blocks); !MockBPA_BlockList_end_p(iterator); MockBPA_BlockList_next(iterator))
    {
        const MockBPA_CanonicalBlock_t *block = MockBPA_CanonicalBlockPtr_ref(*MockBPA_BlockList_ref(iterator));
        if (find_block(bundle, block->blk_num) != block) goto done;
        if (block->blk_num >= next_number)
        {
            if (block->blk_num == UINT64_MAX) goto done;
            next_number = block->blk_num + 1;
        }
        if (block->blk_type == 1 && block->blk_num == 1) payloads++;
        if (block->blk_type == 11)
        {
            if (protect || !integrity_enabled || bib_number || block->blk_num < 2) goto done;
            bib_number = block->blk_num;
        }
        if (block->blk_type == 12)
        {
            if (protect || integrity_only || bcbs == 2 || !accept_bcb(block, &bcb_targets[bcbs], nonces[bcbs])) goto done;
            /* Direct policy execution requires BSL to cache the received BCB first. */
            BSL_CanonicalBlock_t metadata;
            if (MockBPA_GetBlockMetadata(&container.bundle_ref, block->blk_num, &metadata) ||
                BSL_BundleRefState_CacheASB(container.bundle_ref.bsl_data, &container.bundle_ref, &metadata)) goto done;
            bcb_numbers[bcbs++] = block->blk_num;
        }
    }
    if (payloads != 1) goto done;
    MockBPA_CanonicalBlock_t *payload = find_block(bundle, 1);
    /* RFC 9173 section 4.8.1 removes the CRC from the encrypted target.
     * Apply the same wire-format check in both receiving profiles. */
    if (!protect && payload->crc_type != BSL_BUNDLECRCTYPE_NONE) goto done;
    if (protect)
    {
        /* RFC 9173 requires removing the target CRC before either security operation. */
        payload->crc_type = 0;
        if (integrity_only)
        {
            /* RFC 9173 §3.8.1 authenticates the CRC-free target. */
            if (!apply_security(&container, true, true, 1, next_number, false)) goto done;
        }
        else if (integrity_enabled)
        {
            if (next_number > UINT64_MAX - 2) goto done;
            bib_number = next_number++;
            if (!apply_security(&container, true, true, 1, bib_number, false)) goto done;
            if (!apply_security(&container, true, false, 1, next_number, false) ||
                !apply_security(&container, true, false, bib_number, next_number + 1, false)) goto done;
            uint64_t target;
            if (!accept_bcb(find_block(bundle, next_number), &target, nonces[0]) ||
                !accept_bcb(find_block(bundle, next_number + 1), &target, nonces[1]) ||
                !memcmp(nonces[0], nonces[1], sizeof(nonces[0]))) goto done;
        }
        else if (!apply_security(&container, true, false, 1, next_number, bcb_only ? append_tag : demo_append_tag)) goto done;
    }
    else if (integrity_only)
    {
        /* Check target, source, HMAC variant and scope before BSL verification. */
        /* A plaintext BIB, unlike one recovered by a BCB operation, has
         * not been indexed in the BSL bundle state yet. */
        BSL_CanonicalBlock_t metadata;
        if (!bib_number || bcbs || !accept_bib(find_block(bundle, bib_number)) ||
            MockBPA_GetBlockMetadata(&container.bundle_ref, bib_number, &metadata) ||
            BSL_BundleRefState_CacheASB(container.bundle_ref.bsl_data, &container.bundle_ref, &metadata) ||
            !apply_security(&container, false, true, 1, bib_number, false)) goto done;
    }
    else if (integrity_enabled)
    {
        MockBPA_CanonicalBlock_t *bib = find_block(bundle, bib_number);
        if (!bib || bib->crc_type != BSL_BUNDLECRCTYPE_NONE) goto done;
        if (!bib_number || bcbs != 2 || bcb_numbers[0] == bcb_numbers[1] ||
            !memcmp(nonces[0], nonces[1], sizeof(nonces[0]))) goto done;
        unsigned payload_bcb = bcb_targets[0] == 1 ? 0 : 1;
        unsigned bib_bcb = 1 - payload_bcb;
        if (bcb_targets[payload_bcb] != 1 || bcb_targets[bib_bcb] != bib_number ||
            !apply_security(&container, false, false, bib_number, bcb_numbers[bib_bcb], false) ||
            !apply_security(&container, false, false, 1, bcb_numbers[payload_bcb], false) ||
            !accept_bib(find_block(bundle, bib_number)) ||
            !apply_security(&container, false, true, 1, bib_number, false)) goto done;
    }
    else if (bcbs != 1 || bcb_targets[0] != 1 ||
        !apply_security(&container, false, false, 1, bcb_numbers[0], false)) goto done;

    mock_bpa_ctr_sort_blocks(&container);
    if (protect && integrity_enabled && !integrity_only && !order_combined_blocks(bundle, bib_number)) goto done;
    if (!mock_bpa_ctr_encode(&container) && container.encoded.len <= capacity &&
        container.encoded.len <= BPLIB_MAX_BUNDLE_LEN && (!protect || integrity_only || !audit_source_iv(bundle)))
    {
        memcpy(output, container.encoded.ptr, container.encoded.len);
        *output_size = container.encoded.len;
        result = 0;
    }
done:
    if (!result && protect && !bcb_only && demo_append_tag)
        fprintf(stderr, "DEMO BCB source appended 16-byte authentication tag\n");
    mock_bpa_ctr_deinit(&container);
    pthread_mutex_unlock(&mutex);
    return result;
}

/** Keep the existing ASB source policy and accept either BSL tag placement. */
int BPLib_BSL_SecurityTransform(bool protect, const void *input, size_t input_size,
                               void *output, size_t capacity, size_t *output_size)
{
    return transform(protect, false, false, input, input_size, output, capacity, output_size);
}

/** Explicit placement is scoped to one BCB source call under the bridge lock. */
int BPLib_BSL_ProtectBCB(bool append_tag, const void *input, size_t input_size,
                         void *output, size_t capacity, size_t *output_size)
{
    return transform(true, true, append_tag, input, input_size, output, capacity, output_size);
}

#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
/** Check ION's additional age as a minimally encoded, unexpired CBOR uint. */
static bool transit_age(const MockBPA_CanonicalBlock_t *b, uint64_t lifetime)
{
    const uint8_t *data = b->btsd;
    if (!b->btsd_len || data[0] > 27) return false;
    unsigned ai = data[0];
    if (ai < 24) return b->btsd_len == 1 && ai < lifetime;
    size_t bytes = (size_t)1 << (ai - 24);
    if (b->btsd_len != bytes + 1) return false;
    uint64_t age = 0;
    for (size_t i = 1; i <= bytes; ++i) age = (age << 8) | data[i];
    const uint64_t minimum[] = {24, 256, 65536, UINT64_C(4294967296)};
    return age >= minimum[ai - 24] && age < lifetime;
}

/** Authenticate the next custodian and full administrative payload with BSL.
 * The ordinary BP parser still checks the CCS record, lifetime, sequence
 * ranges and storage authority after BIB verification. */
int BPLib_BSL_EppCcs(bool sign, const void *input, size_t size, void *output,
                     size_t capacity, size_t *written)
{
    if (written) *written = 0;
    if (!input || !output || !written || !size || size > BPLIB_MAX_BUNDLE_LEN) return -1;
    pthread_mutex_lock(&mutex);
    int status = -1;
    mock_bpa_ctr_t ctr;
    if (!initialized || !epp_node ||
        (path_policy.local ? !(sign ? path_policy.previous : path_policy.next)
                     : (sign ? epp_node == 10 : epp_node == 50))) goto unlock;
    mock_bpa_ctr_init(&ctr);
    if (BSL_Data_CopyFrom(&ctr.encoded, size, input) || mock_bpa_ctr_decode(&ctr)) goto done;
    MockBPA_Bundle_t *bundle = ctr.bundle;
    unsigned receiver;
    if (path_policy.local)
    {
        wire_source = sign ? path_policy.local : path_policy.next;
        receiver = sign ? path_policy.previous : path_policy.local;
    }
    else
    {
        wire_source = sign ? epp_node : next_custodian;
        receiver = sign ? epp_node - 10 : epp_node;
    }
    if (bundle->primary_block.crc_type == BSL_BUNDLECRCTYPE_NONE ||
        (bundle->primary_block.flags != 2 && bundle->primary_block.flags != 6) ||
        !ipn(&bundle->primary_block.src_node_id, 0, wire_source, 0) ||
        !ipn(&bundle->primary_block.dest_eid, 0, receiver, 0)) goto done;

    MockBPA_CanonicalBlock_t *payload = NULL, *bib = NULL;
    /* ION at ipn:30.0 adds Previous Node and Age after the BIB.
     * Never use these mutable link blocks to authorize a custody release.
     * Only the configured transit path may supply this exact pair. */
    const bool transit = !sign && !path_policy.local && epp_node == 20 && next_custodian == 40;
    const uint8_t via[] = {0x82, 2, 0x82, 0x18, 30, 0};
    bool previous = false, added_age = false, age = false;
    MockBPA_BlockList_it_t it;
    for (MockBPA_BlockList_it(it, bundle->blocks); !MockBPA_BlockList_end_p(it); MockBPA_BlockList_next(it))
    {
        MockBPA_CanonicalBlock_t *b = MockBPA_CanonicalBlockPtr_ref(*MockBPA_BlockList_ref(it));
        if (find_block(bundle, b->blk_num) != b) goto done;
        if (b->blk_type == 1 && b->blk_num == 1 && !payload && !b->flags) payload = b;
        else if (transit && b->blk_type == 6 && b->blk_num == 3 && b->flags == 16 &&
                 !b->crc_type && !previous && b->btsd_len == sizeof(via) &&
                 !memcmp(b->btsd, via, sizeof(via))) previous = true;
        else if (transit && b->blk_type == 7 && b->blk_num == 4 && b->flags == 1 &&
                 !b->crc_type && !added_age && transit_age(b, bundle->primary_block.lifetime)) added_age = true;
        else if (!transit && b->blk_type == 7 && b->blk_num == 2 && !age) age = true;
        else if (!sign && b->blk_type == 11 && !bib && !b->flags && !b->crc_type) bib = b;
        else goto done;
    }
    /* CCSDS 734.6-O-1 field 13 in a two-item administrative record.
     * Never sign a general data bundle or an unrelated report. */
    if (!payload || payload->btsd_len < 3 || memcmp(payload->btsd, (const uint8_t[]){0x82, 13}, 2)) goto done;
    if (transit && (!previous || !added_age)) goto done;
    uint64_t number = age ? 3 : 2;
    if (sign)
    {
        payload->crc_type = BSL_BUNDLECRCTYPE_NONE;
        if (!apply_security(&ctr, true, true, 1, number, false)) goto done;
    }
    else
    {
        BSL_CanonicalBlock_t metadata;
        if (!bib || bib->blk_num != number || payload->crc_type || !accept_bib(bib) ||
            MockBPA_GetBlockMetadata(&ctr.bundle_ref, number, &metadata) ||
            BSL_BundleRefState_CacheASB(ctr.bundle_ref.bsl_data, &ctr.bundle_ref, &metadata) ||
            !apply_security(&ctr, false, true, 1, number, false)) goto done;
        /* Restore the payload CRC for the local BPA after consuming its BIB. */
        payload = find_block(bundle, 1);
        if (!payload) goto done;
        payload->crc_type = BSL_BUNDLECRCTYPE_16;
    }
    mock_bpa_ctr_sort_blocks(&ctr);
    if (mock_bpa_ctr_encode(&ctr) || ctr.encoded.len > capacity || ctr.encoded.len > BPLIB_MAX_BUNDLE_LEN)
        goto done;
    memcpy(output, ctr.encoded.ptr, ctr.encoded.len);
    *written = ctr.encoded.len;
    status = 0;
done:
    mock_bpa_ctr_deinit(&ctr);
unlock:
    pthread_mutex_unlock(&mutex);
    return status;
}
#endif
