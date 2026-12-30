/** @file Native C adapter contract tests. GNU ld wrappers apply only to this
 * executable; normal BPNode and the installed shared library have no test hooks. */
#include "bplib_bsl_security.h"
#include "bplib_bsl_adapter.h"
#include <bsl/mock_bpa/MockBPA.h>
#include <bsl/mock_bpa/agent.h>
#include <bsl/mock_bpa/ctr.h>
#include <assert.h>
#include <errno.h>
#include <openssl/evp.h>
#include <openssl/provider.h>
#include <stdio.h>
#include <pthread.h>
#include <semaphore.h>
#include <string.h>

static const unsigned char plain[] = {
    0x9f,0x89,7,4,2,0x82,2,0x82,0x18,50,1,0x82,2,0x82,10,1,
    0x82,2,0x82,10,0,0x82,1,1,0x19,0x10,0,0x44,0xcd,0xa1,0xe2,0xdd,0x85,1,1,0,0,0x41,42,0xff
};
static unsigned char key[32], bib_key[64];
enum fault { NONE, KEY, REGISTER, ALLOC, CREATE, REMOVE, COPY, ENCODE };
static enum fault selected;
static unsigned countdown;
static sem_t in_encoder, resume_encoder, waiting;
static _Thread_local enum { NORMAL, ACTIVE, WAITER } role;

/** Fail only the chosen invocation, recording that execution reached it. */
static bool fail(enum fault point)
{
    if (selected != point || --countdown != 0) return false;
    selected = NONE;
    return true;
}

/** Set a single failure point before running a single-threaded case. */
static void inject(enum fault point, unsigned call)
{
    selected = point;
    countdown = call;
}

/* Call the original MockBPA_KeyStore_AddKey when the fault injector passes through. */
int __real_MockBPA_KeyStore_AddKey(const BSL_Data_t *, BSL_Crypto_KeyHandle_t);
/** Exercise cleanup after installing the first of two keys. */
int __wrap_MockBPA_KeyStore_AddKey(const BSL_Data_t *name, BSL_Crypto_KeyHandle_t handle)
{
    return fail(KEY) ? -1 : __real_MockBPA_KeyStore_AddKey(name, handle);
}
/* Call the original BSL_API_RegisterSecurityContext when the fault injector passes through. */
int __real_BSL_API_RegisterSecurityContext(BSL_LibCtx_t *, int64_t, BSL_SecCtxDesc_t);
/** Fail registration after the first security context is live. */
int __wrap_BSL_API_RegisterSecurityContext(BSL_LibCtx_t *lib, int64_t id, BSL_SecCtxDesc_t desc)
{
    return fail(REGISTER) ? -1 : __real_BSL_API_RegisterSecurityContext(lib, id, desc);
}
void *__real_BSL_calloc(size_t, size_t);
/** Fail the metadata adapter's allocation through its normal allocator. */
void *__wrap_BSL_calloc(size_t n, size_t size)
{
    return fail(ALLOC) ? NULL : __real_BSL_calloc(n, size);
}
/* Call the original BSL_Data_CopyFrom when the fault injector passes through. */
int __real_BSL_Data_CopyFrom(BSL_Data_t *, size_t, BSL_DataConstPtr_t);
/** Simulate failure to acquire the private copy of input wire bytes. */
int __wrap_BSL_Data_CopyFrom(BSL_Data_t *out, size_t n, BSL_DataConstPtr_t in)
{
    return fail(COPY) ? -1 : __real_BSL_Data_CopyFrom(out, n, in);
}
/* Call the original MockBPA_CreateBlock when the fault injector passes through. */
int __real_MockBPA_CreateBlock(BSL_BundleRef_t *, uint64_t, uint64_t *);
/** Refuse a new security block after the first operation has succeeded. */
int __wrap_MockBPA_CreateBlock(BSL_BundleRef_t *ref, uint64_t type, uint64_t *number)
{
    return fail(CREATE) ? -1 : __real_MockBPA_CreateBlock(ref, type, number);
}
/* Call the original MockBPA_RemoveBlock when the fault injector passes through. */
int __real_MockBPA_RemoveBlock(BSL_BundleRef_t *, uint64_t);
/** Refuse a receiver-side removal after an earlier target was processed. */
int __wrap_MockBPA_RemoveBlock(BSL_BundleRef_t *ref, uint64_t number)
{
    return fail(REMOVE) ? -1 : __real_MockBPA_RemoveBlock(ref, number);
}

/** Wait for a deterministic thread checkpoint, allowing signal interruption. */
static void await(sem_t *sem)
{
    int rc;
    do { rc = sem_wait(sem); } while (rc && errno == EINTR);
    assert(rc == 0);
}
/* Call the original mock_bpa_ctr_encode when the fault injector passes through. */
int __real_mock_bpa_ctr_encode(mock_bpa_ctr_t *);
/** Pause inside an active transform or fail just before output publication. */
int __wrap_mock_bpa_ctr_encode(mock_bpa_ctr_t *ctr)
{
    if (role == ACTIVE) {
        assert(!sem_post(&in_encoder));
        await(&resume_encoder);
    }
    return fail(ENCODE) ? -1 : __real_mock_bpa_ctr_encode(ctr);
}
/* Call the original pthread_mutex_lock when the fault injector passes through. */
int __real_pthread_mutex_lock(pthread_mutex_t *);
/** Establish that close and a queued transform both encounter the held lock. */
int __wrap_pthread_mutex_lock(pthread_mutex_t *lock)
{
    if (role == WAITER) {
        assert(pthread_mutex_trylock(lock) == EBUSY);
        assert(!sem_post(&waiting));
        role = NORMAL;
    }
    return __real_pthread_mutex_lock(lock);
}

/** Check the full failure contract including both caller-owned outputs. */
static void rejected(bool protect, const void *input, size_t n)
{
    unsigned char out[512], expected[512];
    memset(expected, 0xa5, sizeof(expected));
    memcpy(out, expected, sizeof(out));
    size_t size = 999;
    assert(BPLib_BSL_SecurityTransform(protect, input, n, out, sizeof(out), &size) != 0);
    assert(size == 0 && !memcmp(out, expected, sizeof(out)) && selected == NONE);
}

/** Complete a normal transform and return its published length. */
static size_t transform(bool protect, const void *input, size_t n, unsigned char out[512])
{
    size_t size = 0;
    assert(!BPLib_BSL_SecurityTransform(protect, input, n, out, 512, &size));
    assert(size > 0 && size <= 512);
    return size;
}

/** Require a fresh allocation on success and safe deinit after allocation failure. */
static void metadata(void)
{
    BPLib_Bundle_t bundle = {0};
    BSL_BundleRef_t ref = {.handle = &bundle};
    BSL_PrimaryBlock_t primary;
    BSL_CanonicalBlock_t block;
    bundle.blocks.PrimaryBlock.BundleProcFlags = 4;
    bundle.blocks.PrimaryBlock.CrcType = 2;
    bundle.blocks.PrimaryBlock.FragmentOffset = 32;
    bundle.blocks.PrimaryBlock.TotalAduLength = 8192;
    bundle.blocks.PrimaryBlock.Timestamp.CreateTime = 123;
    bundle.blocks.PrimaryBlock.Timestamp.SequenceNumber = 789;
    bundle.blocks.PrimaryBlock.Lifetime = 8765;
    bundle.blocks.PayloadHeader.BlockNum = 1;
    bundle.blocks.PayloadHeader.BlockType = 1;
    bundle.blocks.PayloadHeader.BlockProcFlags = 16;
    bundle.blocks.PayloadHeader.CrcType = 1;
    bundle.blocks.PayloadHeader.DataSize = 1234;
    inject(ALLOC, 1);
    assert(BPLib_BSL_BundleMetadata(&ref, &primary) == -2 && selected == NONE);
    BSL_PrimaryBlock_deinit(&primary);
    assert(!BPLib_BSL_BundleMetadata(&ref, &primary));
    assert(primary.field_version == 7 && primary.field_bundle_creation_time == 123 &&
           primary.field_flags == 4 && primary.field_crc_type == 2 &&
           primary.field_frag_offset == 32 && primary.field_adu_length == 8192 &&
           primary.field_seq_num == 789 && primary.field_lifetime == 8765 &&
           primary.block_count == 1 && primary.block_numbers[0] == 1);
    BSL_PrimaryBlock_deinit(&primary);
    assert(!BPLib_BSL_BlockMetadata(&ref, 1, &block) && block.btsd_len == 1234 &&
           block.type_code == 1 && block.block_num == 1 && block.flags == 16 && block.crc_type == 1);
    assert(BPLib_BSL_BlockMetadata(&ref, 2, &block) == -2 && block.btsd_len == 0);
}

/** Verify partial setup, source/acceptor failure isolation and subsequent reuse. */
static void failures(void)
{
    unsigned char wire[512], out[512];
    const enum fault setup[] = {KEY, REGISTER}, source[] = {COPY, CREATE, ENCODE};
    for (size_t i = 0; i < 2; ++i) {
        inject(setup[i], 2);
        assert(BPLib_BSL_SecurityInitExperimental(key, bib_key) != 0);
        rejected(true, plain, sizeof(plain));
        assert(!BPLib_BSL_SecurityInitExperimental(key, bib_key));
        BPLib_BSL_SecurityClose();
    }
    assert(!BPLib_BSL_SecurityInitExperimental(key, bib_key));
    for (size_t i = 0; i < 3; ++i) {
        inject(source[i], source[i] == CREATE ? 2 : 1);
        rejected(true, plain, sizeof(plain));
    }
    size_t n = transform(true, plain, sizeof(plain), wire);
    inject(REMOVE, 2);
    rejected(false, wire, n);
    assert(transform(false, wire, n, out) == sizeof(plain) && !memcmp(out, plain, sizeof(plain)));
    BPLib_BSL_SecurityClose();
}

/** Protect a bundle while holding the production lock at the final encode. */
static void *active_worker(void *arg)
{
    unsigned char *out = arg;
    role = ACTIVE;
    transform(true, plain, sizeof(plain), out);
    return NULL;
}

/** Close the bridge normally after waiting for the active transform. */
static void *closer(void *unused)
{
    (void)unused;
    role = WAITER;
    BPLib_BSL_SecurityClose();
    return NULL;
}

/** The queued call can precede or follow close; each legal ordering has a contract. */
static void *queued_worker(void *unused)
{
    (void)unused;
    unsigned char out[512] = {0}, original[512] = {0};
    size_t n = 999;
    role = WAITER;
    int rc = BPLib_BSL_SecurityTransform(true, plain, sizeof(plain), out, sizeof(out), &n);
    if (rc) assert(n == 0 && !memcmp(out, original, sizeof(out)));
    else assert(n > 0 && n <= sizeof(out));
    return NULL;
}

/** Prove close drains an in-flight transform and reinit uses only the new key. */
static void lifecycle(void)
{
    unsigned char old[512], active[512], fresh[512], out[512];
    pthread_t first, close_thread, queued;
    assert(!sem_init(&in_encoder, 0, 0) && !sem_init(&resume_encoder, 0, 0) && !sem_init(&waiting, 0, 0));
    assert(!BPLib_BSL_SecurityInit(key));
    size_t n = transform(true, plain, sizeof(plain), old);
    assert(!pthread_create(&first, NULL, active_worker, active));
    await(&in_encoder);
    assert(!pthread_create(&close_thread, NULL, closer, NULL));
    assert(!pthread_create(&queued, NULL, queued_worker, NULL));
    await(&waiting);
    await(&waiting);
    assert(!sem_post(&resume_encoder));
    assert(!pthread_join(first, NULL) && !pthread_join(close_thread, NULL) && !pthread_join(queued, NULL));
    rejected(true, plain, sizeof(plain));
    ++key[0];
    assert(!BPLib_BSL_SecurityInit(key));
    rejected(false, old, n);
    n = transform(true, plain, sizeof(plain), fresh);
    assert(transform(false, fresh, n, out) == sizeof(plain) && !memcmp(out, plain, sizeof(plain)));
    BPLib_BSL_SecurityClose();
    assert(!sem_destroy(&waiting) && !sem_destroy(&resume_encoder) && !sem_destroy(&in_encoder));
}

/** Qualify the process default provider used by the native AES and MAC calls.
 * A provider installed but unused cannot pass this check. */
static void require_fips(void)
{
    assert(EVP_default_properties_is_fips_enabled(NULL));
    EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
    EVP_MAC *mac = EVP_MAC_fetch(NULL, "HMAC", NULL);
    assert(ctx && mac && EVP_EncryptInit_ex(ctx, EVP_aes_256_gcm(), NULL, NULL, NULL));
    const OSSL_PROVIDER *aes_provider = EVP_CIPHER_get0_provider(EVP_CIPHER_CTX_get0_cipher(ctx));
    const OSSL_PROVIDER *mac_provider = EVP_MAC_get0_provider(mac);
    assert(aes_provider && mac_provider);
    assert(!strcmp(OSSL_PROVIDER_get0_name(aes_provider), "fips"));
    assert(!strcmp(OSSL_PROVIDER_get0_name(mac_provider), "fips"));
    assert(EVP_CIPHER_fetch(NULL, "CHACHA20", NULL) == NULL);
    puts("AES-256-GCM and HMAC use the fips provider; ChaCha20 unavailable.");
    EVP_CIPHER_CTX_free(ctx);
    EVP_MAC_free(mac);
}

/** Run deterministic boundary tests without modifying production library bindings. */
int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--require-fips")) require_fips();
    else if (argc != 1) return 2;
    metadata();
    failures();
    lifecycle();
    return 0;
}
