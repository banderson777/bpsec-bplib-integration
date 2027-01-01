/* SPDX-License-Identifier: Apache-2.0 */
/* Exercise native BSL ownership, canonical encoding and policy lifetimes. */
#include "DefaultScUtils.h"
#include <bsl/BPSecLib_Private.h>
#include <bsl/sample_pp/SamplePolicyProvider.h>
#include <bsl/mock_bpa/MockBPA.h>
#include <bsl/dynamic/SecOperation.h>
#include <bsl/cose_sc/CoseMsg.h>
#include <bsl/cose_sc/AadScope.h>
#include <bsl/dynamic/AbsSecBlock.h>
#include <bsl/dynamic/BundleRefState.h>
#include <bsl/dynamic/CBOR.h>
#include <bsl/dynamic/SecurityActionSet.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef NDEBUG
#error Assertions must be active
#endif
#define OK(expr) assert((expr) == BSL_SUCCESS)
enum { WIDTH = 257 };

/** Count the single release of an application-owned provider context. */
static void release(void *data)
{
    unsigned *counter = data;
    assert(counter && ++*counter == 1);
}

/** Keep the registry populated during insertions. Require exactly one callback
 * per registered owner, including interleaved removals and final shutdown. */
static void providers(unsigned stride)
{
    BSL_LibCtx_t lib = {0};
    unsigned hits[WIDTH] = {0};
    OK(BSL_API_InitLib(&lib));
    BSL_PolicyDesc_t desc = {.query_fn = BSLP_QueryPolicy, .finalize_fn = BSLP_FinalizePolicy, .deinit_fn = release};
    for (unsigned i = 0; i < WIDTH; ++i)
    {
        unsigned n = (stride * i) % WIDTH;
        desc.user_data = &hits[n];
        OK(BSL_API_RegisterPolicyProvider(&lib, n + 1, desc));
    }
    for (unsigned i = 0; i < WIDTH - 8; ++i)
    {
        unsigned n = (i * 53) % WIDTH;
        assert(!hits[n]);
        OK(BSL_API_DeregisterPolicyProvider(&lib, n + 1));
        OK(BSL_API_DeregisterPolicyProvider(&lib, n + 1));
        assert(hits[n] == 1);
    }
    desc.deinit_fn = NULL;
    desc.user_data = NULL;
    OK(BSL_API_RegisterPolicyProvider(&lib, WIDTH + 1, desc));
    OK(BSL_API_DeregisterPolicyProvider(&lib, WIDTH + 1));
    OK(BSL_API_RegisterPolicyProvider(&lib, WIDTH + 2, desc));
    OK(BSL_API_DeinitLib(&lib));
    for (unsigned i = 0; i < WIDTH; ++i)
        assert(hits[i] == 1);
}

/** Check the typed value, even when different namespaces share a label. */
static void expect_integer(const BSL_Variant_t *value, int64_t expected)
{
    int64_t actual = -1;
    assert(value);
    OK(BSL_Variant_GetAsInt64(value, &actual));
    assert(actual == expected);
}

/** Retain a security operation across clearing and teardown of the original.
 * Zero entries, split levels and out-of-order inserts exercise different paths. */
static void operations(unsigned n, unsigned stride)
{
    BSL_SecOper_t source, copy;
    BSL_SecOper_Init(&source);
    BSL_SecOper_Populate(&source, 1, 1, 2, BSL_SECBLOCKTYPE_BIB, BSL_SECROLE_VERIFIER, 0, 77);
    for (unsigned i = 0; i < n; ++i)
    {
        int64_t k = (i * stride) % n + 1;
        BSL_Variant_SetInt64(BSL_SecOper_AddOption(&source, k), k);
        BSL_Variant_SetInt64(BSL_SecOper_AddParam(&source, k), k + 300);
        BSL_Variant_SetInt64(BSL_SecOper_AddResult(&source, k), k + 600);
    }
    BSL_SecOper_InitSet(&copy, &source);
    BSL_SecOper_ClearParamsAndResults(&source);
    assert(BSL_SecOper_CountOptions(&source) == n && !BSL_SecOper_CountParams(&source)
           && !BSL_SecOper_CountResults(&source));
    BSL_SecOper_Deinit(&source);
    assert(BSL_SecOper_CountOptions(&copy) == n && BSL_SecOper_CountParams(&copy) == n
           && BSL_SecOper_CountResults(&copy) == n);
    for (unsigned i = 1; i <= n; ++i)
    {
        expect_integer(BSL_SecOper_FindOption(&copy, i), i);
        expect_integer(BSL_SecOper_FindParam(&copy, i), i + 300);
        expect_integer(BSL_SecOper_FindResult(&copy, i), i + 600);
    }
    assert(!BSL_SecOper_FindResult(&copy, 0) && !BSL_SecOper_FindParam(&copy, n + 1)
           && !BSL_SecOper_FindOption(&copy, n + 1));
    BSL_SecOper_Deinit(&copy);
}

/** Generate an independent CBOR dictionary in natural, reverse or interleaved order. */
static UsefulBufC fixture(UsefulBuf output, unsigned n, unsigned stride)
{
    QCBOREncodeContext enc;
    QCBOREncode_Init(&enc, output);
    QCBOREncode_OpenMap(&enc);
    for (unsigned i = 0; i < n; ++i)
    {
        unsigned label = i * stride % n;
        QCBOREncode_AddInt64(&enc, label);
        QCBOREncode_AddInt64(&enc, 1 + label % 3);
    }
    QCBOREncode_CloseMap(&enc);
    UsefulBufC result;
    assert(QCBOREncode_Finish(&enc, &result) == QCBOR_SUCCESS);
    return result;
}

/** Exercise native map decoders and require exact canonical output.
 * Shrinking the scope on reuse checks that stale authenticated targets are gone. */
static void maps(bool scope, unsigned stride)
{
    BSLX_CoseSc_AadScope_t aad;
    BSLX_CoseSc_AadScope_init(aad);
    const unsigned sizes[] = {0,1,5,17,65,WIDTH,4,0};
    for (size_t index = 0; index < sizeof(sizes)/sizeof(sizes[0]); ++index)
    {
        unsigned n = sizes[index];
        unsigned char a[4096], b[4096], c[4096];
        UsefulBufC wire = fixture((UsefulBuf){a,sizeof(a)}, n, stride == 0 ? n - 1 : stride);
        UsefulBufC canonical = fixture((UsefulBuf){b,sizeof(b)}, n, 1);
        QCBORDecodeContext dec;
        QCBORDecode_Init(&dec, wire, QCBOR_DECODE_MODE_MAP_AS_ARRAY);
        QCBOREncodeContext enc;
        QCBOREncode_Init(&enc, (UsefulBuf){c,sizeof(c)});
        if (scope)
        {
            OK(BSLX_CoseSc_AadScope_Decode(&dec, &aad));
            OK(BSLX_CoseSc_AadScope_Encode(&enc, &aad));
        }
        else
        {
            BSLX_CoseMsg_Headers_t headers;
            BSLX_CoseMsg_Headers_Init(&headers);
            OK(BSLX_CoseMsg_Headers_Decode_Map(&dec, &headers.uhdr));
            if (n)
            {
                expect_integer(BSLX_CoseMsg_Headers_Get(&headers, n-1, false), 1 + (n-1)%3);
                assert(!BSLX_CoseMsg_Headers_Get(&headers, n-1, true));
            }
            OK(BSLX_CoseMsg_Headers_Encode_Map(&enc, &headers.uhdr));
            BSLX_CoseMsg_Headers_Deinit(&headers);
        }
        assert(QCBORDecode_Finish(&dec) == QCBOR_SUCCESS);
        UsefulBufC received;
        assert(QCBOREncode_Finish(&enc, &received) == QCBOR_SUCCESS);
        assert(received.len == canonical.len && !memcmp(received.ptr, canonical.ptr, received.len));
    }
    BSLX_CoseSc_AadScope_clear(aad);
}

/** Check that an unknown critical label or a non-array declaration blocks use. */
static void critical(void)
{
    const unsigned char supported[] = {0xa1,2,0x82,1,4};
    const unsigned char unknown[] = {0xa1,2,0x81,0x19,0x01,0x23};
    const unsigned char wrong_type[] = {0xa1,2,1};
    const unsigned char absent[] = {0xa0};
    UsefulBufC inputs[] = {{supported,sizeof(supported)}, {unknown,sizeof(unknown)},
                           {wrong_type,sizeof(wrong_type)}, {absent,sizeof(absent)}};
    for (unsigned i = 0; i < 4; ++i)
    {
        BSLX_CoseMsg_Headers_t hdr;
        BSLX_CoseMsg_Headers_Init(&hdr);
        QCBORDecodeContext dec;
        QCBORDecode_Init(&dec, inputs[i], QCBOR_DECODE_MODE_MAP_AS_ARRAY);
        OK(BSLX_CoseMsg_Headers_Decode_Map(&dec, &hdr.phdr));
        assert(QCBORDecode_Finish(&dec) == QCBOR_SUCCESS);
        assert(BSLX_CoseMsg_Headers_CheckCrit(&hdr) == ((i == 1 || i == 2) ? BSL_ERR_DECODING : BSL_SUCCESS));
        BSLX_CoseMsg_Headers_Deinit(&hdr);
    }
}

/** A target bucket can remain after removal. Its live membership must be exact. */
static void membership(BSLB_AsbPtrSetMap_t map, uint64_t target, size_t count)
{
    BSLB_AsbPtrSet_t *set = BSLB_AsbPtrSetMap_get(map, target);
    assert((set ? BSLB_AsbPtrSet_size(*set) : 0) == count);
}

/** The in-memory index supports partial updates. Exercise removal of a shared target
 * while the remaining targets of each independent ASB stay searchable. */
static void targets(unsigned count, unsigned stride)
{
    BSL_BundleRefState_t cache;
    BSL_BundleRefState_Init(&cache);
    BSL_AbsSecBlockPtr_t *items[67];
    assert(count <= 67);
    for (unsigned i = 0; i < count; ++i)
    {
        items[i] = BSL_AbsSecBlockPtr_new();
        assert(items[i]);
        BSL_AbsSecBlock_t *obj = BSL_AbsSecBlockPtr_ref(items[i]);
        assert(BSL_AbsSecBlock_IsEmpty(obj));
        assert(BSL_AbsSecBlock_AddTarget(obj, 1));
        assert(BSL_AbsSecBlock_AddTarget(obj, 2 + i));
    }
    for (unsigned i = 0; i < count; ++i)
    {
        unsigned j = (i * stride) % count;
        BSL_BundleRefState_RepopulateTgts(cache.bib_tgts, items[j]);
        membership(cache.bib_tgts, 1, i + 1);
        membership(cache.bib_tgts, 2 + j, 1);
        membership(cache.bcb_tgts, 1, 0);
    }
    for (unsigned i = 0; i < count; ++i)
    {
        unsigned j = (i * 13) % count;
        BSL_AbsSecBlock_t *obj = BSL_AbsSecBlockPtr_ref(items[j]);
        BSL_AbsSecBlock_StripResults(obj, 1);
        assert(!BSL_AbsSecBlock_ContainsTarget(obj, 1) && BSL_AbsSecBlock_ContainsTarget(obj, 2 + j));
        for (unsigned retry = 0; retry < 2; ++retry)
        {
            BSL_BundleRefState_RepopulateTgts(cache.bib_tgts, items[j]);
            membership(cache.bib_tgts, 1, count - i - 1);
            membership(cache.bib_tgts, 2 + j, 1);
        }
        BSL_AbsSecBlock_StripResults(obj, 2 + j);
        BSL_BundleRefState_RepopulateTgts(cache.bib_tgts, items[j]);
        assert(BSL_AbsSecBlock_IsEmpty(obj));
        membership(cache.bib_tgts, 2 + j, 0);
        BSL_AbsSecBlockPtr_release(items[j]);
    }
    BSL_BundleRefState_Deinit(&cache);
}

/** Generate structural ASB data with multiple targets and context-specific label sets.
 * The integers stand for opaque context values. No cryptographic validation is inferred. */
static void dictionary(QCBOREncodeContext *enc, unsigned size, unsigned step)
{
    QCBOREncode_OpenArray(enc);
    for (unsigned i = 0; i < size; ++i)
    {
        unsigned n = (step*i) % size + 1;
        QCBOREncode_OpenArray(enc);
        QCBOREncode_AddInt64(enc,n);
        QCBOREncode_AddInt64(enc,n + 100);
        QCBOREncode_CloseArray(enc);
    }
    QCBOREncode_CloseArray(enc);
}

/** Construct the CBOR sequence independently of the native ASB encoder. */
static UsefulBufC sequence(UsefulBuf dest, unsigned width, unsigned step)
{
    QCBOREncodeContext ctx;
    QCBOREncode_Init(&ctx,dest);
    QCBOREncode_OpenArray(&ctx);
    QCBOREncode_AddInt64(&ctx,1);
    QCBOREncode_AddInt64(&ctx,3);
    QCBOREncode_CloseArray(&ctx);
    QCBOREncode_AddInt64(&ctx,1);
    QCBOREncode_AddInt64(&ctx,1);
    QCBOREncode_OpenArray(&ctx);
    QCBOREncode_AddInt64(&ctx,2);
    QCBOREncode_OpenArray(&ctx);
    QCBOREncode_AddInt64(&ctx,3);
    QCBOREncode_AddInt64(&ctx,0);
    QCBOREncode_CloseArray(&ctx);
    QCBOREncode_CloseArray(&ctx);
    dictionary(&ctx,width,step);
    QCBOREncode_OpenArray(&ctx);
    dictionary(&ctx,width,step);
    dictionary(&ctx,1,1);
    QCBOREncode_CloseArray(&ctx);
    UsefulBufC data;
    assert(QCBOREncode_Finish(&ctx,&data) == QCBOR_SUCCESS);
    return data;
}

/** Check exact deterministic encoding, target association and removal in the decoded object. */
static void round_trip(unsigned width, unsigned step)
{
    unsigned char a[8192],b[8192];
    UsefulBufC wire = sequence((UsefulBuf){a,sizeof(a)},width,step);
    UsefulBufC expected = sequence((UsefulBuf){b,sizeof(b)},width,1);
    BSL_Data_t view, encoded = BSL_DATA_INIT_NULL;
    BSL_Data_InitView(&view,wire.len,a);
    BSL_AbsSecBlock_t block;
    BSL_AbsSecBlock_Init(&block);
    OK(BSL_CBOR_Decode(&view,(BSL_CBOR_Decode_f)&BSL_AbsSecBlock_Decode,&block));
    assert(BSL_AbsSecBlock_IsConsistent(&block) && BSL_AbsSecBlock_ContainsTarget(&block,3));
    OK(BSL_CBOR_Encode_Twopass(&encoded,(BSL_CBOR_Encode_f)&BSL_AbsSecBlock_Encode,&block));
    assert(encoded.len==expected.len && !memcmp(encoded.ptr,expected.ptr,expected.len));
    BSL_Data_Deinit(&encoded);
    BSL_AbsSecBlock_StripResults(&block,1);
    assert(!BSL_AbsSecBlock_ContainsTarget(&block,1) && BSL_AbsSecBlock_ContainsTarget(&block,3));
    BSL_AbsSecBlock_Deinit(&block);
    BSL_Data_Deinit(&view);
}

/** Check both sides of every interval and reject a valid node on a different service. */
static void ranges(unsigned n, unsigned step)
{
    char text[4096] = "ipn:0.[";
    size_t used = strlen(text);
    for (unsigned i = 0; i < n; ++i)
    {
        unsigned lo = (step*i % n) * 4 + 1;
        int count = snprintf(text+used,sizeof(text)-used,"%s%u-%u",i?",":"",lo,lo+1);
        assert(count>0 && (size_t)count+6<sizeof(text)-used);
        used += (size_t)count;
    }
    strcpy(text+used,"].1");
    BSL_HostEIDPattern_t pattern;
    BSL_HostEIDPattern_Init(&pattern);
    OK(BSL_HostEIDPattern_DecodeFromText(&pattern,text));
    for (unsigned i=1; i<=4*n; ++i)
    {
        BSL_HostEID_t eid;
        BSL_HostEID_Init(&eid);
        snprintf(text,sizeof(text),"ipn:0.%u.1",i);
        OK(BSL_HostEID_DecodeFromText(&eid,text));
        assert(BSL_HostEIDPattern_IsMatch(&pattern,&eid) == ((i-1)%4<2));
        BSL_HostEID_Deinit(&eid);
    }
    BSL_HostEID_t eid;
    BSL_HostEID_Init(&eid);
    OK(BSL_HostEID_DecodeFromText(&eid,"ipn:0.1.2"));
    assert(!BSL_HostEIDPattern_IsMatch(&pattern,&eid));
    BSL_HostEID_Deinit(&eid);
    BSL_HostEIDPattern_Deinit(&pattern);
}

/** Construct a rule with a distinct correlation ID. The caller owns both outputs
 * until a successful registration or replacement transfers them to the provider. */
static void pair_for(BSLP_PolicyRule_t *rule, BSLP_PolicyPredicate_t *predicate,
                     unsigned id, BSL_PolicyLocation_e where, bool source)
{
    OK(BSLP_PolicyPredicate_InitFrom(predicate,where,"*:**","*:**","*:**"));
    OK(BSLP_PolicyRule_InitFrom(rule,id,"flight",1,
        source ? BSL_SECROLE_SOURCE : BSL_SECROLE_VERIFIER,
        BSL_SECBLOCKTYPE_BIB,BSL_BLOCK_TYPE_PAYLOAD,BSL_POLICYACTION_DROP_BUNDLE));
    OK(BSLP_PolicyRule_SetCorrelation(rule,id+1000));
}

/** Verify lookup after each removal with an independent bitmap, including duplicate
 * IDs and deletion of an absent rule. Destroy the provider with live entries. */
static void registry(unsigned step)
{
    BSLP_PolicyProvider_t *p = BSLP_PolicyProvider_New(23);
    assert(p);
    bool present[WIDTH] = {false};
    for (unsigned i=0; i<WIDTH; ++i)
    {
        unsigned index = (i*step)%WIDTH;
        BSLP_PolicyRule_t rule;
        BSLP_PolicyPredicate_t pred;
        pair_for(&rule,&pred,index+1,BSL_POLICYLOCATION_APPIN,false);
        OK(BSLP_PolicyProvider_AddRule(p,&rule,&pred));
        present[index] = true;
        assert(BSLP_PolicyProvider_RuleCount(p)==i+1);
        pair_for(&rule,&pred,index+1,BSL_POLICYLOCATION_CLOUT,true);
        assert(BSLP_PolicyProvider_AddRule(p,&rule,&pred)==BSL_ERR_POLICY_CONFIG);
        BSLP_PolicyRule_Deinit(&rule);
        BSLP_PolicyPredicate_Deinit(&pred);
    }
    for (unsigned i=0; i<WIDTH-1; ++i)
    {
        unsigned index = (i*53)%WIDTH;
        OK(BSLP_PolicyProvider_RemoveRuleById(p,index+1));
        assert(BSLP_PolicyProvider_RemoveRuleById(p,index+1)==BSL_ERR_POLICY_CONFIG);
        present[index] = false;
        assert(BSLP_PolicyProvider_RuleCount(p)==WIDTH-i-1);
        for (unsigned j=0; j<WIDTH; ++j)
        {
            const BSLP_PolicyRule_t *q = BSLP_PolicyProvider_GetRuleById(p,j+1);
            assert((q!=NULL)==present[j]);
            if (q)
                assert(q->role==BSL_SECROLE_VERIFIER && q->correlation_id==j+1001);
        }
    }
    BSLP_PolicyProvider_Destroy(p);
}

/** Query a real decoded bundle before and after changing a rule, first preserving
 * its direction, then switching to outbound and finally restoring fail-closed defaults. */
static void direction(BSL_BundleRef_t *bundle)
{
    BSLP_PolicyProvider_t *p = BSLP_PolicyProvider_New(24);
    assert(p);
    BSLP_PolicyProvider_SetNoRuleAction(p,BSL_POLICYLOCATION_APPIN,BSL_POLICYACTION_DROP_BUNDLE);
    BSLP_PolicyProvider_SetNoRuleAction(p,BSL_POLICYLOCATION_CLOUT,BSL_POLICYACTION_DROP_BUNDLE);
    for (unsigned phase=0; phase<4; ++phase)
    {
        if (phase==3)
            BSLP_PolicyProvider_ClearRules(p);
        else
        {
            BSLP_PolicyRule_t rule;
            BSLP_PolicyPredicate_t pred;
            pair_for(&rule,&pred,17,phase ? BSL_POLICYLOCATION_CLOUT : BSL_POLICYLOCATION_APPIN,phase!=0);
            if (phase==0)
                OK(BSLP_PolicyProvider_AddRule(p,&rule,&pred));
            else if (phase==1)
            {
                OK(BSLP_PolicyProvider_ReplaceRuleById(p,17,&rule,NULL));
                BSLP_PolicyPredicate_Deinit(&pred);
            }
            else
                OK(BSLP_PolicyProvider_ReplaceRuleById(p,17,&rule,&pred));
        }
        for (unsigned out=0; out<2; ++out)
        {
            BSL_SecurityActionSet_t set;
            BSL_SecurityActionSet_Init(&set);
            OK(BSLP_QueryPolicy(p,&set,bundle,out ? BSL_POLICYLOCATION_CLOUT : BSL_POLICYLOCATION_APPIN));
            bool match = phase<3 && out==(phase==2);
            assert(BSL_SecurityActionSet_CountOperations(&set)==(size_t)match);
            if (match)
            {
                const BSL_SecurityAction_t *action = BSL_SecurityActionSet_GetActionAtIndex(&set,0);
                const BSL_SecOper_t *op = BSL_SecurityAction_GetSecOperAtIndex(action,0);
                assert(BSL_SecOper_IsBIB(op) && BSL_SecOper_GetTargetBlockNum(op)==1);
                assert(BSL_SecOper_IsRoleSource(op)==(phase!=0));
                assert(BSL_SecOper_GetPolicyAction(op)==BSL_POLICYACTION_DROP_BUNDLE);
            }
            else
                assert(set.immediate==BSL_POLICYACTION_DROP_BUNDLE &&
                       set.immediate_reason==BSL_REASONCODE_MISSING_SECOP);
            BSL_SecurityActionSet_Deinit(&set);
        }
    }
    BSLP_PolicyProvider_Destroy(p);
}

/** A fresh process keeps host descriptors, registry state and counters case-local. */
int main(int argc, char **argv)
{
    assert(argc == 2 && strncmp(argv[1],"op_",3)==0);
    OK(BSL_HostDescriptors_Set(MockBPA_Agent_Descriptors(NULL)));
    mock_bpa_LogOpen();
    if (!strcmp(argv[1]+3, "critical"))
        critical();
    else if (!strcmp(argv[1]+3, "providers"))
    {
        providers(1);
        providers(WIDTH-1);
        providers(37);
    }
    else if (!strcmp(argv[1]+3, "parameters"))
    {
        operations(0,1);
        operations(1,1);
        operations(WIDTH,1);
        operations(WIDTH,WIDTH-1);
        operations(WIDTH,37);
    }
    else if (!strcmp(argv[1]+3, "headers") || !strcmp(argv[1]+3, "scopes"))
    {
        bool scope = !strcmp(argv[1]+3, "scopes");
        maps(scope,1);
        maps(scope,0);
        maps(scope,37);
    }
    else if (!strcmp(argv[1]+3, "registry"))
    {
        registry(1);
        registry(WIDTH-1);
        registry(37);
    }
    else if (!strcmp(argv[1]+3, "direction"))
    {
        BSL_TestContext_t test = {0};
        assert(setenv("BSL_TEST_LOCAL_IPN_EID", "ipn:2.1", 1) == 0);
        OK(BSL_TestContext_Init(&test));
        OK(BSL_TestUtils_LoadBundleFromCBOR(&test, RFC9173_TestVectors_AppendixA1.hex_bundle_bib));
        direction(&test.mock_bpa_ctr.bundle_ref);
        OK(BSL_TestContext_Deinit(&test));
    }
    else
    {
        const unsigned steps[] = {1,66,19};
        for (unsigned i=0; i<3; ++i)
        {
            if (!strcmp(argv[1]+3,"targets"))
                targets(67,steps[i]);
            else if (!strcmp(argv[1]+3,"blocks"))
                round_trip(67,steps[i]);
            else if (!strcmp(argv[1]+3,"ranges"))
                ranges(67,steps[i]);
            else
                abort();
        }
    }
    mock_bpa_LogClose();
    BSL_HostDescriptors_Clear();
    puts(argv[1]);
    return 0;
}
