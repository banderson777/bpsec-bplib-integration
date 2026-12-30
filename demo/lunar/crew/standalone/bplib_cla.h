// SPDX-License-Identifier: Apache-2.0
// Host-only TCPCL build, no cFE queues or BPLib instance. Status values match
// bplib/inc/bplib_api_types.h. All local sessions use contact index zero.
#pragma once
typedef int BPLib_Status_t;
/* Refer to the BPLib instance owned by the caller. */
typedef struct LunarUnusedInstance BPLib_Instance_t;
enum {
    BPLIB_MAX_NUM_CONTACTS = 1, BPLIB_SUCCESS = 0, BPLIB_UNIMPLEMENTED = -2,
    BPLIB_NULL_PTR_ERROR = -7, BPLIB_BUF_LEN_ERROR = -8, BPLIB_OS_ERROR = -12,
    BPLIB_INVALID_CONFIG_ERR = -15, BPLIB_APP_STATE_ERR = -16,
    BPLIB_NO_STOR_ERR = -18, BPLIB_CLA_TIMEOUT = -43
};
