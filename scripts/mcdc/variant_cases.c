/* SPDX-License-Identifier: Apache-2.0 */
/* Exercise production variants and policy evaluation through BSL, not inline
 * replicas of the private option maps. No operational keys or policies. */
#include "DefaultScUtils.h"
#include <bsl/BPSecLib_Private.h>
#include <bsl/mock_bpa/MockBPA.h>
#include <bsl/sample_pp/SamplePolicyProvider.h>
#include <bsl/sample_pp/PolicyParser.h>
#include <bsl/dynamic/SecurityActionSet.h>
#include <bsl/dynamic/Variant.h>
#include <bsl/cose_sc/CoseContext.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>

#ifdef NDEBUG
#error Active assertions required
#endif
#define OK(call) assert((call) == BSL_SUCCESS)

/** Fill a variant. The input bytes have static lifetime so a comparison is safe
 * even when testing moves between different storage representations. */
static void sample(BSL_Variant_t *value, unsigned kind)
{
    static uint8_t bytes[] = {0x82,0x00,0x0a};
    BSL_Data_t view;
    switch (kind)
    {
        case 0: BSL_Variant_SetInt64(value,INT64_MIN); break;
        case 1: BSL_Variant_SetInt64(value,INT64_MAX); break;
        case 2: BSL_Variant_SetTextstr(value,"label"); break;
        case 3: BSL_Variant_SetTextstr(value,NULL); break;
        case 4:
        case 5:
            BSL_Data_InitView(&view,kind==4 ? sizeof(bytes) : 0,bytes);
            BSL_Variant_SetBytestr(value,view);
            BSL_Data_Deinit(&view);
            break;
        case 6:
        case 7:
            BSL_Variant_SetRaw(value,bytes,kind==6 ? sizeof(bytes) : 0);
            break;
        default: abort();
    }
}

/** Require a deep copy and a single ownership transfer. Try every old/new
 * type pair, including equal bytes stored as different logical types. */
static void ownership(void)
{
    for (unsigned i=0; i<8; ++i)
    {
        for (unsigned j=0; j<8; ++j)
        {
            BSL_Variant_t from, to, copy;
            BSL_Variant_Init(&from);
            BSL_Variant_Init(&to);
            assert(!BSL_Variant_IsConsistent(&from));
            sample(&from,i);
            sample(&to,j);
            assert(BSL_Variant_Equal(&from,&to)==(i==j));
            assert(BSL_Variant_Equal(&from,&from));
            assert(!BSL_Variant_Equal(&from,NULL) && !BSL_Variant_Equal(NULL,&to));
            BSL_Variant_InitSet(&copy,&from);
            BSL_Variant_Set(&from,&from);
            BSL_Variant_Move(&from,&from);
            assert(BSL_Variant_Equal(&from,&copy));
            BSL_Variant_Move(&to,&from);
            assert(!BSL_Variant_IsConsistent(&from));
            BSL_Variant_Deinit(&from);
            assert(BSL_Variant_Equal(&to,&copy));
            sample(&to,(i+1)%8);
            assert(!BSL_Variant_Equal(&to,&copy));
            BSL_Variant_Set(&to,&copy);
            BSL_Variant_Deinit(&copy);
            BSL_Variant_Init(&from);
            sample(&from,i);
            assert(BSL_Variant_Equal(&to,&from));
            BSL_Variant_Deinit(&to);
            BSL_Variant_Deinit(&from);
        }
    }
}

/** A type query may omit its output pointer. A rejected conversion must
 * leave an unrelated caller's value untouched. */
static void types(void)
{
    BSL_Variant_t v;
    BSL_Variant_Init(&v);
    for (unsigned i=0; i<8; ++i)
    {
        sample(&v,i);
        assert(BSL_Variant_IsConsistent(&v));
        const char *text = NULL;
        int64_t number = 71;
        BSL_Data_t data;
        assert(BSL_Variant_GetAsInt64(&v,NULL)==(i<2 ? BSL_SUCCESS : BSL_ERR_NOT_FOUND));
        assert(BSL_Variant_GetAsTextstr(&v,NULL)==(i/2==1 ? BSL_SUCCESS : BSL_ERR_NOT_FOUND));
        assert(BSL_Variant_GetAsBytestr(&v,NULL)==(i/2==2 ? BSL_SUCCESS : BSL_ERR_NOT_FOUND));
        assert(BSL_Variant_GetAsRaw(&v,NULL)==(i/2==3 ? BSL_SUCCESS : BSL_ERR_NOT_FOUND));
        assert(BSL_Variant_GetAsInt64(&v,&number)==(i<2 ? BSL_SUCCESS : BSL_ERR_NOT_FOUND));
        assert(number==(i==0 ? INT64_MIN : i==1 ? INT64_MAX : 71));
        assert(BSL_Variant_GetAsTextstr(&v,&text)==(i/2==1 ? BSL_SUCCESS : BSL_ERR_NOT_FOUND));
        if (i/2==1)
            assert(text && !strcmp(text,i==2 ? "label" : ""));
        else
            assert(!text);
        if (i==4 || i==6)
        {
            OK(i==4 ? BSL_Variant_GetAsBytestr(&v,&data) : BSL_Variant_GetAsRaw(&v,&data));
            assert(data.len==3 && !memcmp(data.ptr,"\x82\x00\x0a",3));
            BSL_Data_Deinit(&data);
        }
    }
    BSL_Variant_Deinit(&v);
}

/** Distinguish lossless CBOR integer, byte-string and raw encodings. A value
 * outside the int64 representation must not silently become a smaller label. */
static void wire(void)
{
    static const uint8_t entries[][9] = {
        {0x00}, {0x20}, {0x38,0xff}, {0x40}, {0x43,0x00,0xff,0x01},
        {0x82,0x01,0x02}, {0xa1,0x02,0x03}, {0xf5},
        {0x1b,0x7f,0xff,0xff,0xff,0xff,0xff,0xff,0xff},
        {0x1b,0x80,0,0,0,0,0,0,0}
    };
    const size_t sizes[] = {1,1,2,1,4,3,3,1,9,9};
    for (unsigned i=0; i<sizeof(sizes)/sizeof(sizes[0]); ++i)
    {
        BSL_Variant_t value;
        BSL_Variant_Init(&value);
        QCBORDecodeContext dec;
        QCBORDecode_Init(&dec,(UsefulBufC){entries[i],sizes[i]},QCBOR_DECODE_MODE_NORMAL);
        int rc = BSL_Variant_Decode(&dec,&value);
        if (i==9)
            assert(rc==BSL_ERR_DECODING && !BSL_Variant_IsConsistent(&value));
        else
        {
            assert(rc==BSL_SUCCESS && QCBORDecode_Finish(&dec)==QCBOR_SUCCESS);
            assert(BSL_Variant_IsInt64(&value)==(i<=2 || i==8));
            assert(BSL_Variant_IsBytestr(&value)==(i==3 || i==4));
            assert(BSL_Variant_IsRaw(&value)==(i>=5 && i<=7));
            uint8_t out[32];
            QCBOREncodeContext enc;
            UsefulBufC actual;
            QCBOREncode_Init(&enc,(UsefulBuf){out,sizeof(out)});
            BSL_Variant_Encode(&enc,&value);
            assert(QCBOREncode_Finish(&enc,&actual)==QCBOR_SUCCESS);
            assert(actual.len==sizes[i] && !memcmp(actual.ptr,entries[i],sizes[i]));
        }
        BSL_Variant_Deinit(&value);
    }
}

/** Start a process-private policy fixture. Neither file names nor rules persist. */
static FILE *begin_policy(void)
{
    FILE *file = tmpfile();
    assert(file && fputs("{\"policyrule_set\":[",file)>=0);
    return file;
}

/** Append one rule, keeping ID, correlation, target and security selector independent. */
static void put_rule(FILE *file, bool comma, unsigned id, unsigned corr, unsigned target,
                     unsigned sc, const char *svc, const char *options)
{
    assert(fprintf(file,"%s{\"policyrule\":{\"filter\":{\"rule_id\":%u,"
                        "\"role\":\"s\",\"tgt\":%u,\"loc\":\"appin\",\"sc_id\":%u},"
                        "\"spec\":{\"svc\":\"%s\",\"sc_id\":%u,\"sc_parms\":%s},"
                        "\"policy_action_on_fail\":\"delete_bundle\",\"correlation\":%u}}",
                   comma ? "," : "",id,target,sc,svc,sc,options,corr)>0);
}

/** Check both the load status and number of rules retained by this incremental
 * parser. Failed loads are destroyed without ever evaluating a partial policy. */
static BSLP_PolicyProvider_t *finish(FILE *file, const char *tail, bool success, size_t count)
{
    assert(fprintf(file,"]%s}",tail)>0 && fflush(file)==0 && fseek(file,0,SEEK_SET)==0);
    BSLP_PolicyProvider_t *provider = BSLP_PolicyProvider_New(71);
    assert(provider);
    int rc = BSLP_PolicyParser_LoadFd(fileno(file),provider);
    assert(fclose(file)==0);
    assert(rc==(success ? BSL_SUCCESS : BSL_ERR_POLICY_CONFIG));
    assert(BSLP_PolicyProvider_RuleCount(provider)==count);
    if (!success)
    {
        BSLP_PolicyProvider_Destroy(provider);
        return NULL;
    }
    return provider;
}

/** Use sorted, reverse and interleaved IDs. A second rule with a matching
 * correlation must agree independently on security context and block type. */
static void correlations(void)
{
    const unsigned steps[] = {1,256,73};
    for (unsigned order=0; order<3; ++order)
    {
        FILE *file = begin_policy();
        for (unsigned i=0; i<257; ++i)
            put_rule(file,i!=0,i+1,(steps[order]*i)%257+1,1,1,"bib","{}");
        for (unsigned i=0; i<257; ++i)
            put_rule(file,true,i+258,257-i,2,1,"bib-integrity","{}");
        BSLP_PolicyProvider_t *p = finish(file,"",true,514);
        for (unsigned i=0; i<514; ++i)
        {
            const BSLP_PolicyRule_t *rule = BSLP_PolicyProvider_GetRuleById(p,i+1);
            unsigned expected = i<257 ? (steps[order]*i)%257+1 : 514-i;
            assert(rule && rule->correlation_id==expected);
            assert(rule->target_block_type==(i<257 ? 1 : 2));
        }
        BSLP_PolicyProvider_Destroy(p);
    }
    for (unsigned mask=0; mask<4; ++mask)
    {
        FILE *file = begin_policy();
        put_rule(file,false,1,9,1,3,"bib","{}");
        put_rule(file,true,2,9,2,(mask&1)?1:3,(mask&2)?"bcb":"bib","{}");
        BSLP_PolicyProvider_t *p = finish(file,"",mask==0,mask ? 1 : 2);
        if (p)
            BSLP_PolicyProvider_Destroy(p);
    }
}

/** Obtain the sole operation for the decoded bundle. The returned pointer
 * belongs to the action set and remains valid after destroying the provider. */
static const BSL_SecOper_t *evaluate(BSL_BundleRef_t *bundle, BSLP_PolicyProvider_t *p,
                                    BSL_SecurityActionSet_t *set)
{
    BSL_SecurityActionSet_Init(set);
    OK(BSLP_QueryPolicy(p,set,bundle,BSL_POLICYLOCATION_APPIN));
    BSLP_PolicyProvider_Destroy(p);
    assert(BSL_SecurityActionSet_CountOperations(set)==1);
    const BSL_SecurityAction_t *action = BSL_SecurityActionSet_GetActionAtIndex(set,0);
    const BSL_SecOper_t *op = BSL_SecurityAction_GetSecOperAtIndex(action,0);
    assert(BSL_SecOper_IsRoleSource(op) && BSL_SecOper_GetTargetBlockNum(op)==1);
    assert(BSL_SecOper_GetPolicyAction(op)==BSL_POLICYACTION_DROP_BUNDLE);
    return op;
}

/** Check an operation's copied numerical option using a signed comparison. */
static void number_option(const BSL_SecOper_t *op, int id, int64_t expected)
{
    int64_t got;
    const BSL_Variant_t *v = BSL_SecOper_FindOption(op,id);
    assert(v);
    OK(BSL_Variant_GetAsInt64(v,&got));
    assert(got==expected);
}

/** Require the copied bytes to retain leading zeroes. Never use fixture
 * identifiers as actual key material. */
static void bytes_option(const BSL_SecOper_t *op, int id, const char *bytes, size_t size)
{
    BSL_Data_t value;
    const BSL_Variant_t *v = BSL_SecOper_FindOption(op,id);
    assert(v);
    OK(BSL_Variant_GetAsBytestr(v,&value));
    assert(value.len==size && !memcmp(value.ptr,bytes,size));
    BSL_Data_Deinit(&value);
}

/** Select all supported COSE option kinds, then repeat with each option removed
 * by a JSON null. Require all eight unrelated options to survive the update. */
static void options(BSL_BundleRef_t *bundle)
{
    static const char *names[] = {"key_id","target_alg","iv_base","iv_counter_offset","salt_length",
                                 "salt_base","salt_counter_offset","sign_deterministic","aad_scope"};
    static const char *values[] = {"\"0001\"","-7","\"2021\"","\"23\"","16","\"0002\"",
                                  "19","true","{\"0\":1,\"-1\":1}"};
    static const int ids[] = {
        BSLX_COSESC_OPTION_KEY_ID,BSLX_COSESC_OPTION_TGT_ALG,BSLX_COSESC_OPTION_IV_BASE,
        BSLX_COSESC_OPTION_IV_COUNTER_OFFSET,BSLX_COSESC_OPTION_SALT_LENGTH,
        BSLX_COSESC_OPTION_SALT_BASE,BSLX_COSESC_OPTION_SALT_COUNTER_OFFSET,
        BSLX_COSESC_OPTION_SIGN_DETERMINISTIC,BSLX_COSESC_OPTION_AAD_SCOPE
    };
    for (unsigned omit=0; omit<=9; ++omit)
    {
        char text[2048] = "[";
        for (unsigned i=0; i<10; ++i)
        {
            if (i==9 && omit==9)
                break;
            size_t used = strlen(text);
            int n = snprintf(text+used,sizeof(text)-used,"%s{\"id\":\"%s\",\"value\":%s}",
                             i ? "," : "",names[i==9 ? omit : i],i==9 ? "null" : values[i]);
            assert(n>0 && (size_t)n+2<sizeof(text)-used);
        }
        strcat(text,"]");
        FILE *file = begin_policy();
        put_rule(file,false,1,3,1,3,"bib",text);
        BSL_SecurityActionSet_t set;
        const BSL_SecOper_t *op = evaluate(bundle,finish(file,"",true,1),&set);
        assert(BSL_SecOper_CountOptions(op)==(omit==9 ? 9 : 8));
        for (unsigned i=0; i<9; ++i)
            assert((BSL_SecOper_FindOption(op,ids[i])!=NULL)==(i!=omit));
        if (omit!=0) bytes_option(op,ids[0],"\x00\x01",2);
        if (omit!=1) number_option(op,ids[1],-7);
        if (omit!=2) bytes_option(op,ids[2],"\x20\x21",2);
        if (omit!=3) number_option(op,ids[3],23);
        if (omit!=4) number_option(op,ids[4],16);
        if (omit!=5) bytes_option(op,ids[5],"\x00\x02",2);
        if (omit!=6) number_option(op,ids[6],19);
        if (omit!=7) number_option(op,ids[7],1);
        BSL_SecurityActionSet_Deinit(&set);
    }
}

/** Require a later definition of the same rule ID to replace the whole
 * action. In particular, do not inherit a removed key label or an old IV. */
static void replacement(BSL_BundleRef_t *bundle)
{
    for (unsigned i=0; i<3; ++i)
    {
        FILE *file = begin_policy();
        put_rule(file,false,7,9,1,3,"bcb","{\"iv_base\":\"00010203\",\"key_name\":\"obsolete\"}");
        const char *flags[] = {"false","\"0\"","1"};
        char text[160];
        int n = snprintf(text,sizeof(text),"{\"key_name\":\"new\",\"sign_deterministic\":%s}",flags[i]);
        assert(n>0 && (size_t)n<sizeof(text));
        put_rule(file,true,7,11,1,3,"bib",text);
        BSL_SecurityActionSet_t set;
        const BSL_SecOper_t *op = evaluate(bundle,finish(file,"",true,1),&set);
        assert(BSL_SecOper_IsBIB(op) && BSL_SecOper_CountOptions(op)==2);
        assert(!BSL_SecOper_FindOption(op,BSLX_COSESC_OPTION_IV_BASE));
        bytes_option(op,BSLX_COSESC_OPTION_KEY_ID,"new",3);
        number_option(op,BSLX_COSESC_OPTION_SIGN_DETERMINISTIC,i==2);
        BSL_SecurityActionSet_Deinit(&set);
    }
}

/** Require invalid option values to fail before a rule becomes selectable. */
static void rejection(void)
{
    const char *bad[] = {
        "{\"key_name\":3}", "{\"key_id\":true}", "{\"target_alg\":[]}",
        "{\"iv_base\":[]}", "{\"iv_counter_offset\":false}", "{\"salt_base\":true}",
        "{\"salt_length\":{}}", "{\"salt_counter_offset\":[]}", "{\"sign_deterministic\":{}}",
        "{\"aad_scope\":{}}", "{\"unknown\":3}"
    };
    for (size_t k=0; k<sizeof(bad)/sizeof(bad[0]); ++k)
    {
        FILE *file = begin_policy();
        put_rule(file,false,1,1,1,3,"bib",bad[k]);
        assert(!finish(file,"",false,0));
    }
}

/** Verify that the selected no-match action follows location. Event metadata
 * is loaded alongside the policy without manufacturing a security operation. */
static void fallback(BSL_BundleRef_t *bundle)
{
    const char *events[] = {"{}", "{\"es_ref\":\"e1\",\"events\":[]}",
        "{\"es_ref\":\"e2\",\"events\":[{\"event_id\":\"missing\",\"actions\":[\"log\",\"report\"]}]}"};
    for (unsigned i=0; i<3; ++i)
    {
        FILE *file = begin_policy();
        char text[512];
        int n = snprintf(text,sizeof(text),",\"policy_action_no_rules\":{\"appin\":\"delete_bundle\","
                         "\"clout\":\"nothing\"},\"event_set\":%s",events[i]);
        assert(n>0 && (size_t)n<sizeof(text));
        BSLP_PolicyProvider_t *p = finish(file,text,true,0);
        for (unsigned loc=0; loc<2; ++loc)
        {
            BSL_SecurityActionSet_t set;
            BSL_SecurityActionSet_Init(&set);
            OK(BSLP_QueryPolicy(p,&set,bundle,loc ? BSL_POLICYLOCATION_CLOUT : BSL_POLICYLOCATION_APPIN));
            assert(!BSL_SecurityActionSet_CountOperations(&set));
            assert(set.immediate==(loc ? BSL_POLICYACTION_NOTHING : BSL_POLICYACTION_DROP_BUNDLE));
            if (!loc)
                assert(set.immediate_reason==BSL_REASONCODE_MISSING_SECOP);
            BSL_SecurityActionSet_Deinit(&set);
        }
        BSLP_PolicyProvider_Destroy(p);
    }
}

/** Keep the host, allocation counters and input bundle private to each group. */
int main(int argc, char **argv)
{
    assert(argc==2);
    BSL_TestContext_t test = {0};
    OK(BSL_HostDescriptors_Set(MockBPA_Agent_Descriptors(NULL)));
    mock_bpa_LogOpen();
    assert(setenv("BSL_TEST_LOCAL_IPN_EID","ipn:2.1",1)==0);
    OK(BSL_TestContext_Init(&test));
    OK(BSL_TestUtils_LoadBundleFromCBOR(&test,RFC9173_TestVectors_AppendixA1.hex_bundle_bib));
    BSL_BundleRef_t *bundle = &test.mock_bpa_ctr.bundle_ref;
    if (!strcmp(argv[1],"variant_ownership")) ownership();
    else if (!strcmp(argv[1],"variant_types")) types();
    else if (!strcmp(argv[1],"variant_wire")) wire();
    else if (!strcmp(argv[1],"policy_correlation")) correlations();
    else if (!strcmp(argv[1],"policy_options")) options(bundle);
    else if (!strcmp(argv[1],"policy_replacement")) replacement(bundle);
    else if (!strcmp(argv[1],"policy_rejection")) rejection();
    else if (!strcmp(argv[1],"policy_fallback")) fallback(bundle);
    else abort();
    OK(BSL_TestContext_Deinit(&test));
    mock_bpa_LogClose();
    BSL_HostDescriptors_Clear();
    puts(argv[1]);
    return 0;
}
