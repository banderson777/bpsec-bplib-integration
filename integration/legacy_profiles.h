/* SPDX-License-Identifier: Apache-2.0 */
/* Include through bplib_bsl_security.h. Compatibility with existing lab drivers. */
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
/** Retain the slot and ingress layout used by older applications. */
typedef BPLib_FlowPath BPLib_RoverPath;
/** Resolve a named preset for a legacy LTP worker. */
int BPLib_BSL_RoverPath(const char *flow, unsigned slot, BPLib_RoverPath *path);
/** Bind preset keys, rejecting extra, missing or shared hop keys. */
int BPLib_BSL_RoverInit(const char *flow, unsigned slot, const uint8_t *aes,
                        const uint8_t *up, const uint8_t *down);

#endif
/** Experimental combined profile only. Configure the four-source native lab with required BIB and BCB group keys.
 * Pass a source node (10–13), or zero for the shared receiver. */
int BPLib_BSL_SecurityInitLunar(const uint8_t key[32], const uint8_t integrity_key[64], unsigned source);

/** Experimental combined profile only. Bind the protected payload to LUN(pair) and MOC(pair), for pair 1 through 4. */
int BPLib_BSL_SecurityInitLunarPair(const uint8_t key[32], const uint8_t integrity_key[64], unsigned pair);
