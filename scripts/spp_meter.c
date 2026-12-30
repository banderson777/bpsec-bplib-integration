/* SPDX-License-Identifier: Apache-2.0
 * Linux test observer, only SPP metadata for connected packet links.
 * Record before submission and immediately after return from receive. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>

static int trace = -1;
/* Start the configured operation after initialization. */
__attribute__((constructor)) static void start(void)
{
    trace = open("spp.trace", O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (trace < 0) _exit(84);
}

/* Read the clock for the current operation. */
static uint64_t now(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) _exit(85);
    return t.tv_sec * 1000000000ULL + t.tv_nsec;
}

/* Collect a sample for later assertions. */
static ssize_t observe(int fd, const unsigned char *data, size_t available, ssize_t n,
                       uint64_t when, unsigned tx)
{
    int saved = errno;
    if (trace >= 0 && n > 6 && available >= 6 && data[0] == 0 && data[1] == 123 &&
        (data[2] & 192) == 192 && n == 7 + data[4] * 256 + data[5])
    {
        struct sockaddr_in local = {0};
        socklen_t size = sizeof(local);
        if (!getsockname(fd, (struct sockaddr *)&local, &size) && local.sin_family == AF_INET)
        {
            uint64_t row[] = {when, ntohs(local.sin_port), tx, (data[2] & 63) * 256u + data[3], n};
            if (write(trace, row, sizeof(row)) != sizeof(row)) _exit(86);
        }
    }
    errno = saved;
    return n;
}

/* Observe send calls while forwarding them to the system implementation. */
ssize_t send(int fd, const void *buf, size_t size, int flags)
{
    uint64_t t = now();
    ssize_t n = syscall(SYS_sendto, fd, buf, size, flags, NULL, 0);
    return observe(fd, buf, size, n, t, 1);
}

/* Observe writev calls while forwarding them to the system implementation. */
ssize_t writev(int fd, const struct iovec *iov, int count)
{
    uint64_t t = now();
    ssize_t n = syscall(SYS_writev, fd, iov, count);
    if (n <= 0 || !count) return n;
    return observe(fd, iov[0].iov_base, iov[0].iov_len, n, t, 1);
}

/* Observe recv calls while forwarding them to the system implementation. */
ssize_t recv(int fd, void *buf, size_t size, int flags)
{
    ssize_t n = syscall(SYS_recvfrom, fd, buf, size, flags, NULL, NULL);
    return observe(fd, buf, size, n, now(), 0);
}

/* Observe recvfrom calls while forwarding them to the system implementation. */
ssize_t recvfrom(int fd, void *buf, size_t size, int flags, struct sockaddr *from, socklen_t *len)
{
    ssize_t n = syscall(SYS_recvfrom, fd, buf, size, flags, from, len);
    return observe(fd, buf, size, n, now(), 0);
}
