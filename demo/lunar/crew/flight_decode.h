// SPDX-License-Identifier: Apache-2.0
// Invoked on the BPNode mission thread before admitting any protected record.
#include "bplib_bi.h"
/* Check received data through the flight decoder. */
bool Agency_Check(uint8_t *wire, size_t size, unsigned source, unsigned dest)
{
    BPLib_Instance_t *inst = &BPNode_AppData.BplibInst;
    BPLib_Bundle_t *bundle = BPLib_MEM_BundleAlloc(&inst->pool, wire, size);
    if (!bundle) return false;
    BPLib_Status_t status = BPLib_CBOR_DecodeBundle(inst, wire, size, bundle);
    bool valid = status == BPLIB_SUCCESS && bundle->blocks.PrimaryBlock.SrcEID.Node == source &&
                 bundle->blocks.PrimaryBlock.DestEID.Node == dest;
    if (!valid) fprintf(stderr, "Agency C bundle validation failed (%d)\n", (int)status);
    BPLib_MEM_BundleFree(&inst->pool, bundle);
    return valid;
}
