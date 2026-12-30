/* SPDX-License-Identifier: Apache-2.0
 * Linux benchmark only. Account for completed loopback socket writes.
 * The optional five-node trace retains LTP metadata only.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>

static int trace = -1, hops;

/* Start the configured operation after initialization. */
__attribute__((constructor)) static void start(void)
{
    if (!getenv("CLA_METER")) return;
    hops = getenv("LTP_HOPS") != NULL;
    trace = open("socket.bin", O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (trace < 0) _exit(91);
}

/* Record the current timing sample for later comparison. */
static uint64_t stamp(void)
{
    struct timespec t;
    if (!hops) return 0;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) _exit(92);
    return t.tv_sec * 1000000000ULL + t.tv_nsec;
}

/* Parse only the two session identifiers in a locally generated LTP header. */
static uint64_t number(const unsigned char **p, const unsigned char *end)
{
    uint64_t v = 0;
    while (*p < end && v <= (UINT64_MAX >> 7))
    {
        unsigned char c = *(*p)++;
        v = (v << 7) | (c & 127);
        if (!(c & 128)) return v;
    }
    _exit(93);
}

/* Update the recorded state for this observation. */
static ssize_t record(int fd, const struct sockaddr *addr, const void *data,
                      size_t size, ssize_t n, uint64_t time)
{
    if (trace < 0 || n <= 0) return n;
    int saved = errno;
    struct sockaddr_in peer = {0};
    socklen_t len = sizeof(peer);
    if (addr && addr->sa_family == AF_INET) peer = *(const struct sockaddr_in *)addr;
    else if (!addr) getpeername(fd, (struct sockaddr *)&peer, &len);
    if (peer.sin_family == AF_INET && peer.sin_addr.s_addr == htonl(INADDR_LOOPBACK))
    {
        uint64_t row[] = {n, time, ntohs(peer.sin_port), 0, 0, 0};
        if (hops)
        {
            const unsigned char *p = data;
            if (!p || !size) _exit(94);
            const unsigned char *end = p + size;
            row[3] = *p++;
            row[4] = number(&p, end);
            row[5] = number(&p, end);
        }
        size_t bytes = hops ? sizeof(row) : sizeof(*row);
        if (syscall(SYS_write, trace, row, bytes) != (ssize_t)bytes) _exit(95);
    }
    errno = saved;
    return n;
}

/* Observe sendto calls while forwarding them to the system implementation. */
ssize_t sendto(int fd, const void *data, size_t len, int flags,
               const struct sockaddr *dest, socklen_t size)
{
    uint64_t t = stamp();
    ssize_t n = syscall(SYS_sendto, fd, data, len, flags, dest, size);
    return record(fd, dest, data, len, n, t);
}

/* Observe send calls while forwarding them to the system implementation. */
ssize_t send(int fd, const void *data, size_t len, int flags)
{
    return sendto(fd, data, len, flags, NULL, 0);
}

/* Observe sendmsg calls while forwarding them to the system implementation. */
ssize_t sendmsg(int fd, const struct msghdr *msg, int flags)
{
    uint64_t t = stamp();
    ssize_t n = syscall(SYS_sendmsg, fd, msg, flags);
    if (n <= 0) return n;
    return record(fd, msg->msg_name, msg->msg_iov[0].iov_base, msg->msg_iov[0].iov_len, n, t);
}

/* Write the supplied bytes to the active stream and report the number consumed. */
ssize_t write(int fd, const void *data, size_t len)
{
    uint64_t t = stamp();
    return record(fd, NULL, data, len, syscall(SYS_write, fd, data, len), t);
}

/* Observe writev calls while forwarding them to the system implementation. */
ssize_t writev(int fd, const struct iovec *iov, int count)
{
    uint64_t t = stamp();
    ssize_t n = syscall(SYS_writev, fd, iov, count);
    if (n <= 0) return n;
    return record(fd, NULL, iov[0].iov_base, iov[0].iov_len, n, t);
}
