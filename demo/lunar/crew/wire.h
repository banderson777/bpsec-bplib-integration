// SPDX-License-Identifier: Apache-2.0
// Mission profile: type 13 CTE #2 and RFC 9173 BCB #3 over payload #1.
// CCS uses a separate pairwise key, no CTE and BCB #2. No plaintext fallback.
#include <stdbool.h>
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <openssl/sha.h>
#include <sqlite3.h>

#ifdef RUST_RECORDS
/* Hold peer and transport state for one contact. */
typedef struct Link Link;
extern Link *connect_link(int, Byte, Byte, bool);
/* Serialize the current data extent and update send progress after submission. */
extern bool transmit(Link *, const Byte *, size_t);
/* Read the next framed unit from this connection. */
extern size_t receive_link(Link *, Byte *, size_t);
/* Release the connection after the exchange ends. */
extern void close_link(Link *);
#else
#include "bplib_tcp_cla.h"
/* Hold peer and transport state for one contact. */
typedef BPLib_TCPCLA_t Link;
/* Release the connection after the exchange ends. */
static void close_link(Link *link)
{
    BPLib_TCPCLA_Destroy(link);
    free(link);
}

/* Establish the outbound connection to the selected peer. */
static Link *connect_link(int fd, Byte node, Byte remote, bool active)
{
    (void)remote; // socket pairs are provisioned by the private supervisor
    Link *link = malloc(sizeof *link);
    char id[32];
    snprintf(id, sizeof id, "ipn:%u.0", node);
    if (!link || BPLib_TCPCLA_InitConfig(link, 16384, 0, BPLib_TCPCLA_TCPCLV4,
                                         id, 16384, 16384, 0) != BPLIB_SUCCESS) {
        free(link);
        close(fd);
        return NULL;
    }
    if (BPLib_TCPCLA_Attach(link, fd) != BPLIB_SUCCESS) close(fd);
    else if (BPLib_TCPCLA_SessionStart(link, active, 2000) == BPLIB_SUCCESS) return link;
    close_link(link);
    return NULL;
}

/* Serialize the current data extent and update send progress after submission. */
static bool transmit(Link *link, const Byte *p, size_t len)
{
    return BPLib_TCPCLA_Send(link, p, len, 2000) == BPLIB_SUCCESS;
}

/* Read the next framed unit from this connection. */
static size_t receive_link(Link *link, Byte *p, size_t cap)
{
    size_t size = 0;
    return BPLib_TCPCLA_Receive(link, p, cap, &size, 2000) == BPLIB_SUCCESS ? size : 0;
}
#endif

enum { HOUSTON = 11, LIMIT = BODY+384, HASH = 32 };
#ifdef SCENARIO
enum { NODES = 19, META = 20 };
#else
enum { NODES = 17, META = 19 };
#endif
/* Keep parsed metadata with the received application record. */
typedef struct {
    Byte kind, stamp[8], id[8], length[2];
#ifdef SCENARIO
    Byte destination;
#endif
} Meta;
_Static_assert(sizeof(Meta) == META, "unexpected ticket padding");

/* Decode a 16-bit field from the frame. */
static unsigned get16(const Byte *p) { return 256u*p[0]+p[1]; }
/* Write a 16-bit field to the outgoing frame. */
static void put16(Byte *p, unsigned n) { p[0] = n >> 8; p[1] = n; }

/* Read the current timestamp relative to the DTN epoch. */
static uint64_t dtn_now(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_REALTIME, &now)) return 0;
    return (now.tv_sec-946684800ULL)*1000 + now.tv_nsec/1000000;
}

/* Resolve the destination for this scenario message. */
static Byte destination(const Meta *m)
{
#ifdef SCENARIO
    return m->destination;
#else
    (void)m;
    return HOUSTON;
#endif
}

/* Check the record against the scenario wire format. */
static bool valid(const Meta *m)
{
    uint64_t stamp = read64(m->stamp), now = dtn_now();
    unsigned origin = read64(m->id) >> 48;
#ifdef SCENARIO
    Byte dest = destination(m);
    if (dest != 11 && dest != 17 && dest != 18) return false;
    if (m->kind != 'T' && m->kind != 'S' && m->kind != 'V') return false;
#else
    if (origin == HOUSTON || (m->kind != 'R' && m->kind != 'T')) return false;
#endif
    return origin && origin < NODES && stamp && stamp <= now && now-stamp < 600000 &&
           get16(m->length) && get16(m->length) <= BODY;
}

// Scope 7 includes the serialized primary block and both block headers.
// BCB security source is the administrative EID of the encrypting node.
static size_t primary(Byte *start, const Meta *m, Byte source, Byte dest, bool signal)
{
    Byte *p = start;
    Byte service = !signal && m->kind == 'T' ? 2 : 0;
#ifdef SCENARIO
    if (!signal && m->kind != 'T') service = m->kind == 'S' ? 3 : 4;
#endif
    *p++ = 0x89;
    *p++ = 7;
    *p++ = service ? 0 : 2;
    *p++ = 1;
    p = ipn(p, eid[dest], service);
    p = ipn(p, eid[source], service);
    memcpy(p, "\x82\x01\x00\x82", 4);
    p = arg(p+4, 0, read64(m->stamp));
    p = arg(p, 0, read64(m->id));
    return finish(start, arg(p, 0, 600000)) - start;
}

/* Process the custody transfer extension for the current bundle. */
static Byte *cte(Byte *p, const Meta *m, Byte custodian)
{
    Byte data[40], *q = data;
    *q++ = 0x83;
    q = arg(q, 0, read64(m->id));
    q = arg(q, 0, eid[read64(m->id) >> 48]);
    q = ipn(q, eid[custodian], 0);
    Byte *start = p;
    memcpy(p, "\x86\x0d\x02\x00\x01", 5);
    p = arg(p+5, 64, q-data);
    memcpy(p, data, q-data);
    return finish(start, p+(q-data));
}

/* Construct a custody acceptance for the specified offer. */
static size_t acceptance(Byte *out, const Meta *m)
{
    memcpy(out, "\x82\x0d\xa1\x01\x81\x83", 6);
    Byte *p = arg(out+6, 0, eid[read64(m->id) >> 48]);
    p = arg(p, 0, read64(m->id));
    *p++ = 0x81;
    *p++ = 1;
    return p-out;
}

/* Identify the encoded regions used during bundle processing. */
typedef struct {
    Byte *iv, *tag, *payload;
    Byte aad[128];
    int aad_len, size;
} Layout;

// Construct a canonical template. Received bytes must match every fixed field.
static Layout layout(Byte *out, const Meta *m, Byte holder, Byte responder, size_t len)
{
    Layout l = {0};
    Byte *p = out, number = responder ? 2 : 3;
    Byte source = responder ? responder : read64(m->id) >> 48;
    *p++ = 0x9f;
    size_t n = primary(p, m, source, responder ? holder : destination(m), responder != 0);
    l.aad[0] = 7;
    memcpy(l.aad+1, p, n);
    Byte headers[] = {1,1,0,12,number,1};
    memcpy(l.aad+1+n, headers, sizeof headers);
    l.aad_len = n+7;
    p += n;
    if (!responder) p = cte(p, m, holder);
    Byte block[] = {0x85,12,number,1,0,0x58,0};
    memcpy(p, block, sizeof block);
    p += sizeof block;
    Byte *asb = p;
    memcpy(p, "\x81\x01\x02\x01", 4);
    p = ipn(p+4, eid[source], 0);
    memcpy(p, "\x83\x82\x01\x4c", 4);
    l.iv = p+4;
    p = l.iv+12;
    memcpy(p, "\x82\x02\x03\x82\x04\x07\x81\x81\x82\x01\x50", 11);
    l.tag = p+11;
    p = l.tag+16;
    asb[-1] = p-asb;
    memcpy(p, "\x85\x01\x01\x00\x00", 5);
    l.payload = arg(p+5, 64, len);
    l.payload[len] = 0xff;
    l.size = l.payload+len+1-out;
    return l;
}

/* Apply the selected protection operation to the record body. */
static bool crypt_body(Layout l, const Byte key[32], Byte *body, int len, bool seal)
{
    EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
    int n, last;
    Byte *out = seal ? l.payload : body;
    bool ok = ctx && (!seal || RAND_bytes(l.iv, 12) == 1) &&
        EVP_CipherInit_ex(ctx, EVP_aes_256_gcm(), NULL, key, l.iv, seal) == 1 &&
        EVP_CipherUpdate(ctx, NULL, &n, l.aad, l.aad_len) == 1 &&
        EVP_CipherUpdate(ctx, out, &n, seal ? body : l.payload, len) == 1 && n == len &&
        (seal || EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_TAG, 16, l.tag) == 1) &&
        EVP_CipherFinal_ex(ctx, out+n, &last) == 1 && !last &&
        (!seal || EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, 16, l.tag) == 1);
    EVP_CIPHER_CTX_free(ctx);
    if (!ok && !seal) OPENSSL_cleanse(body, len);
    return ok;
}

// The ticket arrives over a local inherited control descriptor. It carries
// no BP bytes. A digest pins the exact TCPCL transfer before relay admission.
static bool match_wire(Byte *out, Layout l, Byte *wire, size_t size, size_t len)
{
    if (size != (size_t)l.size) return false;
    memcpy(l.iv, wire+(l.iv-out), 12);
    memcpy(l.tag, wire+(l.tag-out), 16);
    memcpy(l.payload, wire+(l.payload-out), len);
    return CRYPTO_memcmp(out, wire, size) == 0;
}
