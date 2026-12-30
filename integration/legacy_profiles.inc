/* SPDX-License-Identifier: Apache-2.0 */
/* Compatibility entry points for older scenario launchers. */
#if defined(BPNODE_ENABLE_EPP) || defined(BPNODE_ENABLE_LTP)
/** Provision one directed contact group. Do not infer a peer from a packet. */
int BPLib_BSL_RoverPath(const char *flow, unsigned slot, BPLib_RoverPath *path)
{
    if (!flow || !path) return -1;
    unsigned src, dst, via = 0;
    if (!strcmp(flow, "science")) { src = 20; dst = 50; }
    else if (!strcmp(flow, "command")) { src = 50; dst = 20; }
    else if (!strcmp(flow, "suit")) { src = 10; dst = 40; via = 20; }
    else return -1;

    return assign_path(src, dst, via, slot, path);
}

/** Launch a named preset through the same validated key assignment as numeric paths. */
int BPLib_BSL_RoverInit(const char *flow, unsigned slot, const uint8_t *aes,
                        const uint8_t *up, const uint8_t *down)
{
    BPLib_FlowPath p;
    return BPLib_BSL_RoverPath(flow, slot, &p) ? -1 : init_path(p, aes, up, down);
}
#endif

/** Initialize the opt-in lunar lab group keys before workers start. Source
 * endpoints can protect only their own node; the sink verifies nodes 10–13. */
int BPLib_BSL_SecurityInitLunar(const uint8_t key[32], const uint8_t integrity_key[64], unsigned source)
{
    if (!integrity_key || (source != 0 && (source < 10 || source > 13))) return -1;
    if (BPLib_BSL_SecurityInitExperimental(key, integrity_key)) return -1;
    first_source = source ? source : 10;
    last_source = source ? source : 13;
    return 0;
}

/** Pin a dedicated native MOC and its sole lunar source before workers start.
 * The pair index is one-based; both endpoints load the same pair-specific keys. */
int BPLib_BSL_SecurityInitLunarPair(const uint8_t key[32], const uint8_t integrity_key[64], unsigned pair)
{
    if (pair < 1 || pair > 4 || BPLib_BSL_SecurityInitLunar(key, integrity_key, 9 + pair)) return -1;
    destination_node = 49 + pair;
    return 0;
}
