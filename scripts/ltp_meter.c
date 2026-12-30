/* SPDX-License-Identifier: Apache-2.0
 * Linux-only measurement shim for the benchmark endpoints. Record successful
 * sends on the two loopback LTP paths. Never log key or payload bytes.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static int group_sync = -1;
static int output = -1, sync_output = -1, data_port;
static _Thread_local uint64_t last_ack;
static int sink_profile, late_ccs, reverse_report_port;

/* Record the current timing sample for later comparison. */
static uint64_t stamp(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) _exit(94);
    return ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}

/* Attribute only calls on the thread that sent the report ACK. Other
 * workers may be committing concurrently. Always execute the real sync. */
static int time_sync(int fd, int operation)
{
    uint64_t tag = last_ack;
    /* In a separate diagnostic run record receiver fsync only. Tag the
     * descriptor type without logging paths, keys or file contents. */
    if (sink_profile)
    {
        struct stat st;
        if (operation != SYS_fsync) return syscall(operation, fd);
        if (fstat(fd, &st)) _exit(96);
        tag = S_ISDIR(st.st_mode) ? 2 : S_ISREG(st.st_mode) ? 1 : 0;
        if (!tag) _exit(96);
    }
    if (group_sync < 0 && (!tag || sync_output < 0)) return syscall(operation, fd);
    uint64_t begin = stamp();
    int result = syscall(operation, fd);
    int saved = errno;
    uint64_t row[] = {tag, begin, stamp()};
    /* Optional all-thread events are stored on tmpfs. Never turn a
     * failed sync into a successful one or log any application bytes. */
    if (group_sync >= 0)
    {
        uint64_t event[] = {operation, begin, row[2], result != 0};
        if (write(group_sync, event, sizeof(event)) != sizeof(event)) _exit(95);
    }
    if (tag && sync_output >= 0 && write(sync_output, row, sizeof(row)) != sizeof(row)) _exit(95);
    errno = saved;
    return result;
}

/* Observe fsync calls while forwarding them to the system implementation. */
int fsync(int fd) { return time_sync(fd, SYS_fsync); }
/* Observe fdatasync calls while forwarding them to the system implementation. */
int fdatasync(int fd) { return time_sync(fd, SYS_fdatasync); }

/* Start the measurement log for this process. */
__attribute__((constructor)) static void init_meter(void)
{
    const char *port = getenv("METER_PORT");
    if (!port) return;
    data_port = atoi(port);
    const char *group_path = getenv("METER_GROUP_SYNC");
    if (group_path)
    {
        group_sync = open(group_path, O_WRONLY | O_APPEND | O_NOFOLLOW | O_CLOEXEC);
        if (group_sync < 0) _exit(93);
    }
    const char *node = getenv("BPNODE_DEMO_NODE");
    /* The destination sends data reports from the induct ten ports below
     * its reverse CCS target. Include these only for duplex accounting. */
    if (getenv("METER_BOTH") && data_port > 10)
        reverse_report_port = data_port - 10;
    late_ccs = getenv("METER_LATE_CCS") && node && node[0] == '5' && !node[1];
    sink_profile = getenv("METER_SINK_SYNCS") && node && node[0] == '5' && !node[1];
    output = open("tx.bin", O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    /* Keep optional sync probes off the filesystem being measured. */
    if (sink_profile && getenv("METER_SYNC_TRACE"))
        sync_output = open(getenv("METER_SYNC_TRACE"), O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    else
        sync_output = open("sync.bin", O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (output < 0 || sync_output < 0) _exit(93);
}

/* Update the recorded state for this observation. */
static void record(int fd, const struct sockaddr *addr, ssize_t sent, const unsigned char *bytes)
{
    if (sent <= 0 || output < 0) return;
    int saved = errno;
    struct sockaddr_in peer = {0}, local = {0};
    socklen_t size = sizeof(peer);
    if (addr && addr->sa_family == AF_INET) peer = *(const struct sockaddr_in *)addr;
    else if (!addr) getpeername(fd, (struct sockaddr *)&peer, &size);
    int dest = ntohs(peer.sin_port);
    if (dest != data_port)
    {
        size = sizeof(local);
        getsockname(fd, (struct sockaddr *)&local, &size);
    }
    if (peer.sin_addr.s_addr == htonl(INADDR_LOOPBACK) &&
        (dest == data_port || ntohs(local.sin_port) == data_port + 10 ||
         (reverse_report_port && ntohs(local.sin_port) == reverse_report_port)))
    {
        if (!bytes) _exit(94);
        uint64_t row[] = {stamp(), sent, *bytes, dest};
        if (dest == data_port && *bytes != 8) last_ack = *bytes == 9 ? row[0] : 0;
        if (write(output, row, sizeof(row)) != sizeof(row)) _exit(95);
    }
    errno = saved;
}

/* Observe sendmsg calls while forwarding them to the system implementation. */
ssize_t sendmsg(int fd, const struct msghdr *msg, int flags)
{
    /* Separate stress runs only. Delay the first reverse checkpoint after
     * authenticated completion. Timestamp the actual send below as usual. */
    if (late_ccs && msg->msg_iovlen && msg->msg_iov[0].iov_len &&
        *(const unsigned char *)msg->msg_iov[0].iov_base == 3 && !access("output/complete", F_OK))
    {
        struct timespec wait = {.tv_nsec = 40000000};
        while (nanosleep(&wait, &wait) && errno == EINTR) {}
        late_ccs = 0;
    }
    ssize_t n = syscall(SYS_sendmsg, fd, msg, flags);
    if (n > 0)
    {
        const unsigned char *bytes = NULL;
        for (size_t i = 0; i < msg->msg_iovlen; ++i)
            if (msg->msg_iov[i].iov_len) { bytes = msg->msg_iov[i].iov_base; break; }
        record(fd, msg->msg_name, n, bytes);
    }
    return n;
}

/* Observe sendto calls while forwarding them to the system implementation. */
ssize_t sendto(int fd, const void *buf, size_t len, int flags, const struct sockaddr *addr, socklen_t size)
{
    ssize_t n = syscall(SYS_sendto, fd, buf, len, flags, addr, size);
    record(fd, addr, n, buf);
    return n;
}

/* Observe send calls while forwarding them to the system implementation. */
ssize_t send(int fd, const void *buf, size_t len, int flags)
{
    return sendto(fd, buf, len, flags, NULL, 0);
}
