/* SPDX-License-Identifier: Apache-2.0 */
/* Native BSL tests. All handles, stores and synthetic keys belong to this invocation. */
#include "DefaultScUtils.h"
#include <bsl/BPSecLib_Private.h>
#include <bsl/crypto/CryptoInterface.h>
#include <bsl/crypto/KeyParam.h>
#include <bsl/crypto/KeyLoader.h>
#include <unistd.h>
#include <bsl/mock_bpa/MockBPA.h>
#include <bsl/sample_pp/SamplePolicyProvider.h>
#include <bsl/dynamic/SecurityActionSet.h>
#include <openssl/core_names.h>
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef NDEBUG
#error Test assertions must be active
#endif
#define OK(expr) assert((expr) == BSL_SUCCESS)

/** Select the RFC 9173 fixture independently by location, source and destination. */
static void predicates(BSL_BundleRef_t *bundle)
{
    /* The provider takes source, security source and destination in that order. */
    for (unsigned bad = 0; bad < 3; ++bad)
    {
        BSLP_PolicyPredicate_t rejected;
        assert(BSLP_PolicyPredicate_InitFrom(&rejected, BSL_POLICYLOCATION_APPIN,
            bad == 0 ? "ipn:bad" : "*:**", bad == 1 ? "ipn:bad" : "*:**",
            bad == 2 ? "ipn:bad" : "*:**") == BSL_ERR_HOST_CALLBACK_FAILED);
        BSLP_PolicyPredicate_Deinit(&rejected);
    }
    for (unsigned bits = 0; bits < 8; ++bits)
    {
        BSLP_PolicyPredicate_t predicate;
        OK(BSLP_PolicyPredicate_InitFrom(&predicate, BSL_POLICYLOCATION_APPIN,
            bits & 1 ? "ipn:0.999.1" : "*:**", "*:**", bits & 2 ? "ipn:0.999.2" : "*:**"));
        BSLP_PolicyRule_t rule;
        OK(BSLP_PolicyRule_InitFrom(&rule, 42, NULL, 1, BSL_SECROLE_VERIFIER,
                                   BSL_SECBLOCKTYPE_BIB, BSL_BLOCK_TYPE_PAYLOAD,
                                   BSL_POLICYACTION_DROP_BUNDLE));
        assert(BSLP_PolicyRule_SetCorrelation(&rule, 0) == BSL_ERR_PROPERTY_CHECK_FAILED);
        OK(BSLP_PolicyRule_SetCorrelation(&rule, 73));
        BSL_Variant_SetInt64(BSLP_PolicyRule_AddOption(&rule, 1), 5);
        BSL_SecOper_t op;
        BSL_SecOper_Init(&op);
        int rc = BSLP_PolicyRule_EvaluateAsSecOper(&rule, &predicate, &op, bundle,
                     bits & 4 ? BSL_POLICYLOCATION_CLOUT : BSL_POLICYLOCATION_APPIN);
        assert((rc == BSL_SUCCESS) == (bits == 0));
        if (!bits)
        {
            assert(op.correlation_id == 73 && op.target_block_num == 1);
            assert(BSL_SecOper_IsBIB(&op) && BSL_SecOper_CountOptions(&op) == 1);
        }
        BSL_SecOper_Deinit(&op);
        BSLP_PolicyRule_Deinit(&rule);
        BSLP_PolicyPredicate_Deinit(&predicate);
    }
}

/** Install one matching rule. The provider takes ownership on successful insertion. */
static void add_rule(BSLP_PolicyProvider_t *p, int id, bool bib, bool source, uint64_t block)
{
    BSLP_PolicyRule_t rule;
    BSLP_PolicyPredicate_t match;
    OK(BSLP_PolicyPredicate_InitFrom(&match, BSL_POLICYLOCATION_APPIN, "*:**", "*:**", "*:**"));
    OK(BSLP_PolicyRule_InitFrom(&rule, id, "native", bib ? 1 : 2,
                  source ? BSL_SECROLE_SOURCE : BSL_SECROLE_VERIFIER,
                  bib ? BSL_SECBLOCKTYPE_BIB : BSL_SECBLOCKTYPE_BCB,
                  block, BSL_POLICYACTION_DROP_BUNDLE));
    OK(BSLP_PolicyProvider_AddRule(p, &rule, &match));
}

/** Require a rejected BIB/BCB verifier conflict to return no partial action set.
 * Check both insertion orders and distinguish separate targets and source roles. */
static void actions(BSL_BundleRef_t *bundle)
{
    for (unsigned bits = 0; bits < 16; ++bits)
    {
        BSLP_PolicyProvider_t *p = BSLP_PolicyProvider_New(11);
        assert(p);
        add_rule(p, bits & 1 ? 2 : 1, true, bits & 2, bits & 4 ? BSL_BLOCK_TYPE_PRIMARY : BSL_BLOCK_TYPE_PAYLOAD);
        add_rule(p, bits & 1 ? 1 : 2, false, bits & 8, BSL_BLOCK_TYPE_PAYLOAD);
        BSL_SecurityActionSet_t result;
        BSL_SecurityActionSet_Init(&result);
        bool conflict = (bits & 14) == 0;
        int rc = BSLP_QueryPolicy(p, &result, bundle, BSL_POLICYLOCATION_APPIN);
        assert(rc == (conflict ? BSL_ERR_POLICY_QUERY : BSL_SUCCESS));
        assert(BSL_SecurityActionSet_CountOperations(&result) == (conflict ? 0 : 2));
        BSL_SecurityActionSet_Deinit(&result);
        BSLP_PolicyProvider_Destroy(p);
    }
}

/** Verify the default action for an unmatched location before, during and after a drop rule. */
static void defaults(BSL_BundleRef_t *bundle)
{
    BSLP_PolicyProvider_t *p = BSLP_PolicyProvider_New(12);
    assert(p);
    add_rule(p, 11, true, false, BSL_BLOCK_TYPE_PAYLOAD);
    for (unsigned i = 0; i < 3; ++i)
    {
        BSL_PolicyAction_e action = i == 1 ? BSL_POLICYACTION_DROP_BUNDLE : BSL_POLICYACTION_NOTHING;
        if (i)
            BSLP_PolicyProvider_SetNoRuleAction(p, BSL_POLICYLOCATION_CLOUT, action);
        BSL_SecurityActionSet_t set;
        BSL_SecurityActionSet_Init(&set);
        OK(BSLP_QueryPolicy(p, &set, bundle, BSL_POLICYLOCATION_CLOUT));
        assert(BSL_SecurityActionSet_CountOperations(&set) == 0 && set.immediate == action);
        if (i == 1)
            assert(set.immediate_reason == BSL_REASONCODE_MISSING_SECOP);
        BSL_SecurityActionSet_Deinit(&set);
    }
    BSLP_PolicyRule_t other;
    OK(BSLP_PolicyRule_InitFrom(&other, 42, NULL, 1, BSL_SECROLE_VERIFIER,
                               BSL_SECBLOCKTYPE_BIB, BSL_BLOCK_TYPE_PAYLOAD, BSL_POLICYACTION_DROP_BUNDLE));
    assert(BSLP_PolicyProvider_ReplaceRuleById(p, 11, &other, NULL) == BSL_ERR_ARG_INVALID);
    assert(BSLP_PolicyProvider_ReplaceRuleById(p, 42, &other, NULL) == BSL_ERR_POLICY_CONFIG);
    assert(BSLP_PolicyProvider_RuleCount(p) == 1 && BSLP_PolicyProvider_GetRuleById(p, 11));
    BSLP_PolicyRule_Deinit(&other);
    BSLP_PolicyProvider_Destroy(p);
}

/** Import an ephemeral test key. Callers release the returned reference. */
static BSL_Crypto_KeyHandle_t fresh(size_t n)
{
    unsigned char bytes[64];
    assert(n && n <= sizeof(bytes) && RAND_bytes(bytes, (int)n) == 1);
    BSL_Crypto_KeyHandle_t key = NULL;
    OK(BSL_Crypto_LoadKey(bytes, n, &key));
    OPENSSL_cleanse(bytes, sizeof(bytes));
    return key;
}

/** Verify authentication with sequence AAD and a short final data read.
 * A failed authentication is never allowed to publish provisional plaintext. */
static void gcm(BSL_Crypto_AESVariant_e variant, size_t bytes)
{
    BSL_Crypto_KeyHandle_t key = fresh(bytes);
    BSL_Data_t iv = BSL_DATA_INIT_NULL, tag = BSL_DATA_INIT_NULL;
    OK(BSL_Data_InitBuffer(&iv, 12));
    OK(BSL_Crypto_GenIV(&iv));
    unsigned char plain[257] = {1,2,3}, aad[13] = {9,8,7};
    unsigned char *cipher = NULL;
    for (int step = 0; step < 4; ++step)
    {
        BSL_Cipher_t ctx;
        OK(BSL_Cipher_Init(&ctx, step ? BSL_CRYPTO_DECRYPT : BSL_CRYPTO_ENCRYPT, variant, &iv, key));
        if (step == 3)
            aad[0] ^= 1;
        BSL_SeqReader_t *header = BSL_TestUtils_FlatReader(aad, sizeof(aad));
        assert(header);
        OK(BSL_Cipher_AddAadSeq(&ctx, header));
        BSL_SeqReader_Destroy(header);
        unsigned char *out = NULL;
        size_t size = 0;
        BSL_SeqWriter_t *writer = step < 2 ? BSL_TestUtils_FlatWriter((void **)&out, &size) : NULL;
        BSL_SeqReader_t *reader = BSL_TestUtils_FlatReader(step ? cipher : plain, sizeof(plain));
        assert(reader && (writer || step >= 2));
        OK(BSL_Cipher_AddSeq(&ctx, reader, writer, sizeof(plain)+1));
        BSL_SeqReader_Destroy(reader);
        if (step)
        {
            if (step == 2)
                tag.ptr[0] ^= 1;
            OK(BSL_Cipher_SetTag(&ctx, &tag));
            if (step == 2)
                tag.ptr[0] ^= 1;
        }
        int rc = BSL_Cipher_FinalizeSeq(&ctx, writer);
        assert(rc == (step >= 2 ? BSL_ERR_FAILURE : BSL_SUCCESS));
        if (writer)
        {
            BSL_SeqWriter_Destroy(writer, true);
            assert(size == sizeof(plain));
        }
        if (step == 0)
        {
            OK(BSL_Cipher_GetTag(&ctx, &tag));
            assert(tag.len == 16 && BSL_Cipher_TagLen(&ctx) == tag.len);
            cipher = out;
        }
        else if (step == 1)
        {
            assert(BSL_Crypto_Compare(plain, sizeof(plain), out, size));
            BSL_free(out);
        }
        BSL_Cipher_Deinit(&ctx);
    }
    BSL_free(cipher);
    BSL_Data_Deinit(&iv);
    BSL_Data_Deinit(&tag);
    BSL_Crypto_ReleaseKeyHandle(key);
}

/** Exercise all HMAC digest sizes using a sequence and a single buffer over the same bytes. */
static void macs(void)
{
    BSL_Crypto_KeyHandle_t key = fresh(32);
    const BSL_Crypto_SHAVariant_e sha[] = {BSL_CRYPTO_SHA_256, BSL_CRYPTO_SHA_384, BSL_CRYPTO_SHA_512};
    unsigned char body[513] = {0, 1, 2, 3};
    for (unsigned i = 0; i < 3; ++i)
    {
        BSL_AuthCtx_t a, b;
        BSL_Data_t left = BSL_DATA_INIT_NULL, right = BSL_DATA_INIT_NULL;
        OK(BSL_AuthCtx_Init(&a, key, sha[i]));
        OK(BSL_AuthCtx_Init(&b, key, sha[i]));
        BSL_SeqReader_t *reader = BSL_TestUtils_FlatReader(body, sizeof(body));
        assert(reader);
        OK(BSL_AuthCtx_DigestSeq(&a, reader));
        BSL_SeqReader_Destroy(reader);
        OK(BSL_AuthCtx_DigestBuffer(&b, body, sizeof(body)));
        OK(BSL_AuthCtx_Finalize(&a, &left));
        OK(BSL_AuthCtx_Finalize(&b, &right));
        assert(left.len == 32 + 16*i && BSL_Crypto_Compare(left.ptr, left.len, right.ptr, right.len));
        assert(!BSL_Crypto_Compare(left.ptr, left.len, right.ptr, right.len-1));
        assert(!BSL_Crypto_Compare(NULL, left.len, right.ptr, right.len));
        assert(!BSL_Crypto_Compare(left.ptr, left.len, NULL, right.len));
        BSL_AuthCtx_Deinit(&a);
        BSL_AuthCtx_Deinit(&b);
        BSL_Data_Deinit(&left);
        BSL_Data_Deinit(&right);
    }
    BSL_AuthCtx_t ctx;
    assert(BSL_AuthCtx_Init(&ctx, key, (BSL_Crypto_SHAVariant_e)99) == BSL_ERR_SECURITY_CONTEXT_CRYPTO_FAILED);
    BSL_Crypto_ReleaseKeyHandle(key);
}

/** Check HKDF and key-wrap handling without publishing key material. */
static void key_operations(void)
{
    BSL_Crypto_KeyHandle_t key = fresh(32), derived = NULL;
    BSL_Data_t salt = BSL_DATA_INIT_NULL, info = BSL_DATA_INIT_VIEW_CSTR("qualification");
    assert(BSL_Crypto_KDF(key, (BSL_Crypto_KDFVariant_t)99, &salt, &info, 32, &derived)
           == BSL_ERR_SECURITY_CONTEXT_CRYPTO_FAILED && !derived);
    assert(BSL_Crypto_KDF(key, BSL_CRYPTO_KDF_HKDF_SHA_256, &salt, &info, 0, &derived) != BSL_SUCCESS && !derived);
    for (int i = 0; i < 2; ++i)
    {
        OK(BSL_Crypto_KDF(key, i ? BSL_CRYPTO_KDF_HKDF_SHA_512 : BSL_CRYPTO_KDF_HKDF_SHA_256,
                          &salt, &info, 32, &derived));
        BSL_Data_t wrapped = BSL_DATA_INIT_NULL;
        OK(BSL_Crypto_WrapKey(key, derived, &wrapped));
        assert(wrapped.len == 40);
        BSL_Crypto_KeyHandle_t recovered = NULL;
        OK(BSL_Crypto_UnwrapKey(key, &wrapped, &recovered));
        assert(recovered);
        BSL_Crypto_ReleaseKeyHandle(recovered);
        recovered = NULL;
        wrapped.ptr[0] ^= 1;
        assert(BSL_Crypto_UnwrapKey(key, &wrapped, &recovered) != BSL_SUCCESS && !recovered);
        BSL_Data_Deinit(&wrapped);
        BSL_Crypto_ReleaseKeyHandle(derived);
        derived = NULL;
    }
    BSL_Data_t iv = BSL_DATA_INIT_NULL;
    OK(BSL_Data_InitBuffer(&iv, 12));
    OK(BSL_Crypto_GenIV(&iv));
    BSL_Cipher_t cipher;
    assert(BSL_Cipher_Init(&cipher, BSL_CRYPTO_ENCRYPT, BSL_CRYPTO_AES_128, &iv, key) == BSL_ERR_FAILURE);
    BSL_Cipher_Deinit(&cipher);
    BSL_Data_Deinit(&iv);
    BSL_Crypto_ReleaseKeyHandle(key);
}

/** Populate the public coordinates on both handles and the private scalar on the signer only. */
static BSL_Crypto_KeyHandle_t ec_handle(EVP_PKEY *generated, int curve, size_t width, bool sign)
{
    BSL_Crypto_KeyHandle_t k = fresh(32);
    BSL_Variant_SetInt64(MockBPA_KeyStore_SetKeyParameter(k, BSL_CRYPTO_KEYPARAM_KTY),
                         BSL_CRYPTO_KEYPARAM_TYPE_EC2);
    BSL_Variant_SetInt64(MockBPA_KeyStore_SetKeyParameter(k, BSL_CRYPTO_KEYPARAM_EC2_CRV), curve);
    const char *names[] = {OSSL_PKEY_PARAM_EC_PUB_X, OSSL_PKEY_PARAM_EC_PUB_Y, OSSL_PKEY_PARAM_PRIV_KEY};
    const int attrs[] = {BSL_CRYPTO_KEYPARAM_EC2_X, BSL_CRYPTO_KEYPARAM_EC2_Y, BSL_CRYPTO_KEYPARAM_EC2_D};
    for (int i = 0; i < (sign ? 3 : 2); ++i)
    {
        BIGNUM *value = NULL;
        unsigned char data[66];
        assert(width <= sizeof(data) && EVP_PKEY_get_bn_param(generated, names[i], &value) == 1);
        assert(BN_bn2binpad(value, data, (int)width) == (int)width);
        BSL_Data_t bytes = BSL_DATA_INIT_VIEW(data, width);
        BSL_Variant_SetBytestr(MockBPA_KeyStore_SetKeyParameter(k, attrs[i]), bytes);
        OPENSSL_cleanse(data, sizeof(data));
        BN_clear_free(value);
    }
    return k;
}

/** Round-trip a sequential ECDSA signature and require rejection of a different message. */
static void signature(const char *group, int curve, size_t width, BSL_Crypto_SignVariant_t variant)
{
    EVP_PKEY *generated = EVP_PKEY_Q_keygen(NULL, NULL, "EC", group);
    assert(generated);
    BSL_Crypto_KeyHandle_t private_key = ec_handle(generated, curve, width, true);
    BSL_Crypto_KeyHandle_t public_key = ec_handle(generated, curve, width, false);
    EVP_PKEY_free(generated);
    BSL_SigCtx_t ctx;
    unsigned char body[257] = {7,8,9};
    BSL_Data_t sig = BSL_DATA_INIT_NULL;
    OK(BSL_SigCtxSign_Init(&ctx, private_key, variant, false));
    BSL_SeqReader_t *reader = BSL_TestUtils_FlatReader(body, sizeof(body));
    assert(reader);
    OK(BSL_SigCtxSign_DigestSeq(&ctx, reader));
    BSL_SeqReader_Destroy(reader);
    OK(BSL_SigCtxSign_Finalize(&ctx, &sig));
    assert(sig.len == width*2);
    BSL_SigCtxSign_Deinit(&ctx);
    for (int i = 0; i < 2; ++i)
    {
        OK(BSL_SigCtxVerify_Init(&ctx, public_key, variant));
        if (!i)
        {
            reader = BSL_TestUtils_FlatReader(body, sizeof(body));
            assert(reader);
            OK(BSL_SigCtxVerify_DigestSeq(&ctx, reader));
            BSL_SeqReader_Destroy(reader);
        }
        else
        {
            body[1] ^= 1;
            OK(BSL_SigCtxVerify_DigestBuffer(&ctx, body, sizeof(body)));
        }
        int rc = BSL_SigCtxVerify_Finalize(&ctx, &sig);
        assert(rc == (i ? BSL_ERR_SECURITY_CONTEXT_FAILED : BSL_SUCCESS));
        BSL_SigCtxVerify_Deinit(&ctx);
    }
    BSL_Data_Deinit(&sig);
    BSL_Crypto_ReleaseKeyHandle(private_key);
    BSL_Crypto_ReleaseKeyHandle(public_key);
}

/** Load an isolated test file and remove it before checking registry state.
 * All bytes in these fixtures are public test counters, never operational keys. */
static int load_fixture(const char *ext, const void *data, size_t length)
{
    char directory[] = "/tmp/bsl-qualification-XXXXXX", path[128];
    assert(mkdtemp(directory));
    int count = snprintf(path, sizeof(path), "%s/test.%s", directory, ext);
    assert(count > 0 && (size_t)count < sizeof(path));
    assert(BSL_Crypto_KeyLoader_LoadFile(path) == BSL_ERR_DECODING);
    FILE *f = fopen(path, "wb");
    assert(f && fwrite(data, 1, length, f) == length && fclose(f) == 0);
    int rc = BSL_Crypto_KeyLoader_LoadFile(path);
    assert(unlink(path) == 0 && rmdir(directory) == 0);
    return rc;
}

/** Confirm that the registered bytes produce the same tag as an independent EVP call. */
static void check_import(const char *id)
{
    BSL_Data_t kid = BSL_DATA_INIT_VIEW_CSTR(id), mac = BSL_DATA_INIT_NULL;
    BSL_Crypto_KeyHandle_t key = NULL;
    OK(BSL_Crypto_GetRegistryKey(&kid, &key));
    BSL_AuthCtx_t ctx;
    OK(BSL_AuthCtx_Init(&ctx, key, BSL_CRYPTO_SHA_256));
    const unsigned char input[] = {1, 9, 2, 7, 3, 0};
    OK(BSL_AuthCtx_DigestBuffer(&ctx, input, sizeof(input)));
    OK(BSL_AuthCtx_Finalize(&ctx, &mac));
    unsigned char counter[24], expected[32];
    for (unsigned i = 0; i < sizeof(counter); ++i)
        counter[i] = (unsigned char)i;
    size_t length = 0;
    assert(EVP_Q_mac(NULL, "HMAC", NULL, "SHA256", NULL, counter, sizeof(counter),
                     input, sizeof(input), expected, sizeof(expected), &length) == expected);
    assert(length == 32 && BSL_Crypto_Compare(expected, length, mac.ptr, mac.len));
    BSL_AuthCtx_Deinit(&ctx);
    BSL_Data_Deinit(&mac);
    BSL_Crypto_ReleaseKeyHandle(key);
}

/** Distinguish invalid documents from entries that the JWK reader skips.
 * Require valid registration and independent cryptographic confirmation. */
static void jwk_import(void)
{
    const char *invalid[] = {"{", "{}", "{\"keys\":{}}"};
    for (size_t i = 0; i < 3; ++i)
        assert(load_fixture("json", invalid[i], strlen(invalid[i])) != BSL_SUCCESS);
    assert(load_fixture("txt", "{}", 2) == BSL_ERR_ARG_INVALID);
    const char data[] = "{\"keys\":[null,{}, {\"kty\":\"EC\"},{\"kty\":\"oct\"},"
                        "{\"kty\":\"oct\",\"kid\":false},{\"kty\":\"oct\",\"kid\":\"absent\"},"
                        "{\"kty\":\"oct\",\"kid\":\"absent\",\"k\":false},"
                        "{\"kty\":\"oct\",\"kid\":\"testJ\",\"k\":\"AAECAwQFBgcICQoLDA0ODxAREhMUFRYX\"}]}";
    OK(load_fixture("json", data, sizeof(data)-1));
    BSL_Data_t kid = BSL_DATA_INIT_VIEW_CSTR("absent");
    BSL_Crypto_KeyHandle_t key = NULL;
    assert(BSL_Crypto_GetRegistryKey(&kid, &key) != BSL_SUCCESS && !key);
    check_import("testJ");
}

/** Check a COSE_KeySet both with and without optional algorithm and base IV fields. */
static void cose_import(void)
{
    assert(load_fixture("cbor", "", 0) == BSL_ERR_DECODING);
    const unsigned char data[] = {
        0x82,
        0xa3, 1, 4, 2, 0x45, 't','e','s','t','C', 0x20,0x58,24,
        0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,
        0xa5, 1, 4, 2, 0x45, 't','e','s','t','D', 3, 5, 5, 0x4c,
        0,1,2,3,4,5,6,7,8,9,10,11, 0x20,0x58,24,
        0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23
    };
    OK(load_fixture("cbor", data, sizeof(data)));
    check_import("testC");
    check_import("testD");
}

/** Use the existing BSL mock host and test utility lifecycle in a separate process per group. */
int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *name = argv[1];
    OK(BSL_HostDescriptors_Set(MockBPA_Agent_Descriptors(NULL)));
    mock_bpa_LogOpen();
    if (!strncmp(name, "rule_", 5))
    {
        BSL_TestContext_t test = {0};
        assert(setenv("BSL_TEST_LOCAL_IPN_EID", "ipn:2.1", 1) == 0);
        OK(BSL_TestContext_Init(&test));
        OK(BSL_TestUtils_LoadBundleFromCBOR(&test, RFC9173_TestVectors_AppendixA1.hex_bundle_bib));
        BSL_BundleRef_t *bundle = &test.mock_bpa_ctr.bundle_ref;
        if (!strcmp(name, "rule_match"))
            predicates(bundle);
        else if (!strcmp(name, "rule_actions"))
            actions(bundle);
        else if (!strcmp(name, "rule_defaults"))
            defaults(bundle);
        else
            abort();
        OK(BSL_TestContext_Deinit(&test));
    }
    else
    {
        BSL_LibCtx_t lib = {0};
        OK(BSL_API_InitLib(&lib));
        MockBPA_KeyStore_Init();
        if (!strcmp(name, "jwk"))
            jwk_import();
        else if (!strcmp(name, "cose"))
            cose_import();
        else if (!strcmp(name, "mac"))
            macs();
        else if (!strcmp(name, "keys"))
            key_operations();
        else if (!strcmp(name, "gcm128"))
            gcm(BSL_CRYPTO_AES_128, 16);
        else if (!strcmp(name, "gcm192"))
            gcm(BSL_CRYPTO_AES_192, 24);
        else if (!strcmp(name, "gcm256"))
            gcm(BSL_CRYPTO_AES_256, 32);
        else if (!strcmp(name, "p256"))
            signature("P-256", BSL_CRYPTO_KEYPARAM_CRV_P256, 32, BSL_CRYPTO_ECDSA_P256_SHA_256);
        else if (!strcmp(name, "p384"))
            signature("P-384", BSL_CRYPTO_KEYPARAM_CRV_P384, 48, BSL_CRYPTO_ECDSA_P384_SHA_384);
        else if (!strcmp(name, "p521"))
            signature("P-521", BSL_CRYPTO_KEYPARAM_CRV_P521, 66, BSL_CRYPTO_ECDSA_P521_SHA_512);
        else
            abort();
        MockBPA_KeyStore_Deinit();
        OK(BSL_API_DeinitLib(&lib));
    }
    mock_bpa_LogClose();
    BSL_HostDescriptors_Clear();
    puts(name);
    return 0;
}
