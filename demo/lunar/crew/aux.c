// SPDX-License-Identifier: Apache-2.0
// Lunar cFE library and external-station adapter. One private descriptor per host.
#define _GNU_SOURCE
#include <endian.h>
#include <errno.h>
#include <openssl/crypto.h>

#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

enum { MAX_ROWS = 512, BODY = 12288 };
/* Represent one octet of encoded data. */
typedef unsigned char Byte;
static const Byte eid[] = {0,10,20,30,40,41,42,70,80,43,44,50,11,12,45,46,47,51,52};

/* Read a 64-bit wire value at the supplied offset. */
static uint64_t read64(const Byte *p)
{
    uint64_t v;
    memcpy(&v, p, sizeof v);
    return be64toh(v);
}

/* Store a 64-bit value in the outgoing record. */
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
/* Process one record in the scenario's application format. */
extern size_t lunar_record(Byte *, size_t, Byte, Byte, const Byte *, size_t);
#else
/* Order the supplied entries for the scenario's selection step. */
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

/* Return I/O state to the outduct once the exchange is complete. */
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

/* Handle the numeric endpoint in the scenario's IPN encoding. */
static Byte *ipn(Byte *p, Byte id, Byte service)
{
    memcpy(p, "\x82\x02\x82", 3);
    p = arg(p+3, 0, id);
    *p++ = service;
    return p;
}

#include "wire.h"
#ifdef SCENARIO
#include "agency_transport.h"
#endif
#include "custody.h"

/* Prepare the response to the received request. */
static int reply(int fd, const Byte *p, size_t len)
{
    return send(fd, p, len, MSG_NOSIGNAL) == (ssize_t)len;
}

/* Process the next request for the scenario service. */
static ssize_t request(int fd, Byte *p, size_t max)
{
    ssize_t n;
    do n = recv(fd, p, max, MSG_TRUNC); while (n < 0 && errno == EINTR);
    return n > 0 && (size_t)n <= max ? n : -1;
}

// The supervisor creates connected loopback TCP sockets in the isolated lab
// namespace. SCM_RIGHTS hands both ends to the native peers before the handshake.
static int take_socket(int control)
{
    Byte mark;
    union { struct cmsghdr hdr; Byte bytes[CMSG_SPACE(sizeof(int))]; } buf;
    struct iovec iov = {&mark, 1};
    struct msghdr msg = {.msg_iov=&iov, .msg_iovlen=1, .msg_control=buf.bytes,
                         .msg_controllen=sizeof buf.bytes};
    if (recvmsg(control, &msg, MSG_CMSG_CLOEXEC) != 1) return -1;
    struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
    if (!c || c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS ||
        c->cmsg_len != CMSG_LEN(sizeof(int))) return -1;
    int fd;
    memcpy(&fd, CMSG_DATA(c), sizeof fd);
    return fd;
}

static bool command(Worker *w, int fd, Byte *in, ssize_t n)
{
    Row row = {0};
    Byte out[LIMIT], wire[LIMIT];
    Byte cmd = in[0], local = w->config.node;
#ifdef FLIGHT
    // The scheduler cannot send a newly pinned offer or its custody signal
    // until every participant has returned a successful FULL commit barrier.
    if (cmd == 'G' && n == 1) {
        if (!sqlite3_get_autocommit(w->db) &&
            sqlite3_exec(w->db, "COMMIT", NULL, NULL, NULL) != SQLITE_OK) return false;
        return reply(fd, (Byte *)"K", 1);
    }
    if (strchr("SMTIPV", cmd) && sqlite3_get_autocommit(w->db) &&
        sqlite3_exec(w->db, "BEGIN IMMEDIATE", NULL, NULL, NULL) != SQLITE_OK) return false;
#endif
    if (cmd == 'U' && n == 1) {
        struct timespec cpu;
        if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu)) return false;
        put16(out, w->held);
        write64(out+2, cpu.tv_sec * 1000000000ULL + cpu.tv_nsec);
        write64(out+10, w->released);
        write64(out+18, w->delivered);
        return reply(fd, out, 26);
    }
    if (cmd == 'L' && n == 9) {
        int found = lookup(w, read64(in+1), &row, true);
        if (found < 0) return false;
        if (!found) return reply(fd, (Byte *)"E", 1);
        memcpy(out, &row.meta, META);
        put16(out+META, row.size);
        out[META+2] = row.peer;
        return reply(fd, out, META+3);
    }
#ifdef SCENARIO
    if ((cmd == 'S' || cmd == 'M' || cmd == 'T') && n > 2 && n <= BODY+2) {
        row.meta.destination = in[1];
        if (cmd == 'M') cmd = 'V';
        size_t len = (size_t)n-2;
        if (cmd == 'T') len = lunar_record(out+META+3, BODY, local, cmd, in+2, len);
        else memcpy(out+META+3, in+2, len);
#else
    if ((cmd == 'R' || cmd == 'T') && local != HOUSTON) {
        size_t len = lunar_record(out+META+3, BODY, local, cmd, in+1, n-1);
#endif
        if (!len || len > BODY) return false;
        if (w->held == get16(w->config.slots)) {
            memset(out, 0, META+3);
            out[0] = 'X';
        } else {
            if (!originate(w, &row, out+META+3, len, cmd)) return false;
            out[0] = row.state == 1 ? 'D' : 'Q';
            put16(out+1, row.size);
            memcpy(out+3, &row.meta, META);
        }
        return reply(fd, out, META+3+len);
    }
    if (n < 2 || !in[1] || in[1] >= NODES || in[1] == local) return false;
    Byte peer = in[1];
    Link *link = w->links[peer];
    if (cmd == 'H' && n == 2 && !link) {
        int tcp = take_socket(fd);
        if (tcp < 0) return false;
        w->links[peer] = connect_link(tcp, eid[local], eid[peer], local < peer);
        return w->links[peer] && reply(fd, (Byte *)"K", 1);
    }
#ifdef SCENARIO
    if (cmd=='Z' && n==6 && in[2]<=1 && in[3]>0 && in[3]<=LTP_EPP) {
        AgencyLink *a = &w->paths[peer][in[2]];
        if (a->kind) return false;
        a->kind=in[3];
        if (a->kind>=LTP) {
            if (!in[2]) {
                a->engine=eid[local];
                a->port=get16(in+4);
                return a->port && reply(fd,(Byte *)"K",1);
            }
            a->rx = a->kind==LTP ? BP_LtpOpen("127.0.0.1",0,"127.0.0.1",eid[peer]) :
                                  BP_LtpOpenEpp("127.0.0.1",0,"127.0.0.1",eid[peer]);
            if (!a->rx) return false;
            put16(out,BP_LtpPort(a->rx));
            return reply(fd,out,2);
        }
        a->fd=take_socket(fd);
        struct timeval timeout = {2,0};
        return a->fd>=0 &&
               !setsockopt(a->fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof timeout) &&
               !setsockopt(a->fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof timeout) &&
               reply(fd,(Byte *)"K",1);
    }
    if (!link && !(w->paths[peer][0].kind && w->paths[peer][1].kind)) return false;
#define SEND_OFFER(p, size) agency_send(&w->paths[peer][0],link,p,size)
#define READ_OFFER() agency_recv(&w->paths[peer][1],link,wire,sizeof wire)
#else
    if (!link) return false;
#define SEND_OFFER(p, size) transmit(link,p,size)
#define READ_OFFER() receive_link(link,wire,sizeof wire)
#endif
    if (cmd == 'I' && n == 2+META+HASH) {
        Meta m;
        memcpy(&m, in+2, META);
        if (!valid(&m)) return false;
        size_t size = READ_OFFER();
        Byte digest[HASH];
        if (!size || !SHA256(wire, size, digest) ||
            CRYPTO_memcmp(digest, in+2+META, HASH)) return false;
#ifdef FLIGHT
        /* Check received data through the flight decoder. */
        extern bool Agency_Check(Byte *, size_t, unsigned, unsigned);
        if (!Agency_Check(wire, size, eid[read64(m.id)>>48], eid[destination(&m)])) return false;
#endif
        int found = lookup(w, read64(m.id), &row, false);
        if (found < 0) return false;
        if (found) {
            if (peer != row.upstream || CRYPTO_memcmp(&m,&row.meta,META) ||
                CRYPTO_memcmp(digest,row.digest,HASH)) return false;
            out[0] = 'B'; // duplicate: replay the original durable CCS
        } else {
            if (w->held >= get16(w->config.slots)) return reply(fd, (Byte *)"X", 1);
            row.meta = m;
            memcpy(row.digest, digest, HASH);
            if (!accept_data(w, &row, peer, wire, size, out+5)) return false;
            out[0] = local == destination(&m) ? 'D' : 'Q';
        }
        put16(out+1, row.size);
        put16(out+3, row.ack_size);
        return reply(fd, out, 5+(out[0] == 'D' ? get16(m.length) : 0));
    }
#ifdef SCENARIO
    // The transparent router receives only the sealed bundle. Require the
    // returned encrypted bytes to match the durable, peer-pinned copy.
    if (cmd == 'E' && n > 10) {
        if (lookup(w, read64(in+2), &row, false) != 1 || row.state || row.peer != peer ||
            n-10 != row.size || CRYPTO_memcmp(row.wire,in+10,row.size)) return false;
        return SEND_OFFER(in+10,row.size) && reply(fd,(Byte *)"K",1);
    }
#endif
    if (n != 10) return false;
    uint64_t id = read64(in+2);
    if (lookup(w, id, &row, false) != 1) return false;
    if (cmd == 'P' && row.state == 0 && (!row.peer || row.peer == peer)) {
        if (!row.peer && !update(w, id, peer, false)) return false;
        return SHA256(row.wire, row.size, out) && reply(fd,out,HASH);
    }
#ifdef SCENARIO
    if (cmd == 'W' && row.state == 0 && row.peer == peer)
        return reply(fd,row.wire,row.size);
#endif
    if (cmd == 'F' && row.state == 0 && row.peer == peer)
        return SEND_OFFER(row.wire,row.size) && reply(fd,(Byte *)"K",1);
    if (cmd == 'A' && row.upstream == peer && row.ack_size)
        return SEND_OFFER(row.ack,row.ack_size) && reply(fd,(Byte *)"K",1);
    if (cmd == 'V') {
        size_t size = READ_OFFER();
        return size && release_data(w, &row, peer, wire, size) && reply(fd,(Byte *)"K",1);
    }
    return false;
}

/* Handle incoming exchanges until the service stops. */
static int serve(int fd)
{
    Worker w = {0};
    Byte in[LIMIT+1];
    ssize_t size = request(fd, in, LIMIT);
    int error = 1;
    if (size <= (ssize_t)sizeof(Config)) goto done;
    memcpy(&w.config, in, sizeof w.config);
    OPENSSL_cleanse(in, sizeof w.config);
    in[size] = 0;
    const char *path = (char *)in + sizeof w.config;
    if (!w.config.node || w.config.node >= NODES || get16(w.config.slots) < 1 ||
        get16(w.config.slots) > 2048 || *path != '/' || !open_store(&w,path)) goto done;
#ifdef SCENARIO
    const char *capacity = getenv("AGENCY_STORAGE_MIB");
    if (capacity) {
        unsigned long mib = strtoul(capacity,NULL,10);
        if (!mib || mib>1048576) goto done;
        char sql[96];
        snprintf(sql,sizeof sql,"PRAGMA max_page_count=%lu",mib*256);
        sqlite3_stmt *limit = NULL;
        bool set = sqlite3_prepare_v2(w.db,sql,-1,&limit,NULL)==SQLITE_OK &&
                   sqlite3_step(limit)==SQLITE_ROW &&
                   sqlite3_column_int64(limit,0)==(sqlite3_int64)(mib*256);
        sqlite3_finalize(limit);
        if (!set) goto done;
    }
#endif
    // Never raise the inherited priority. Keep workers below video without
    // making a synchronous chain of low-weight peers wait behind every decode.
    const char *setting = getenv("LUNAR_AUX_NICE");
    int increment = 2;
    if (setting) {
        if (setting[0] < '1' || setting[0] > '9') goto done;
        increment = setting[0] - '0';
        if (setting[1]) {
            if (increment != 1 || setting[1] < '0' || setting[1] > '9' || setting[2]) goto done;
            increment = 10 + setting[1] - '0';
        }
    }
    errno = 0;
    if (nice(increment) == -1 && errno) goto done;
#ifdef RUST_RECORDS
    const Byte ready = 'S';
#else
    const Byte ready = 'K';
#endif
#ifdef FLIGHT
    const char *identity = getenv("AGENCY_EID");
    if (!identity || strtoul(identity, NULL, 10) != eid[w.config.node]) goto done;
    const Byte flight[] = {'F',ready,eid[w.config.node]};
    if (!reply(fd, flight, sizeof flight)) goto done;
#else
    if (!reply(fd, &ready, 1)) goto done;
#endif
    while ((size = request(fd, in, LIMIT)) > 0) {
        if (!command(&w,fd,in,size)) {
            fprintf(stderr, "auxiliary node %u rejected command %02x (%s)\n",
                    w.config.node, in[0], sqlite3_errmsg(w.db));
            goto done;
        }
    }
    error = 0;
done:
    for (int i=1; i<NODES; ++i) if (w.links[i]) close_link(w.links[i]);
#ifdef SCENARIO
    for (int i=1;i<NODES;++i)
        for (int dir=0;dir<2;++dir) agency_close(&w.paths[i][dir]);
#endif
    if (w.db) sqlite3_close(w.db);
    OPENSSL_cleanse(&w, sizeof w);
    OPENSSL_cleanse(in, sizeof in);
    close(fd);
    return error;
}

#ifdef ADAPTER
/* Run the supporting scenario service and report failure to the caller. */
int main(void) { return serve(0); }
#else
/* Run the assigned contact or application task. */
static void *worker(void *arg)
{
    serve((int)(intptr_t)arg);
    return NULL;
}

/* Initialize the application before processing mission traffic. */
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
