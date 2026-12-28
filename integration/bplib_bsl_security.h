#ifndef BPLIB_BSL_SECURITY_H
#define BPLIB_BSL_SECURITY_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

/** @file
 * Process-local BSL wire bridge for the five-node endpoint policy.
 * Transform calls serialize internally. The caller must initialize before
 * starting workers. BPNODE_DEMO_APPEND_AUTHTAG=1 at initialization selects
 * appended tags for a standalone BCB source. Unset or 0 retains ASB tags.
 * Invalid values or combining 1 with an integrity key fail initialization.
 * Close drains an active transform and subsequent calls fail
 * until the next initialization. Serialize initialization with lifecycle changes.
 */

#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
/** Pinned role in a concurrent LTP mission. Worker slots are 1, 2 and 5. */
typedef struct {
    unsigned source, destination, local, previous, next, ingress;
} BPLib_RoverPath;
int BPLib_BSL_RoverPath(const char *flow, unsigned slot, BPLib_RoverPath *path);
int BPLib_BSL_RoverInit(const char *flow, unsigned slot, const uint8_t *aes,
                        const uint8_t *up, const uint8_t *down);

/** Initialize the five-node direct EPP or LTP custody policy.
 * Keep the original Epp API names for compatibility. These transforms
 * operate on complete BP bundles independent of link framing.
 * Local is the IPN node number.
 * Endpoints pass 32 AES bytes. Pass 64 HMAC bytes for each active hop,
 * NULL for each absent key. Call before starting workers. */
int BPLib_BSL_EppInit(unsigned local, const uint8_t *aes, const uint8_t *up, const uint8_t *down);
/** Pin the next custodian beyond a non-custodial transit node at startup. */
int BPLib_BSL_NextCustodian(unsigned next);
/** Sign upstream or verify downstream type-13 CCS traffic. Input and
 * output may alias. Failure returns -1 with no output and zero written. */
int BPLib_BSL_EppCcs(bool sign, const void *input, size_t size, void *output,
                     size_t capacity, size_t *written);
#endif

/** Load a 32-byte AES key into the endpoint's BSL key store.
 * The caller retains the key buffer. Returns 0 on success and -1 on invalid
 * input, repeated initialization, or a BSL setup failure.
 */
int BPLib_BSL_SecurityInit(const uint8_t key[32]);

/** Select exactly one key in strict mode. A 32-byte AES key enables
 * BCB-AES-256-GCM, a 64-byte HMAC key enables BIB-HMAC-SHA-512.
 * Both use scope 7. Both keys together require experimental_combined=true
 * for the historical lab only (RFC 9172 §3.9). Returns -1 on mismatch. */
int BPLib_BSL_SecurityInitProfile(const uint8_t key[32], const uint8_t integrity_key[64],
                                   uint32_t allocator, bool experimental_combined);

/** Historical lab opt-in. AES is mandatory, a non-null HMAC key selects
 * the experimental two-BCB arrangement. Never select by trial decoding. */
int BPLib_BSL_SecurityInitExperimental(const uint8_t key[32], const uint8_t integrity_key[64]);

/** Strict AES-only entry point. Reject a non-null additional integrity key
 * instead of silently changing the requested security service. */
int BPLib_BSL_SecurityInitWithIntegrity(const uint8_t key[32], const uint8_t integrity_key[64]);

/** Initialize strict AES only (integrity_key must be NULL) and bind protected application data to ipn:allocator.50.1.
 * Source and security-source identities remain in allocator zero. */
int BPLib_BSL_SecurityInitForAllocator(const uint8_t key[32], const uint8_t integrity_key[64], uint32_t allocator);

/** Experimental combined profile only. Configure the four-source native lab with required BIB and BCB group keys.
 * Pass a source node (10–13), or zero for the shared receiver. */
int BPLib_BSL_SecurityInitLunar(const uint8_t key[32], const uint8_t integrity_key[64], unsigned source);

/** Experimental combined profile only. Bind the protected payload to LUN(pair) and MOC(pair), for pair 1 through 4. */
int BPLib_BSL_SecurityInitLunarPair(const uint8_t key[32], const uint8_t integrity_key[64], unsigned pair);

/** Release the library and its key store. Safe to call when uninitialized. */
void BPLib_BSL_SecurityClose(void);

/** Protect (protect=true) or verify and open (protect=false) payload
 * block 1 of a nonfragmented BPv7 bundle between the configured endpoints.
 * All profiles require a valid primary CRC under RFC 9171 section 4.3.1.
 * Acceptance terminates security at the destination and returns plaintext for
 * local delivery. An intermediate acceptor forwarding that plaintext would
 * also need to restore target CRCs under RFC 9173 section 4.8.2.
 * The default policy requires one payload AES-256-GCM BCB. Integrity-only
 * requires one full-scope plaintext BIB. Experimental combined policy
 * requires an encrypted payload and encrypted full-scope HMAC-SHA-512 BIB.
 * The default security source is ipn:10.0. In the lunar profile, source nodes
 * 10 through 13 use their own service-zero EID as security source, and the
 * receiver pins it to the primary source. Caller owns the input and output buffers.
 * Input and encoded output must each fit BPLIB_MAX_BUNDLE_LEN (normally 17000 bytes).
 * Protection overhead counts toward that limit. Capacity is the writable output size.
 * Returns 0 and sets output_size to the encoded length on success. Returns
 * -1 for invalid input, failed policy or codec operations, or insufficient
 * capacity; output bytes are untouched and a nonnull output_size is set to 0.
 */
int BPLib_BSL_SecurityTransform(bool protect, const void *input, size_t input_size,
                              void *output, size_t capacity, size_t *output_size);
/** Protect a standalone AES-256-GCM payload with the RFC 9173 §4.4 tag
 * placement selected for this call. False stores the tag in the ASB.
 * True appends it to the ciphertext and emits an empty target result.
 * Requires a BCB-only profile. Buffer and error rules match SecurityTransform.
 * Use only after checking peer support. The ordinary transform is unchanged. */
int BPLib_BSL_ProtectBCB(bool append_tag, const void *input, size_t input_size,
                         void *output, size_t capacity, size_t *output_size);
#endif
