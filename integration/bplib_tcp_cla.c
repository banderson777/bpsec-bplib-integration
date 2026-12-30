#include "bplib_tcp_cla.h"

#ifndef _WIN32
#include <arpa/inet.h>
#endif
#ifndef _WIN32
#include <errno.h>
#endif
#ifndef _WIN32
#include <fcntl.h>
#endif
#ifndef _WIN32
#include <netdb.h>
#include <netinet/tcp.h>
#endif
#ifndef _WIN32
#include <poll.h>
#else
#include <io.h>
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <time.h>
#ifndef _WIN32
#include <sys/socket.h>
#include <unistd.h>
#endif

/** Serialize the completed-transfer FIFO independently of socket dispatch.
 * A consumer holding this lock must never wait for IoLock. */
static void pending_lock(BPLib_TCPCLA_t *cla)
{
#ifdef _WIN32
    AcquireSRWLockExclusive(&cla->PendingLock);
#else
    pthread_mutex_lock(&cla->PendingLock);
#endif
}

/** Release the FIFO after publication, removal, or lifecycle cleanup. */
static void pending_unlock(BPLib_TCPCLA_t *cla)
{
#ifdef _WIN32
    ReleaseSRWLockExclusive(&cla->PendingLock);
#else
    pthread_mutex_unlock(&cla->PendingLock);
#endif
}

#ifdef BPLIB_CONTACT_TRACE
#include "bplib_lab_trace.h"
/* Only the current dispatcher owns its operation. Preserve the first underlying
 * failure until finish_io decides whether the connection must be discarded. */
__extension__ static __thread const char *lab_reason;
__extension__ static __thread int lab_detail;
__extension__ static __thread const char *lab_operation;
#define LAB_FAILURE(rc, reason, detail) (lab_reason=(reason), lab_detail=(detail), (rc))
/** Record both TCP ports before close, so a reconnect with a reused fd is unambiguous. */
static void lab_close_event(BPLib_TCPCLA_t *cla, const char *reason, int detail, int status)
{
    if (!getenv("BPLIB_ORBIT_PROBE") || cla->SocketFd == BPLIB_INVALID_SOCKET) return;
    int saved = errno;
    struct sockaddr_in local = {0}, peer = {0};
    socklen_t len = sizeof(local);
    (void)getsockname(cla->SocketFd, (struct sockaddr *)&local, &len);
    len = sizeof(peer);
    (void)getpeername(cla->SocketFd, (struct sockaddr *)&peer, &len);
    pending_lock(cla);
    BPLAB("close", "local=%u peer=%u op=%s reason=%s detail=%d status=%d pending=%zu progress=%zu",
          ntohs(local.sin_port), ntohs(peer.sin_port), lab_operation ? lab_operation : "lifecycle",
          reason ? reason : "operation_status", detail, status, (size_t)cla->PendingCount, (size_t)cla->IoProgress);
    pending_unlock(cla);
    errno = saved;
}
#else
#define LAB_FAILURE(rc, reason, detail) (rc)
#define lab_close_event(...) ((void)0)
#endif

#define CONTACT_LEN 6u
#define INIT_FIXED_LEN 21u
#define SEGMENT 1u
#define ACK 2u
#define KEEPALIVE 4u
#define SESS_TERM 5u
#define TERM_REPLY 1u
#define INIT 7u
#define END_FLAG 0x01u
#define START_FLAG 0x02u
#define DEFAULT_SEGMENT_MRU 16384u
#define MAX_PENDING 4u

struct BPLib_TCPCLA_Pending
{
    uint8_t *data;
    size_t size;
    struct BPLib_TCPCLA_Pending *next;
};

/** Attempt to acquire exclusive dispatcher access without blocking a polling receiver. */
static bool try_lock(BPLib_TCPCLA_t *cla)
{
#ifdef _WIN32
    return TryAcquireSRWLockExclusive(&cla->IoLock) != 0;
#else
    return pthread_mutex_trylock(&cla->IoLock) == 0;
#endif
}

/** Release the dispatcher lock held by the current caller. */
static void unlock(BPLib_TCPCLA_t *cla)
{
#ifdef _WIN32
    ReleaseSRWLockExclusive(&cla->IoLock);
#else
    pthread_mutex_unlock(&cla->IoLock);
#endif
}

/** Wait for exclusive dispatcher access before sending or closing a context. */
static void lock(BPLib_TCPCLA_t *cla)
{
#ifdef _WIN32
    AcquireSRWLockExclusive(&cla->IoLock);
#else
    pthread_mutex_lock(&cla->IoLock);
#endif
}

/** Return monotonic milliseconds for elapsed I/O deadlines, independent of wall-clock
 * adjustments. */
static uint64_t now_ms(void)
{
#ifdef _WIN32
    return GetTickCount64();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + (uint64_t)ts.tv_nsec / 1000000;
#endif
}

/** Reset per-operation progress and record a shared absolute deadline. Zero timeout leaves the
 * wait unbounded. */
static void begin_io(BPLib_TCPCLA_t *cla, uint32_t timeout_ms)
{
    cla->IoProgress = 0;
    cla->Deadline = timeout_ms ? now_ms() + timeout_ms : 0;
}

/* Close the contact while the caller owns synchronization. */
static void close_unlocked(BPLib_TCPCLA_t *cla);

/** Return the operation status and discard an unusable connection. An idle timeout may keep the
 * socket open; caller holds the I/O lock. */
static BPLib_Status_t finish_io(BPLib_TCPCLA_t *cla, BPLib_Status_t status)
{
    /* Only an idle timeout is resumable. Never reuse a partly consumed frame. */
    if (status != BPLIB_SUCCESS &&
        (status != BPLIB_CLA_TIMEOUT || cla->IoProgress || cla->RxData))
    {
        lab_close_event(cla, lab_reason, lab_detail, status);
        close_unlocked(cla);
    }
    return status;
}

/** Switch an existing socket to nonblocking mode so readiness polling can enforce deadlines. */
static bool nonblocking(bplib_socket_t fd)
{
#ifdef _WIN32
    u_long value = 1;
    return ioctlsocket(fd, FIONBIO, &value) == 0;
#else
    int flags = fcntl(fd, F_GETFL, 0);
#ifdef SO_NOSIGPIPE
    int one = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one)) != 0) return false;
#endif
    return flags >= 0 && fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0;
#endif
}

/** TCPCL exchanges small headers and acknowledgements before sending the next frame. */
static void enable_tcp_nodelay(bplib_socket_t fd)
{
    int enabled = 1;
    (void)setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, (const char *)&enabled, sizeof(enabled));
}

static const uint8_t contact[CONTACT_LEN] = {0x64, 0x74, 0x6e, 0x21, 0x04, 0x00};

/** Write a 16-bit unsigned value in network order to two caller-owned bytes. */
static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
/** Write a 32-bit unsigned value in network order to four caller-owned bytes. */
static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v; }
/** Write a 64-bit unsigned value in network order to eight caller-owned bytes. */
static void put64(uint8_t *p, uint64_t v) { for (unsigned i = 0; i < 8; ++i) p[i] = (uint8_t)(v >> (56u - 8u * i)); }
/** Read two network-order bytes without requiring aligned input. */
static uint16_t get16(const uint8_t *p) { return (uint16_t)(((uint16_t)p[0] << 8) | p[1]); }
/** Read four network-order bytes without requiring aligned input. */
static uint32_t get32(const uint8_t *p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }
/** Read eight network-order bytes without requiring aligned input. */
static uint64_t get64(const uint8_t *p) { uint64_t v = 0; for (unsigned i = 0; i < 8; ++i) v = (v << 8) | p[i]; return v; }

/** Wait for the requested readiness events. Recompute the remaining finite timeout if a signal
 * interrupts polling. */
static BPLib_Status_t wait_fd(intptr_t fd, short events, uint32_t timeout_ms)
{
    struct pollfd pfd = {.fd = (bplib_socket_t)fd, .events = events, .revents = 0};
    int result;
    uint64_t deadline = timeout_ms ? now_ms() + timeout_ms : 0;
    for (;;)
    {
        int remaining = -1;
        if (deadline)
        {
            uint64_t now = now_ms();
            if (now >= deadline) return LAB_FAILURE(BPLIB_CLA_TIMEOUT, "poll_deadline", events);
            uint64_t left = deadline - now;
            remaining = left > INT_MAX ? INT_MAX : (int)left;
        }
#ifdef _WIN32
        result = WSAPoll(&pfd, 1, remaining);
#else
        result = poll(&pfd, 1, remaining);
#endif
        /* Recompute the finite deadline after EINTR or a clamped poll wait. */
        if (result < 0 && bplib_socket_interrupted(bplib_socket_last_error())) continue;
        if (result == 0 && deadline) continue;
        break;
    }
    if (result == 0) return BPLIB_CLA_TIMEOUT;
    if (result < 0 || (pfd.revents & (POLLERR | POLLNVAL)) ||
        !(pfd.revents & events)) return LAB_FAILURE(BPLIB_OS_ERROR, "poll_error", result < 0 ? bplib_socket_last_error() : pfd.revents);
    return BPLIB_SUCCESS;
}

/** Send or receive exactly length bytes using the current operation deadline, recording
 * progress so callers can distinguish idle timeouts from partial frames. */
static BPLib_Status_t transfer(BPLib_TCPCLA_t *cla, void *buffer, size_t length,
                               bool writing, uint32_t timeout_ms)
{
    uint8_t *cursor = buffer;
    size_t done = 0;
    while (done < length)
    {
        if (cla->Deadline)
        {
            uint64_t now = now_ms();
            if (now >= cla->Deadline) return LAB_FAILURE(BPLIB_CLA_TIMEOUT, "io_deadline", writing);
            uint64_t left = cla->Deadline - now;
            timeout_ms = left > INT_MAX ? INT_MAX : (uint32_t)left;
        }
        BPLib_Status_t status = wait_fd(cla->SocketFd, writing ? POLLOUT : POLLIN, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
        bplib_socket_count_t count;
#ifdef _WIN32
        count = writing ? send((SOCKET)cla->SocketFd, (const char *)(cursor + done),
                               (int)(length - done), 0)
                        : recv((SOCKET)cla->SocketFd, (char *)(cursor + done),
                               (int)(length - done), 0);
#else
        count = writing ? send((int)cla->SocketFd, cursor + done, length - done,
#ifdef MSG_NOSIGNAL
                               MSG_NOSIGNAL
#else
                               0
#endif
                               )
                        : recv((int)cla->SocketFd, cursor + done, length - done, 0);
#endif
        if (count == 0) return LAB_FAILURE(BPLIB_OS_ERROR, "peer_eof", writing);
        if (count < 0)
        {
            if (bplib_socket_would_block(bplib_socket_last_error()) ||
                bplib_socket_interrupted(bplib_socket_last_error())) continue;
            return LAB_FAILURE(BPLIB_OS_ERROR, writing ? "send_error" : "recv_error", bplib_socket_last_error());
        }
        done += (size_t)count;
        cla->IoProgress += (size_t)count;
    }
    return BPLIB_SUCCESS;
}

/** Wait for the ingress task to make space before allocating another transfer.
 * IoLock guarantees one producer; capacity cannot shrink between this check and
 * publication. Use the existing operation deadline even across spurious wakeups. */
static BPLib_Status_t wait_pending_space(BPLib_TCPCLA_t *cla)
{
    BPLib_Status_t status = BPLIB_SUCCESS;
    pending_lock(cla);
    while (cla->PendingCount >= MAX_PENDING)
    {
#ifdef _WIN32
        uint64_t now = now_ms();
        DWORD remaining = INFINITE;
        if (cla->Deadline) remaining = now >= cla->Deadline ? 0 : (DWORD)(cla->Deadline - now);
        if (remaining == INFINITE && cla->Deadline) --remaining;
        if (!SleepConditionVariableSRW(&cla->PendingSpace, &cla->PendingLock, remaining, 0))
            status = GetLastError() == ERROR_TIMEOUT ? BPLIB_CLA_TIMEOUT : BPLIB_OS_ERROR;
#else
        int rc;
        if (cla->Deadline)
        {
            struct timespec deadline = {(time_t)(cla->Deadline / 1000),
                                        (long)(cla->Deadline % 1000) * 1000000L};
            rc = pthread_cond_timedwait(&cla->PendingSpace, &cla->PendingLock, &deadline);
        }
        else rc = pthread_cond_wait(&cla->PendingSpace, &cla->PendingLock);
        if (rc != 0) status = rc == ETIMEDOUT ? BPLIB_CLA_TIMEOUT : BPLIB_OS_ERROR;
#endif
        if (status != BPLIB_SUCCESS) break;
    }
    pending_unlock(cla);
    return status;
}

/** Write the local TCPCLv4 session parameters, node ID, and empty extension list to the
 * attached peer. */
static BPLib_Status_t send_init(BPLib_TCPCLA_t *cla, uint32_t timeout_ms)
{
    size_t node_len = strlen(cla->NodeId);
    size_t total = INIT_FIXED_LEN + node_len + 4u;
    if (node_len > UINT16_MAX) return BPLIB_INVALID_CONFIG_ERR;
    uint8_t *frame = calloc(1, total);
    if (frame == NULL) return BPLIB_OS_ERROR;
    frame[0] = INIT;
    put16(frame + 1, cla->KeepaliveInterval);
    put64(frame + 3, cla->SegmentMru);
    put64(frame + 11, cla->TransferMru);
    put16(frame + 19, (uint16_t)node_len);
    memcpy(frame + INIT_FIXED_LEN, cla->NodeId, node_len);
    /* No session extensions. */
    BPLib_Status_t status = transfer(cla, frame, total, true, timeout_ms);
    free(frame);
    return status;
}

/** Read and validate the peer session parameters, then derive transfer, segment, and keepalive
 * limits. */
static BPLib_Status_t receive_init(BPLib_TCPCLA_t *cla, uint32_t timeout_ms)
{
    uint8_t fixed[INIT_FIXED_LEN];
    BPLib_Status_t status = transfer(cla, fixed, sizeof(fixed), false, timeout_ms);
    if (status != BPLIB_SUCCESS || fixed[0] != INIT) return BPLIB_OS_ERROR;
    uint16_t node_len = get16(fixed + 19);
    uint8_t discard[256];
    size_t remaining = node_len;
    while (remaining > 0)
    {
        size_t chunk = remaining < sizeof(discard) ? remaining : sizeof(discard);
        status = transfer(cla, discard, chunk, false, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
        remaining -= chunk;
    }
    uint8_t ext_wire[4];
    status = transfer(cla, ext_wire, sizeof(ext_wire), false, timeout_ms);
    if (status != BPLIB_SUCCESS) return status;
    uint32_t ext_len = get32(ext_wire);
    if (ext_len != 0) return BPLIB_UNIMPLEMENTED;
    uint64_t peer_segment = get64(fixed + 3);
    uint64_t peer_transfer = get64(fixed + 11);
    if (peer_segment == 0 || peer_transfer == 0) return BPLIB_INVALID_CONFIG_ERR;
    if (peer_segment < cla->SegmentMru) cla->SegmentMru = peer_segment;
    if (peer_transfer < cla->TransferMru) cla->TransferMru = peer_transfer;
    uint16_t peer_keepalive = get16(fixed + 1);
    if (peer_keepalive < cla->KeepaliveInterval) cla->KeepaliveInterval = peer_keepalive;
    return BPLIB_SUCCESS;
}

/** Acknowledge cumulative bytes of an inbound TCPCLv4 transfer using its ID and segment flags. */
static BPLib_Status_t send_ack(BPLib_TCPCLA_t *cla, uint64_t id, uint8_t flags,
                               uint64_t acknowledged, uint32_t timeout_ms)
{
    uint8_t frame[18] = {ACK, flags};
    put64(frame + 2, id); put64(frame + 10, acknowledged);
    return transfer(cla, frame, sizeof(frame), true, timeout_ms);
}

/* Called only by the current I/O owner. Incoming bundles are dispatched even
 * while Send waits for its ACK, so simultaneous bidirectional sends work. */
static BPLib_Status_t dispatch(BPLib_TCPCLA_t *cla, bool expecting_ack,
                               uint64_t id, uint64_t acknowledged,
                               bool *acked, uint32_t timeout_ms)
{
    uint8_t type;
    *acked = false;
    BPLib_Status_t status = transfer(cla, &type, 1, false, timeout_ms);
    if (status != BPLIB_SUCCESS) return status;
    if (type == KEEPALIVE) return BPLIB_SUCCESS;
    if (type == SESS_TERM)
    {
        /* RFC 9174 §6.1. Consume both fields before closing so an idle
         * peer (including HDTN) receives a reply instead of a TCP reset.
         * Echo only the reason, ignoring reserved flags. An interrupted
         * send remains unsuccessful and eligible for custody retry. */
        uint8_t term[3] = {SESS_TERM, 0, 0};
        status = transfer(cla, term + 1, 2, false, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
        if (!(term[1] & TERM_REPLY))
        {
            term[1] = TERM_REPLY;
            status = transfer(cla, term, sizeof(term), true, timeout_ms);
            if (status != BPLIB_SUCCESS) return status;
        }
        /* finish_io closes this contact. Never report a bundle or XFER_ACK. */
        return LAB_FAILURE(BPLIB_APP_STATE_ERR, "peer_session_end", term[2]);
    }
    if (type == ACK)
    {
        uint8_t rest[17];
        status = transfer(cla, rest, sizeof(rest), false, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
        if (!expecting_ack || get64(rest + 1) != id || get64(rest + 9) != acknowledged ||
            (rest[0] & ~(START_FLAG | END_FLAG))) return LAB_FAILURE(BPLIB_OS_ERROR, "unexpected_ack", rest[0]);
        *acked = true;
        return BPLIB_SUCCESS;
    }
    if (type != SEGMENT) return LAB_FAILURE(BPLIB_OS_ERROR, "unexpected_message", type);
    uint8_t header[9], length[8];
    status = transfer(cla, header, sizeof(header), false, timeout_ms);
    if (status != BPLIB_SUCCESS) return status;
    uint8_t flags = header[0];
    uint64_t segment_id = get64(header + 1);
#ifdef BPLIB_CONTACT_TRACE
    if ((flags & START_FLAG) && lab_ground_contact(cla->ContactId))
        BPLAB("ground_read", "xfer=%llu duplex=%u", (unsigned long long)segment_id, (unsigned)expecting_ack);
#endif
    if (flags & ~(START_FLAG | END_FLAG)) return BPLIB_OS_ERROR;
    if (flags & START_FLAG)
    {
        uint8_t extensions[4];
        if (cla->RxData) return LAB_FAILURE(BPLIB_BUF_LEN_ERROR, "unfinished_transfer", 0);
        status = wait_pending_space(cla);
        if (status != BPLIB_SUCCESS) return LAB_FAILURE(status, "ingress_wait", 0);
        status = transfer(cla, extensions, sizeof(extensions), false, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
        /* RFC 9174 5.2.5.1. The only supported transfer item is a
         * single fixed-size Transfer Length. Reject all other lists
         * before allocating a bundle or acknowledging any part. */
        cla->RxDeclaredLength = 0;
        if (get32(extensions))
        {
            uint8_t item[13];
            if (get32(extensions) != sizeof(item)) return BPLIB_UNIMPLEMENTED;
            status = transfer(cla, item, sizeof(item), false, timeout_ms);
            if (status != BPLIB_SUCCESS) return status;
            if (item[0] > 1 || item[1] || item[2] != 1 || item[3] || item[4] != 8)
                return BPLIB_UNIMPLEMENTED;
            cla->RxDeclaredLength = get64(item + 5);
            if (!cla->RxDeclaredLength || cla->RxDeclaredLength > cla->TransferMru ||
                cla->RxDeclaredLength > cla->MaxBundleSize) return BPLIB_BUF_LEN_ERROR;
        }
        cla->RxData = malloc(cla->MaxBundleSize);
        if (!cla->RxData) return BPLIB_NO_STOR_ERR;
        cla->RxSize = 0;
        cla->RxId = segment_id;
    }
    else if (!cla->RxData || segment_id != cla->RxId) return BPLIB_OS_ERROR;
    status = transfer(cla, length, sizeof(length), false, timeout_ms);
    if (status != BPLIB_SUCCESS) return status;
    uint64_t len = get64(length);
    if (len == 0 || len > cla->SegmentMru ||
        cla->RxSize > cla->TransferMru || len > cla->TransferMru - cla->RxSize ||
        len > cla->MaxBundleSize - cla->RxSize) return BPLIB_BUF_LEN_ERROR;
    if (cla->RxDeclaredLength)
    {
        uint64_t total = cla->RxSize + len; /* already bounded by the transfer MRU */
        if (total > cla->RxDeclaredLength ||
            ((flags & END_FLAG) != 0) != (total == cla->RxDeclaredLength))
            return BPLIB_BUF_LEN_ERROR;
    }
    status = transfer(cla, cla->RxData + cla->RxSize, (size_t)len, false, timeout_ms);
    if (status != BPLIB_SUCCESS) return status;
    cla->RxSize += (size_t)len;
    if (flags & END_FLAG)
    {
        if (cla->BeforeAcknowledge != NULL)
        {
            status = cla->BeforeAcknowledge(cla->RxData, cla->RxSize);
            if (status != BPLIB_SUCCESS) return LAB_FAILURE(status, "before_ack", status);
        }
        BPLib_TCPCLA_Pending_t *pending = malloc(sizeof(*pending));
        if (!pending) return BPLIB_NO_STOR_ERR;
        pending->data = cla->RxData;
        pending->size = cla->RxSize;
        pending->next = NULL;
        pending_lock(cla);
        if (cla->PendingTail) cla->PendingTail->next = pending;
        else cla->PendingHead = pending;
        cla->PendingTail = pending;
        cla->PendingCount++;
        pending_unlock(cla);
        cla->RxData = NULL;
    }
    return send_ack(cla, segment_id, flags, cla->RxSize, timeout_ms);
}

/** Pump the dispatcher until the expected transfer ACK arrives, processing inbound traffic in
 * the meantime. */
static BPLib_Status_t receive_ack(BPLib_TCPCLA_t *cla, uint64_t id, uint64_t acknowledged,
                                  uint32_t timeout_ms)
{
    bool acked = false;
    while (!acked)
    {
        BPLib_Status_t status = dispatch(cla, true, id, acknowledged, &acked, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
    }
    return BPLIB_SUCCESS;
}

/** Remove the oldest completed transfer without touching the socket or partial receive state.
 * A short caller buffer leaves the transfer available for a subsequent correctly sized read. */
static BPLib_Status_t take_pending(BPLib_TCPCLA_t *cla, void *bundle, size_t capacity, size_t *size)
{
    pending_lock(cla);
    BPLib_TCPCLA_Pending_t *pending = cla->PendingHead;
    if (!pending || pending->size > capacity)
    {
        BPLib_Status_t result = pending ? BPLIB_BUF_LEN_ERROR : BPLIB_CLA_TIMEOUT;
        pending_unlock(cla);
        return result;
    }
    cla->PendingHead = pending->next;
    if (!cla->PendingHead) cla->PendingTail = NULL;
    cla->PendingCount--;
#ifdef _WIN32
    WakeConditionVariable(&cla->PendingSpace);
#else
    pthread_cond_signal(&cla->PendingSpace);
#endif
    pending_unlock(cla);
    memcpy(bundle, pending->data, pending->size);
    *size = pending->size;
    free(pending->data);
    free(pending);
    return BPLIB_SUCCESS;
}

/** Dispatch frames with exclusive socket ownership until a complete transfer is available. */
static BPLib_Status_t receive_v4(BPLib_TCPCLA_t *cla, void *bundle, size_t capacity,
                                size_t *size, uint32_t timeout_ms)
{
    if (!cla->SessionReady) return BPLIB_APP_STATE_ERR;
    for (;;)
    {
        BPLib_Status_t status = take_pending(cla, bundle, capacity, size);
        if (status != BPLIB_CLA_TIMEOUT) return status;
        bool ignored;
        status = dispatch(cla, false, 0, 0, &ignored, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
    }
}

/** Read the four-byte STCP length prefix and one body, rejecting lengths outside the configured
 * or caller capacity. */
static BPLib_Status_t receive_stcp(BPLib_TCPCLA_t *cla, void *bundle, size_t capacity,
                                  size_t *size, uint32_t timeout_ms, bool ion)
{
    uint32_t wire_size;
    BPLib_Status_t status;
    unsigned remaining = ion ? 32 : 0;
    for (;;) {
        status = transfer(cla, &wire_size, sizeof(wire_size), false, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
        if (wire_size != 0 || !remaining) break;
        /* Keep the original deadline. The next prefix starts a fresh frame. */
        --remaining;
        cla->IoProgress = 0;
    }
    size_t len = ntohl(wire_size);
    if (!len || len > cla->MaxBundleSize || len > capacity)
        return BPLIB_BUF_LEN_ERROR;
    status = transfer(cla, bundle, len, false, timeout_ms);
    if (status == BPLIB_SUCCESS) *size = len;
    return status;
}

/** Initialize the platform lock and acquire the Winsock lifetime on Windows. */
static BPLib_Status_t init_lock(BPLib_TCPCLA_t *cla)
{
#ifdef _WIN32
    InitializeSRWLock(&cla->IoLock);
    InitializeSRWLock(&cla->PendingLock);
    InitializeConditionVariable(&cla->PendingSpace);
#else
    pthread_condattr_t attr;
    if (pthread_condattr_init(&attr) != 0) return BPLIB_OS_ERROR;
    int rc = pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
    if (!rc) rc = pthread_cond_init(&cla->PendingSpace, &attr);
    pthread_condattr_destroy(&attr);
    if (rc) return BPLIB_OS_ERROR;
    if (pthread_mutex_init(&cla->PendingLock, NULL) != 0)
    {
        pthread_cond_destroy(&cla->PendingSpace);
        return BPLIB_OS_ERROR;
    }
    if (pthread_mutex_init(&cla->IoLock, NULL) != 0)
    {
        pthread_mutex_destroy(&cla->PendingLock);
        pthread_cond_destroy(&cla->PendingSpace);
        return BPLIB_OS_ERROR;
    }
#endif
    return BPLIB_SUCCESS;
}

/** Split one bundle into negotiated TCPCLv4 segments and await the cumulative ACK after each
 * segment. */
static BPLib_Status_t send_v4(BPLib_TCPCLA_t *cla, const uint8_t *bundle,
                              size_t size, uint32_t timeout_ms)
{
    if (!cla->SessionReady) return BPLIB_APP_STATE_ERR;
    if ((uint64_t)size > cla->TransferMru) return BPLIB_BUF_LEN_ERROR;
    uint64_t id = cla->NextTransferId++;
#ifdef BPLIB_CONTACT_TRACE
    bool trace = lab_egress_contact(cla->ContactId);
    if (trace) BPLAB("orb_send", "xfer=%llu thread=%lu", (unsigned long long)id, (unsigned long)pthread_self());
#endif
    size_t offset = 0;
    do
    {
        size_t chunk = size - offset;
        if ((uint64_t)chunk > cla->SegmentMru) chunk = (size_t)cla->SegmentMru;
        bool first = offset == 0;
        bool last = offset + chunk == size;
        /* type + flags + transfer ID + (first-segment extension length) +
         * payload length. */
        size_t header_len = first ? 22u : 18u;
        uint8_t *frame = malloc(header_len + chunk);
        if (frame == NULL) return BPLIB_OS_ERROR;
        frame[0] = SEGMENT;
        frame[1] = (uint8_t)((first ? START_FLAG : 0) | (last ? END_FLAG : 0));
        put64(frame + 2, id);
        size_t length_offset = 10;
        if (first) { put32(frame + 10, 0); length_offset += 4; }
        put64(frame + length_offset, chunk);
        memcpy(frame + length_offset + 8, bundle + offset, chunk);
        BPLib_Status_t status = transfer(cla, frame, header_len + chunk, true, timeout_ms);
        free(frame);
        if (status != BPLIB_SUCCESS) return status;
        offset += chunk;
        status = receive_ack(cla, id, offset, timeout_ms);
        if (status != BPLIB_SUCCESS) return status;
#ifdef BPLIB_CONTACT_TRACE
        if (trace && last) BPLAB("orb_ack", "xfer=%llu thread=%lu", (unsigned long long)id, (unsigned long)pthread_self());
#endif
    } while (offset < size);
    return BPLIB_SUCCESS;
}

/** Return a borrowed static label for logging the configured protocol. */
const char *BPLib_TCPCLA_ProtocolName(BPLib_TCPCLA_Protocol_t protocol)
{
    return protocol == BPLib_TCPCLA_TCPCLV4 ? "tcpclv4" : "stcp";
}

/** Validate protocol settings and initialize a fresh adapter with no sockets or pending
 * transfers. */
BPLib_Status_t BPLib_TCPCLA_InitConfig(BPLib_TCPCLA_t *cla, size_t max_bundle_size,
                                       uint32_t contact_id, BPLib_TCPCLA_Protocol_t protocol,
                                       const char *node_id, uint64_t segment_mru,
                                       uint64_t transfer_mru, uint16_t keepalive_interval)
{
    if (cla == NULL || max_bundle_size == 0 || max_bundle_size > UINT32_MAX ||
        contact_id >= BPLIB_MAX_NUM_CONTACTS || protocol > BPLib_TCPCLA_TCPCLV4)
        return BPLIB_INVALID_CONFIG_ERR;
    if (transfer_mru == 0) transfer_mru = max_bundle_size;
    if (segment_mru == 0) segment_mru = transfer_mru < DEFAULT_SEGMENT_MRU ? transfer_mru : DEFAULT_SEGMENT_MRU;
    if (segment_mru > transfer_mru || transfer_mru > max_bundle_size ||
        (protocol == BPLib_TCPCLA_TCPCLV4 && (node_id == NULL || node_id[0] == '\0')))
        return BPLIB_INVALID_CONFIG_ERR;
    if (node_id && strlen(node_id) >= sizeof(cla->NodeId)) return BPLIB_INVALID_CONFIG_ERR;
    memset(cla, 0, sizeof(*cla));
    if (init_lock(cla) != BPLIB_SUCCESS) return BPLIB_OS_ERROR;
#ifdef _WIN32
    WSADATA wsa_data;
    if (WSAStartup(MAKEWORD(2, 2), &wsa_data) != 0) return BPLIB_OS_ERROR;
#endif
    cla->ListenFd = BPLIB_INVALID_SOCKET; cla->SocketFd = BPLIB_INVALID_SOCKET;
    cla->MaxBundleSize = max_bundle_size; cla->ContactId = contact_id;
    cla->Protocol = protocol; cla->SessionReady = false; cla->NextTransferId = 1;
    cla->SegmentMru = segment_mru; cla->TransferMru = transfer_mru;
    cla->ConfigSegmentMru = segment_mru; cla->ConfigTransferMru = transfer_mru;
    cla->ConfigKeepaliveInterval = keepalive_interval;
    cla->KeepaliveInterval = keepalive_interval; cla->NodeId[0] = '\0';
    if (node_id != NULL)
    {
        if (strlen(node_id) >= sizeof(cla->NodeId)) return BPLIB_INVALID_CONFIG_ERR;
        (void)strcpy(cla->NodeId, node_id);
    }
    return BPLIB_SUCCESS;
}

/** Initialize an adapter with the default STCP settings and caller-supplied size and contact. */
BPLib_Status_t BPLib_TCPCLA_Init(BPLib_TCPCLA_t *cla, size_t max_bundle_size,
                                 uint32_t contact_id)
{
    return BPLib_TCPCLA_InitConfig(cla, max_bundle_size, contact_id,
                                   BPLib_TCPCLA_STCP, NULL, 0, 0, 0);
}

/** Reset the failed wire session. Completed inbound transfers remain readable until
 * explicit lifecycle close; they may already have been acknowledged to the peer. */
static void close_unlocked(BPLib_TCPCLA_t *cla)
{
    if (cla == NULL) return;
    intptr_t socket_fd = cla->SocketFd;
    if (socket_fd != BPLIB_INVALID_SOCKET) bplib_socket_close(socket_fd);
    if (cla->ListenFd != BPLIB_INVALID_SOCKET && cla->ListenFd != socket_fd)
        bplib_socket_close(cla->ListenFd);
    cla->SocketFd = BPLIB_INVALID_SOCKET; cla->ListenFd = BPLIB_INVALID_SOCKET;
    cla->SessionReady = false;
    cla->SegmentMru = cla->ConfigSegmentMru;
    cla->TransferMru = cla->ConfigTransferMru;
    cla->KeepaliveInterval = cla->ConfigKeepaliveInterval;
    cla->NextTransferId = 1;
    free(cla->RxData); cla->RxData = NULL; cla->RxSize = 0; cla->RxDeclaredLength = 0;
}

/** Discard the completed FIFO only when its owner explicitly closes the contact. */
static void discard_pending(BPLib_TCPCLA_t *cla)
{
    pending_lock(cla);
    while (cla->PendingHead)
    {
        BPLib_TCPCLA_Pending_t *next = cla->PendingHead->next;
        free(cla->PendingHead->data); free(cla->PendingHead);
        cla->PendingHead = next;
    }
    cla->PendingTail = NULL; cla->PendingCount = 0;
    pending_unlock(cla);
}

/** Close transport resources while retaining a context that can reconnect. */
void BPLib_TCPCLA_Close(BPLib_TCPCLA_t *cla)
{
    if (!cla) return;
#ifdef _WIN32
    AcquireSRWLockExclusive(&cla->IoLock);
#else
    pthread_mutex_lock(&cla->IoLock);
#endif
    lab_close_event(cla, "explicit_close", 0, 0);
    close_unlocked(cla);
    discard_pending(cla);
    unlock(cla);
}

/** End a context lifetime by closing transport and releasing platform lock and socket-library
 * resources. */
void BPLib_TCPCLA_Destroy(BPLib_TCPCLA_t *cla)
{
    if (!cla) return;
    BPLib_TCPCLA_Close(cla);
#ifdef _WIN32
    WSACleanup();
#else
    pthread_mutex_destroy(&cla->IoLock);
    pthread_mutex_destroy(&cla->PendingLock);
    pthread_cond_destroy(&cla->PendingSpace);
#endif
}

/** Adopt an already connected socket after nonblocking configuration succeeds. The caller
 * retains ownership on failure. */
BPLib_Status_t BPLib_TCPCLA_Attach(BPLib_TCPCLA_t *cla, intptr_t socket_fd)
{
    if (cla == NULL || socket_fd == BPLIB_INVALID_SOCKET || cla->SocketFd != BPLIB_INVALID_SOCKET)
        return BPLIB_INVALID_CONFIG_ERR;
    if (!nonblocking((bplib_socket_t)socket_fd)) return BPLIB_OS_ERROR;
    cla->SocketFd = socket_fd;
    return BPLIB_SUCCESS;
}

/** Resolve the peer and try candidate addresses until a nonblocking connection succeeds or all
 * attempts fail. */
BPLib_Status_t BPLib_TCPCLA_Connect(BPLib_TCPCLA_t *cla, const char *host,
                                    uint16_t port, uint32_t timeout_ms)
{
    if (cla == NULL || host == NULL || cla->SocketFd != BPLIB_INVALID_SOCKET) return BPLIB_INVALID_CONFIG_ERR;
    char service[6]; (void)snprintf(service, sizeof(service), "%u", (unsigned)port);
    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    struct addrinfo *addresses = NULL;
    if (getaddrinfo(host, service, &hints, &addresses) != 0) return BPLIB_OS_ERROR;
    BPLib_Status_t status = BPLIB_OS_ERROR;
    for (struct addrinfo *address = addresses; address != NULL; address = address->ai_next)
    {
        bplib_socket_t fd = socket(address->ai_family, address->ai_socktype, address->ai_protocol);
        if (fd == BPLIB_INVALID_SOCKET) continue;
        if (!nonblocking(fd)) { bplib_socket_close(fd); continue; }
        int result = connect(fd, address->ai_addr, address->ai_addrlen);
        int connect_error = bplib_socket_last_error();
        if (result == BPLIB_SOCKET_ERROR && !bplib_socket_would_block(connect_error))
        { bplib_socket_close(fd); continue; }
        status = result == 0 ? BPLIB_SUCCESS : wait_fd(fd, POLLOUT, timeout_ms);
        if (status == BPLIB_SUCCESS)
        {
            int error = 0;
#ifdef _WIN32
            int error_len = sizeof(error);
#else
            socklen_t error_len = sizeof(error);
#endif
            if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &error_len) == 0 && error == 0)
            { enable_tcp_nodelay(fd); cla->SocketFd = fd; break; }
            status = BPLIB_OS_ERROR;
        }
        bplib_socket_close(fd);
    }
    freeaddrinfo(addresses);
    return cla->SocketFd != BPLIB_INVALID_SOCKET ? BPLIB_SUCCESS : status;
}

/** Bind and retain a nonblocking listener for the supplied local host, port, and backlog. */
BPLib_Status_t BPLib_TCPCLA_Listen(BPLib_TCPCLA_t *cla, const char *host,
                                   uint16_t port, int backlog)
{
    if (cla == NULL || host == NULL || cla->SocketFd != BPLIB_INVALID_SOCKET ||
        cla->ListenFd != BPLIB_INVALID_SOCKET || backlog <= 0)
        return BPLIB_INVALID_CONFIG_ERR;
    char service[6]; (void)snprintf(service, sizeof(service), "%u", (unsigned)port);
    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_flags = AI_PASSIVE;
    struct addrinfo *addresses = NULL;
    if (getaddrinfo(host, service, &hints, &addresses) != 0) return BPLIB_OS_ERROR;
    BPLib_Status_t status = BPLIB_OS_ERROR;
    for (struct addrinfo *address = addresses; address != NULL; address = address->ai_next)
    {
        bplib_socket_t fd = socket(address->ai_family, address->ai_socktype, address->ai_protocol);
        if (fd == BPLIB_INVALID_SOCKET) continue;
        int reuse = 1; (void)setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));
        if (bind(fd, address->ai_addr, address->ai_addrlen) == 0 && listen(fd, backlog) == 0)
        { cla->ListenFd = fd; status = BPLIB_SUCCESS; break; }
        bplib_socket_close(fd);
    }
    freeaddrinfo(addresses);
    return status;
}

/** Wait for one peer and attach it without starting a TCPCLv4 session; close the listener on
 * failure. */
BPLib_Status_t BPLib_TCPCLA_Accept(BPLib_TCPCLA_t *cla, uint32_t timeout_ms)
{
    if (cla == NULL || cla->ListenFd == BPLIB_INVALID_SOCKET ||
        cla->SocketFd != BPLIB_INVALID_SOCKET) return BPLIB_INVALID_CONFIG_ERR;
    BPLib_Status_t status = wait_fd(cla->ListenFd, POLLIN, timeout_ms);
    if (status != BPLIB_SUCCESS) { BPLib_TCPCLA_Close(cla); return status; }
    bplib_socket_t fd = accept((bplib_socket_t)cla->ListenFd, NULL, NULL);
    if (fd == BPLIB_INVALID_SOCKET || !nonblocking(fd))
    {
        if (fd != BPLIB_INVALID_SOCKET) bplib_socket_close(fd);
        BPLib_TCPCLA_Close(cla);
        return BPLIB_OS_ERROR;
    }
    enable_tcp_nodelay(fd);
    cla->SocketFd = fd;
    return BPLIB_SUCCESS;
}

/** Exchange contact headers and session initialization in active or passive order before
 * marking the transport ready. */
BPLib_Status_t BPLib_TCPCLA_SessionStart(BPLib_TCPCLA_t *cla, bool active, uint32_t timeout_ms)
{
    if (cla == NULL || cla->SocketFd == BPLIB_INVALID_SOCKET ||
        cla->Protocol != BPLib_TCPCLA_TCPCLV4)
        return BPLIB_INVALID_CONFIG_ERR;
    BPLib_Status_t status;
    begin_io(cla, timeout_ms);
    if (active)
    {
        uint8_t peer_contact[CONTACT_LEN];
        status = transfer(cla, (void *)contact, sizeof(contact), true, timeout_ms);
        if (status == BPLIB_SUCCESS) status = transfer(cla, peer_contact, sizeof(peer_contact), false, timeout_ms);
        if (status == BPLIB_SUCCESS && memcmp(peer_contact, contact, sizeof(contact)) != 0)
            status = BPLIB_OS_ERROR;
        if (status == BPLIB_SUCCESS) status = send_init(cla, timeout_ms);
        if (status == BPLIB_SUCCESS) status = receive_init(cla, timeout_ms);
    }
    else
    {
        uint8_t peer_contact[CONTACT_LEN];
        status = transfer(cla, peer_contact, sizeof(peer_contact), false, timeout_ms);
        if (status == BPLIB_SUCCESS && memcmp(peer_contact, contact, sizeof(contact)) != 0) status = BPLIB_OS_ERROR;
        if (status == BPLIB_SUCCESS) status = transfer(cla, (void *)contact, sizeof(contact), true, timeout_ms);
        if (status == BPLIB_SUCCESS) status = receive_init(cla, timeout_ms);
        if (status == BPLIB_SUCCESS) status = send_init(cla, timeout_ms);
    }
    cla->SessionReady = status == BPLIB_SUCCESS;
    if (status != BPLIB_SUCCESS) BPLib_TCPCLA_Close(cla);
    return status;
}

/** Borrow a nonempty encoded bundle for a serialized STCP or TCPCLv4 send. */
BPLib_Status_t BPLib_TCPCLA_Send(BPLib_TCPCLA_t *cla, const void *bundle,
                                 size_t size, uint32_t timeout_ms)
{
    if (cla == NULL || bundle == NULL || size == 0) return BPLIB_NULL_PTR_ERROR;
    lock(cla);
    if (cla->SocketFd == BPLIB_INVALID_SOCKET) { unlock(cla); return BPLIB_APP_STATE_ERR; }
    if (size > cla->MaxBundleSize || (cla->Protocol == BPLib_TCPCLA_TCPCLV4 && size > cla->TransferMru))
    { unlock(cla); return BPLIB_BUF_LEN_ERROR; }
#ifdef BPLIB_CONTACT_TRACE
    lab_reason = NULL; lab_detail = 0; lab_operation = "send";
#endif
    begin_io(cla, timeout_ms);
    BPLib_Status_t status;
    if (cla->Protocol == BPLib_TCPCLA_TCPCLV4) status = send_v4(cla, bundle, size, timeout_ms);
    else
    {
        uint32_t wire_size = htonl((uint32_t)size);
        status = transfer(cla, &wire_size, sizeof(wire_size), true, timeout_ms);
        if (status == BPLIB_SUCCESS) status = transfer(cla, (void *)bundle, size, true, timeout_ms);
    }
    status = finish_io(cla, status);
    unlock(cla);
    return status;
}

/** Try the dispatcher lock and receive one encoded bundle into caller storage; report zero
 * bytes on failure. */
static BPLib_Status_t receive_bundle(BPLib_TCPCLA_t *cla, void *bundle,
                                     size_t buffer_size, size_t *size, uint32_t timeout_ms,
                                     bool wait_when_idle, bool ion)
{
    if (cla == NULL || bundle == NULL || size == NULL) return BPLIB_NULL_PTR_ERROR;
    *size = 0;
    if (!try_lock(cla))
        return take_pending(cla, bundle, buffer_size, size);
    BPLib_Status_t queued = take_pending(cla, bundle, buffer_size, size);
    if (queued != BPLIB_CLA_TIMEOUT) { unlock(cla); return queued; }
    if (cla->SocketFd == BPLIB_INVALID_SOCKET) { unlock(cla); return BPLIB_APP_STATE_ERR; }
    if (!wait_when_idle)
    {
        struct pollfd pfd = {.fd = (bplib_socket_t)cla->SocketFd, .events = POLLIN};
#ifdef _WIN32
        int ready = WSAPoll(&pfd, 1, 0);
#else
        int ready = poll(&pfd, 1, 0);
#endif
        if (ready == 0 || (ready < 0 && bplib_socket_interrupted(bplib_socket_last_error())))
        {
            unlock(cla);
            return BPLIB_CLA_TIMEOUT;
        }
        if (ready < 0)
        {
            lab_close_event(cla, "idle_poll_error", bplib_socket_last_error(), BPLIB_OS_ERROR);
            close_unlocked(cla);
            unlock(cla);
            return BPLIB_OS_ERROR;
        }
    }
#ifdef BPLIB_CONTACT_TRACE
    lab_reason = NULL; lab_detail = 0; lab_operation = "receive";
#endif
    begin_io(cla, timeout_ms);
    BPLib_Status_t status = cla->Protocol == BPLib_TCPCLA_TCPCLV4 ?
        receive_v4(cla, bundle, buffer_size, size, timeout_ms) :
        receive_stcp(cla, bundle, buffer_size, size, timeout_ms, ion);
    status = finish_io(cla, status);
    unlock(cla);
    return status;
}

/** Receive into caller storage, allowing an idle session to wait up to its I/O budget. */
BPLib_Status_t BPLib_TCPCLA_Receive(BPLib_TCPCLA_t *cla, void *bundle,
                                    size_t buffer_size, size_t *size, uint32_t timeout_ms)
{
    return receive_bundle(cla, bundle, buffer_size, size, timeout_ms, true, false);
}

/** Opt in only for an ION STCP contact with a bounded read budget. */
BPLib_Status_t BPLib_TCPCLA_ReceiveIonStcp(BPLib_TCPCLA_t *cla, void *bundle,
                                          size_t capacity, size_t *size, uint32_t timeout_ms)
{
    if (size) *size = 0;
    if (!cla || !size || !bundle) return BPLIB_NULL_PTR_ERROR;
    if (!timeout_ms || cla->Protocol != BPLib_TCPCLA_STCP) return BPLIB_INVALID_CONFIG_ERR;
    return receive_bundle(cla, bundle, capacity, size, timeout_ms, true, true);
}

/** Return a timeout immediately on an idle session so BPNode can service other work.
 * A queued transfer or readable socket still uses the normal receive deadline. */
BPLib_Status_t BPLib_TCPCLA_TryReceive(BPLib_TCPCLA_t *cla, void *bundle,
                                       size_t buffer_size, size_t *size, uint32_t timeout_ms)
{
    return receive_bundle(cla, bundle, buffer_size, size, timeout_ms, false, false);
}
