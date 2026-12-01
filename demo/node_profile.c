/* Included by profile_node_build.py in selected native Linux lab functions. */
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <time.h>
struct bp_profile_scope { const char *name; unsigned long long start; };

/* Timestamp stage boundaries with the process-wide monotonic clock. */
static unsigned long long bp_profile_now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (unsigned long long)t.tv_sec * 1000000000ULL + t.tv_nsec;
}

/* GCC invokes this on every normal return, including early error returns. */
static void bp_profile_finish(struct bp_profile_scope *scope)
{
    unsigned long long elapsed = bp_profile_now() - scope->start;
    const char *node = getenv("BPNODE_DEMO_NODE");
    if (!node) return;
    char line[160];
    int length = snprintf(line, sizeof(line), "BP_TIME %s %s %llu %llu\n",
                          node, scope->name, elapsed, scope->start);
    if (length > 0 && (size_t)length < sizeof(line)) {
        ssize_t written = write(STDERR_FILENO, line, (size_t)length);
        (void)written;
    }
}

/* Locate the end of one definite CBOR item in a bounded lab primary block.
 * A profile miss skips the timing key and never affects bundle processing. */
static inline int bp_profile_skip(const unsigned char *wire, size_t len, size_t *offset, unsigned depth)
{
    if (!depth || *offset >= len) return 0;
    unsigned head = wire[(*offset)++];
    unsigned kind = head >> 5;
    unsigned tag = head & 31;
    if (tag > 27) return 0;
    unsigned long long value = tag;
    if (tag >= 24) {
        size_t width = 1u << (tag - 24);
        if (width > len - *offset) return 0;
        value = 0;
        while (width--) value = (value << 8) | wire[(*offset)++];
    }
    if (kind == 0) return 1;
    if (kind == 2 || kind == 3) {
        if (value > len - *offset) return 0;
        *offset += (size_t)value;
        return 1;
    }
    if (kind != 4 || value > len - *offset) return 0;
    while (value--) if (!bp_profile_skip(wire, len, offset, depth - 1)) return 0;
    return 1;
}

/* Log a diagnostic fingerprint of the immutable primary at ingress or egress
 * entry. Limit parser work and exclude administrative records from data metrics. */
static inline void bp_profile_bundle(const char *stage, const void *data, size_t length,
                                     unsigned long long timestamp)
{
    const unsigned char *wire = data;
    const char *node = getenv("BPNODE_DEMO_NODE");
    if (!node || !wire || length < 4 || wire[0] != 0x9f || wire[2] != 7 ||
        wire[3] >= 24 || (wire[3] & 2)) return;
    size_t end = 1;
    if (!bp_profile_skip(wire, length < 512 ? length : 512, &end, 6)) return;
    unsigned long long hash = 14695981039346656037ULL;
    for (size_t i = 1; i < end; ++i) hash = (hash ^ wire[i]) * 1099511628211ULL;
    char line[160];
    int n = snprintf(line, sizeof(line), "BP_BUNDLE %s %s %016llx %llu\n", node, stage, hash, timestamp);
    if (n > 0 && (size_t)n < sizeof(line)) {
        ssize_t written = write(STDERR_FILENO, line, (size_t)n);
        (void)written;
    }
}
