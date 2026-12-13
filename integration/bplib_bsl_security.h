#ifndef BPLIB_BSL_SECURITY_H
#define BPLIB_BSL_SECURITY_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

/** @file
 * Process-local BSL wire bridge for the five-node endpoint policy.
 * Transform calls serialize internally. The caller must initialize before
 * starting workers. Close drains an active transform and subsequent calls fail
 * until the next initialization. Serialize initialization with lifecycle changes.
 */

/** Load a 32-byte AES key into the endpoint's BSL key store.
 * The caller retains the key buffer. Returns 0 on success and -1 on invalid
 * input, repeated initialization, or a BSL setup failure.
 */
int BPLib_BSL_SecurityInit(const uint8_t key[32]);

/** Enable full-scope payload BIB and two single-target BCBs. An optional
 * dedicated 64-byte HMAC-SHA-512 key enables the combined endpoint policy.
 * A NULL integrity key selects the legacy single-BCB policy. */
int BPLib_BSL_SecurityInitWithIntegrity(const uint8_t key[32], const uint8_t integrity_key[64]);

/** Initialize the lab keys and bind protected application data to ipn:allocator.50.1.
 * Source and security-source identities remain in allocator zero. */
int BPLib_BSL_SecurityInitForAllocator(const uint8_t key[32], const uint8_t integrity_key[64], uint32_t allocator);

/** Configure the four-source native lab with required BIB and BCB group keys.
 * Pass a source node (10–13), or zero for the shared receiver. */
int BPLib_BSL_SecurityInitLunar(const uint8_t key[32], const uint8_t integrity_key[64], unsigned source);

/** Bind the protected payload to LUN(pair) and MOC(pair), for pair 1 through 4. */
int BPLib_BSL_SecurityInitLunarPair(const uint8_t key[32], const uint8_t integrity_key[64], unsigned pair);

/** Release the library and its key store. Safe to call when uninitialized. */
void BPLib_BSL_SecurityClose(void);

/** Encrypt (protect=true) or authenticate and decrypt (protect=false) payload
 * block 1 of a nonfragmented BPv7 bundle between the configured endpoints.
 * Both profiles require a valid primary CRC under RFC 9171 section 4.3.1.
 * Acceptance terminates security at the destination and returns plaintext for
 * local delivery. An intermediate acceptor forwarding that plaintext would
 * also need to restore target CRCs under RFC 9173 section 4.8.2.
 * The default policy requires one payload AES-256-GCM BCB. Combined policy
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
#endif
