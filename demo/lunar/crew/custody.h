// SPDX-License-Identifier: Apache-2.0
// One database per mission node. Retain encrypted receipts through pass teardown
// so an upstream retry can recover its CCS without creating a second delivery.
typedef struct {
    Byte node, slots[2], data[NODES][32], signal[NODES][32];
} Config;

/* Own the worker state for one running instance. */
typedef struct {
    Config config;
#ifdef SCENARIO
    AgencyLink paths[NODES][2];
#endif
    Link *links[NODES];
    sqlite3 *db;
    uint64_t next;
    unsigned held, released, delivered;
} Worker;

/* Represent one managed SPP contact table entry. */
typedef struct {
    Meta meta;
    Byte wire[LIMIT], ack[256], digest[HASH];
    int size, ack_size, upstream, peer, state;
} Row;

/* Prepare a database query on the open custody store. */
static sqlite3_stmt *prepare(Worker *w, const char *sql, uint64_t id)
{
    sqlite3_stmt *s = NULL;
    if (sqlite3_prepare_v2(w->db, sql, -1, &s, NULL) != SQLITE_OK) return NULL;
    if (sqlite3_bind_parameter_count(s) && sqlite3_bind_int64(s, 1, id) != SQLITE_OK) {
        sqlite3_finalize(s);
        return NULL;
    }
    return s;
}

/* Read a binary record from the active statement. */
static bool read_blob(sqlite3_stmt *s, int i, void *out, int size)
{
    const void *p = sqlite3_column_blob(s, i);
    if (sqlite3_column_bytes(s, i) != size || (!p && size)) return false;
    if (size) memcpy(out, p, size);
    return true;
}

/* Open the persistent custody store before admitting data. */
static bool open_store(Worker *w, const char *path)
{
    Byte pin[HASH], saved[HASH];
    if (!SHA256((Byte *)&w->config, sizeof w->config, pin) ||
        sqlite3_open_v2(path, &w->db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE |
                         SQLITE_OPEN_NOFOLLOW, NULL) != SQLITE_OK) return false;
    const char *sql = "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;"
        "CREATE TABLE IF NOT EXISTS identity(k INTEGER PRIMARY KEY, pin BLOB NOT NULL);"
        "CREATE TABLE IF NOT EXISTS bundles(id INTEGER PRIMARY KEY,meta BLOB NOT NULL,"
        "wire BLOB NOT NULL,ack BLOB NOT NULL,digest BLOB NOT NULL,upstream INTEGER,"
        "peer INTEGER DEFAULT 0,state INTEGER NOT NULL CHECK(state IN (0,1,2)));";
    if (sqlite3_exec(w->db, sql, NULL, NULL, NULL) != SQLITE_OK) return false;
    sqlite3_stmt *s = prepare(w, "INSERT OR IGNORE INTO identity VALUES(1,?2)", 0);
    bool ok = s && sqlite3_bind_blob(s, 2, pin, HASH, SQLITE_STATIC) == SQLITE_OK &&
              sqlite3_step(s) == SQLITE_DONE;
    sqlite3_finalize(s);
    if (!ok) return false;
    uint64_t base = (uint64_t)w->config.node << 48;
    s = prepare(w, "SELECT (SELECT pin FROM identity WHERE k=1),"
                   "coalesce(max(CASE WHEN id BETWEEN ?1 AND ?1+281474976710655 THEN id END),?1),"
                   "sum(state=0),sum(state=1),sum(state=2) FROM bundles", base);
    ok = s && sqlite3_step(s) == SQLITE_ROW && read_blob(s, 0, saved, HASH) &&
         CRYPTO_memcmp(pin, saved, HASH) == 0;
    if (ok) {
        w->next = sqlite3_column_int64(s, 1)+1;
        w->held = sqlite3_column_int(s, 2);
        w->delivered = sqlite3_column_int(s, 3);
        w->released = sqlite3_column_int(s, 4);
    }
    sqlite3_finalize(s);
    return ok && w->held <= get16(w->config.slots);
}

// Standalone INSERTs auto-commit. Flight groups INSERTs behind a FULL barrier.
static bool commit(Worker *w, const Row *r)
{
    sqlite3_stmt *s = prepare(w, "INSERT INTO bundles(id,meta,wire,ack,digest,upstream,state)"
                             " VALUES(?1,?2,?3,?4,?5,?6,?7)", read64(r->meta.id));
    bool ok = s && sqlite3_bind_blob(s,2,&r->meta,META,SQLITE_STATIC) == SQLITE_OK &&
        sqlite3_bind_blob(s,3,r->wire,r->size,SQLITE_STATIC) == SQLITE_OK &&
        sqlite3_bind_blob(s,4,r->ack,r->ack_size,SQLITE_STATIC) == SQLITE_OK &&
        sqlite3_bind_blob(s,5,r->digest,HASH,SQLITE_STATIC) == SQLITE_OK &&
        sqlite3_bind_int(s,6,r->upstream) == SQLITE_OK &&
        sqlite3_bind_int(s,7,r->state) == SQLITE_OK && sqlite3_step(s) == SQLITE_DONE;
    sqlite3_finalize(s);
    if (ok) {
        if (r->state == 1) w->delivered++;
        else w->held++;
    }
    return ok;
}

// Return 1 for a validated row, 0 for absent and -1 on storage failure.
static int lookup(Worker *w, uint64_t id, Row *r, bool resume)
{
    sqlite3_stmt *s = prepare(w, resume ?
        "SELECT * FROM bundles WHERE state=0 AND id>?1 ORDER BY id LIMIT 1" :
        "SELECT * FROM bundles WHERE id=?1", id);
    if (!s) return -1;
    int rc = sqlite3_step(s), found = rc == SQLITE_DONE ? 0 : -1;
    if (rc == SQLITE_ROW) {
        r->size = sqlite3_column_bytes(s, 2);
        r->ack_size = sqlite3_column_bytes(s, 3);
        r->upstream = sqlite3_column_int(s, 5);
        r->peer = sqlite3_column_int(s, 6);
        r->state = sqlite3_column_int(s, 7);
        if (r->size > 0 && r->size <= LIMIT && r->ack_size >= 0 && r->ack_size <= 256 &&
            read_blob(s,1,&r->meta,META) && valid(&r->meta) &&
            read64(r->meta.id) == (uint64_t)sqlite3_column_int64(s,0) &&
            read_blob(s,2,r->wire,r->size) && read_blob(s,3,r->ack,r->ack_size) &&
            read_blob(s,4,r->digest,HASH)) found = 1;
    }
    sqlite3_finalize(s);
    return found;
}

/* Refresh route state before the next scheduling pass. */
static bool update(Worker *w, uint64_t id, int peer, bool release)
{
    sqlite3_stmt *s = prepare(w, release ?
        "UPDATE bundles SET state=2 WHERE id=?1 AND state=0 AND peer=?2" :
        "UPDATE bundles SET peer=?2 WHERE id=?1 AND state=0 AND peer=0", id);
    bool ok = s && sqlite3_bind_int(s,2,peer) == SQLITE_OK && sqlite3_step(s) == SQLITE_DONE &&
              sqlite3_changes(w->db) == 1;
    sqlite3_finalize(s);
    if (ok && release) {
        --w->held;
        ++w->released;
    }
    return ok;
}

/* Create a local offer and track it for acknowledgment. */
static bool originate(Worker *w, Row *r, Byte *body, size_t len, Byte kind)
{
    Byte node = w->config.node;
    r->meta.kind = kind;
    put16(r->meta.length, len);
    write64(r->meta.stamp, dtn_now());
    write64(r->meta.id, w->next++);
    if (!valid(&r->meta) || (read64(r->meta.id)>>48) != node) return false;
    Layout l = layout(r->wire, &r->meta, node, 0, len);
    r->size = l.size;
#ifdef SCENARIO
    // Distinct origin / MOC keys. Self telemetry is sealed and verified locally.
    Byte dest = destination(&r->meta);
    if (!crypt_body(l, w->config.data[dest], body, len, true)) return false;
    if (node == dest) {
        if (!crypt_body(l, w->config.data[node], body, len, false)) return false;
        r->state = 1;
    }
    return commit(w, r);
#else
    return crypt_body(l, w->config.data[node], body, len, true) && commit(w, r);
#endif
}

/* Handle incoming data under the configured custody policy. */
static bool accept_data(Worker *w, Row *r, Byte peer, Byte *wire, size_t size, Byte *plain)
{
    Byte node = w->config.node, src = read64(r->meta.id)>>48;
    unsigned len = get16(r->meta.length);
    Layout l = layout(r->wire, &r->meta, peer, 0, len);
    if (!match_wire(r->wire, l, wire, size, len)) return false;
    if (node == destination(&r->meta)) {
        if (!crypt_body(l, w->config.data[src], plain, len, false)) return false;
        r->size = l.size;
        r->state = 1;
    } else {
        // Replace only the hop-specific CTE. The relay holds no origin key.
        Layout next = layout(r->wire, &r->meta, node, 0, len);
        memcpy(next.iv, wire+(l.iv-r->wire), 12);
        memcpy(next.tag, wire+(l.tag-r->wire), 16);
        memcpy(next.payload, wire+(l.payload-r->wire), len);
        r->size = next.size;
    }
    r->upstream = peer;
    Byte signal[32];
    size_t bytes = acceptance(signal, &r->meta);
    Layout ack = layout(r->ack, &r->meta, peer, node, bytes);
    r->ack_size = ack.size;
    return crypt_body(ack, w->config.signal[peer], signal, bytes, true) && commit(w, r);
}

/* Process release of a previously retained custody offer. */
static bool release_data(Worker *w, Row *r, Byte peer, Byte *wire, size_t size)
{
    Byte expected[32], plain[32], canonical[256];
    size_t bytes = acceptance(expected, &r->meta);
    Layout l = layout(canonical, &r->meta, w->config.node, peer, bytes);
    return r->state == 0 && r->peer == peer && match_wire(canonical,l,wire,size,bytes) &&
           crypt_body(l, w->config.signal[peer], plain, bytes, false) &&
           CRYPTO_memcmp(expected, plain, bytes) == 0 && update(w,read64(r->meta.id),peer,true);
}
