// SPDX-License-Identifier: Apache-2.0
// Lunar cFE library and external-station adapter. One private descriptor per host.
#define _GNU_SOURCE
#include <endian.h>
#include <errno.h>
#include <openssl/crypto.h>
#include <openssl/hmac.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

enum { MAX_ROWS = 512, BODY = 12288, META = 20, TAG = 32, LIMIT = BODY + 192 };
typedef unsigned char Byte;
static const Byte eid[] = {0,10,20,30,40,41,42,70,80,43,44,50,11,12};

static uint64_t read64(const Byte *p)
{
    uint64_t v;
    memcpy(&v, p, sizeof v);
    return be64toh(v);
}

static void write64(Byte *p, uint64_t v)
{
    v = htobe64(v);
    memcpy(p, &v, sizeof v);
}

// Emit canonical unsigned CBOR arguments, including byte-string and array lengths.
static Byte *arg(Byte *p, unsigned major, uint64_t n)
{
    if (n < 24) {
        *p++ = major + n;
    } else {
        unsigned width = n <= UINT8_MAX ? 1 : n <= UINT16_MAX ? 2 : n <= UINT32_MAX ? 4 : 8;
        *p++ = major + (width == 1 ? 24 : width == 2 ? 25 : width == 4 ? 26 : 27);
        while (width) *p++ = n >> (8 * --width);
    }
    return p;
}

#ifdef RUST_RECORDS
extern size_t lunar_record(Byte *, size_t, Byte, Byte, const Byte *, size_t);
#else
static int compare(const void *x, const void *y)
{
    return memcmp(x, y, 9);
}

// Input is big-endian (suit, sequence) tuples or five process counters.
static size_t lunar_record(Byte *out, size_t capacity, Byte node, Byte kind,
                           const Byte *data, size_t size)
{
    Byte *p = out;
    if (capacity < BODY) return 0;
    if (kind == 'T' && size == 40) {
        *p++ = 0x86;
        *p++ = node;
        for (unsigned i = 0; i < 5; ++i) {
            uint64_t n = read64(data + 8*i);
            if (i == 4 && n == UINT64_MAX) *p++ = 0xf6;
            else p = arg(p, 0, n);
        }
        return p - out;
    }
    if (kind != 'R' || !size || size % 9 || size > 9 * MAX_ROWS) return 0;
    Byte rows[MAX_ROWS][9];
    memcpy(rows, data, size);
    size_t count = size / 9;
    qsort(rows, count, 9, compare);
    memcpy(p, "\x82\x0e\xa1\x00\x80", 5);
    p += 5;
    // At most three entries and two nine-byte integers per observation.
    for (size_t i = 0; i < count;) {
        Byte suit = rows[i][0];
        if (suit < 10 || suit > 12) return 0;
        ++out[4];
        memcpy(p, "\x83\x82\x02\x82", 4);
        p += 4;
        *p++ = suit;
        *p++ = 0;
        uint64_t prev = read64(rows[i++] + 1), runs[MAX_ROWS*2] = {1};
        size_t used = 1;
        p = arg(p, 0, prev);
        while (i < count && rows[i][0] == suit) {
            uint64_t n = read64(rows[i++] + 1);
            if (n == prev) continue;
            if (n - prev == 1) ++runs[used-1];
            else {
                runs[used++] = n - prev - 1;
                runs[used++] = 1;
            }
            prev = n;
        }
        p = arg(p, 128, used);
        for (size_t j = 0; j < used; ++j) p = arg(p, 0, runs[j]);
    }
    return p - out;
}
#endif

static Byte *finish(Byte *first, Byte *p)
{
    *p++ = 0x42;
    *p++ = 0;
    *p++ = 0;
    uint16_t crc = 65535;
    while (first < p) {
        crc ^= *first++;
        for (int i = 0; i < 8; ++i) crc = (crc >> 1) ^ (crc & 1 ? 0x8408 : 0);
    }
    p[-2] = (Byte)(~crc >> 8);
    p[-1] = (Byte)~crc;
    return p;
}

static Byte *ipn(Byte *p, Byte id, Byte service)
{
    memcpy(p, "\x82\x02\x82", 3);
    p = arg(p+3, 0, id);
    *p++ = service;
    return p;
}

// Private link metadata binds origin, class, creation time, sequence and ADU length.
// Only the bytes between metadata and MAC are the BPv7 bundle.
static size_t frame(Byte *dst, const Byte *meta, const Byte *body, size_t len, const Byte *key)
{
    Byte service = meta[1] == 'R' ? 0 : 2;
    memcpy(dst, meta, META);
    Byte *p = dst + META;
    *p++ = 0x9f;
    Byte *start = p;
    *p++ = 0x89;
    *p++ = 7;
    *p++ = service ? 0 : 2;
    *p++ = 1;
    p = ipn(p, 50, service);
    p = ipn(p, eid[meta[0]], service);
    memcpy(p, "\x82\x01\x00\x82", 4);
    p = arg(p+4, 0, read64(meta+2));
    p = arg(p, 0, read64(meta+10));
    p = finish(start, arg(p, 0, 600000));
    start = p;
    memcpy(p, "\x86\x01\x01\x00\x01", 5);
    p = arg(p+5, 64, len);
    memcpy(p, body, len);
    p = finish(start, p+len);
    *p++ = 0xff;
    unsigned bytes = 0;
    if (!HMAC(EVP_sha256(), key, 32, dst, p-dst, p, &bytes) || bytes != TAG) return 0;
    return p - dst + TAG;
}

typedef struct {
    size_t len;
    Byte data[];
} Packet;

static int reply(int fd, const Byte *p, size_t len)
{
    return send(fd, p, len, MSG_NOSIGNAL) == (ssize_t)len;
}

static ssize_t request(int fd, Byte *p, size_t max)
{
    ssize_t n;
    do n = recv(fd, p, max, MSG_TRUNC); while (n < 0 && errno == EINTR);
    return n > 0 && (size_t)n <= max ? n : -1;
}

static int serve(int fd)
{
    Byte init[35], in[LIMIT+1], wire[LIMIT], response[BODY+3];
    if (request(fd, init, sizeof init) != sizeof init) goto invalid;
    Byte node = init[0];
    unsigned slots = init[1]*256 + init[2], head = 0, count = 0;
    if (!node || node >= sizeof eid || !slots || slots > 2048) goto invalid;
    Packet **queue = calloc(slots, sizeof *queue);
    if (!queue) goto invalid;
    uint64_t serial = 0;
    const Byte *key = init+3;
    errno = 0;
    if (nice(10) == -1 && errno) goto done;
    ssize_t size;
#ifdef RUST_RECORDS
    const Byte ready = 'S';
#else
    const Byte ready = 'K';
#endif
    if (!reply(fd, &ready, 1)) goto done;
    while ((size = request(fd, in, sizeof in)) > 0) {
        size_t n = size-1, len, adu;
        Byte cmd = in[0], *data = in+1;
        if (cmd == 'U' && !n) {
            struct timespec cpu;
            if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu)) goto done;
            response[0] = count >> 8;
            response[1] = count;
            write64(response+2, cpu.tv_sec * 1000000000ULL + cpu.tv_nsec);
            if (!reply(fd, response, 10)) goto done;
            continue;
        }
        if (cmd == 'P' && !n && count) {
            Packet *packet = queue[head];
            if (!reply(fd, packet->data, packet->len)) goto done;
            free(packet);
            head = (head+1) % slots;
            --count;
            continue;
        }
        if (cmd == 'I' && n > META+4+TAG) {
            adu = data[18]*256 + data[19];
            if (!data[0] || data[0] >= sizeof eid || data[0] == 11 ||
                (data[1] != 'T' && data[1] != 'R') || !adu || adu > BODY ||
                adu > n-META-4-TAG) goto done;
            // Reconstruct the complete canonical bundle, including both CRCs and MAC.
            // No received metadata or body is accepted until every byte matches.
            const Byte *body = data + n-TAG-4-adu;
            len = frame(wire, data, body, adu, key);
            if (len != n || CRYPTO_memcmp(wire, data, len)) goto done;
            memcpy(response+3, body, adu);
        } else if ((cmd == 'R' || cmd == 'T') && node != 11) {
            adu = lunar_record(response+3, BODY, node, cmd, data, n);
            if (!adu || adu > BODY) goto done;
            struct timespec now;
            if (clock_gettime(CLOCK_REALTIME, &now)) goto done;
            Byte meta[META] = {node,cmd};
            write64(meta+2, (now.tv_sec-946684800ULL)*1000 + now.tv_nsec/1000000);
            write64(meta+10, ++serial);
            meta[18] = adu >> 8;
            meta[19] = adu;
            len = frame(wire, meta, response+3, adu, key);
            if (!len) goto done;
        } else goto done;

        response[0] = 'D';
        if (node != 11) {
            response[0] = 'X';
            if (count < slots) {
                Packet *packet = malloc(sizeof *packet + len);
                if (packet) {
                    packet->len = len;
                    memcpy(packet->data, wire, len);
                    queue[(head+count++) % slots] = packet;
                    response[0] = 'Q';
                }
            }
        }
        response[1] = len >> 8;
        response[2] = len;
        if (!reply(fd, response, adu+3)) goto done;
    }
done:
    OPENSSL_cleanse(init, sizeof init);
    while (count) {
        free(queue[head]);
        head = (head+1) % slots;
        --count;
    }
    free(queue);
    close(fd);
    return 0;
invalid:
    OPENSSL_cleanse(init, sizeof init);
    close(fd);
    return 1;
}

#ifdef ADAPTER
int main(void) { return serve(0); }
#else
static void *worker(void *arg)
{
    serve((int)(intptr_t)arg);
    return NULL;
}

int32_t Lunar_Init(void)
{
    const char *value = getenv("LUNAR_AUX_FD");
    if (!value) return -1;
    char *end;
    long fd = strtol(value, &end, 10);
    if (*end || fd < 3 || fd > INT32_MAX) return -1;
    pthread_t thread;
    if (pthread_create(&thread, NULL, worker, (void *)(intptr_t)fd)) return -1;
    pthread_detach(thread);
    return 0;
}
#endif
