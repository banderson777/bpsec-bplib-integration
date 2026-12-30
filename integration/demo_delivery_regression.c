/* Exercise real demo receipt/publication code without the cFS task runtime. */
#include "../bpnode/fsw/src/bpnode_demo.c"
#undef NDEBUG
#include <assert.h>

/* Inject file and directory sync errors at selected points. File writes,
 * renames, reads and all other syncs still use the host filesystem. */
static unsigned fail_file_at, starts, output_syncs;
static pthread_t caller;
static bool reject_start, reject_output;
/* Call the original pthread_create when the fault injector passes through. */
int __real_pthread_create(pthread_t *, const pthread_attr_t *, void *(*)(void *), void *);
/** Simulate an exhausted thread budget without skipping either required file sync. */
int __wrap_pthread_create(pthread_t *id, const pthread_attr_t *attr, void *(*fn)(void *), void *arg)
{
    ++starts;
    return reject_start ? EAGAIN : __real_pthread_create(id, attr, fn, arg);
}
static ino_t failing_directory;
static unsigned failures_left, injected_failures, skip_matching_syncs;
/* Call the original fsync when the fault injector passes through. */
int __real_fsync(int fd);
/* Call the original fdatasync when the fault injector passes through. */
int __real_fdatasync(int fd);
/** Inject an error at the selected directory sync while forwarding other calls unchanged. */
static int inject_sync(int fd, int (*real_sync)(int))
{
    /* Only the helper writes this counter. The caller observes it after sync completion. */
    if (!pthread_equal(caller, pthread_self()))
    {
        ++output_syncs;
        if (reject_output) { errno = EIO; return -1; }
        return real_sync(fd);
    }
    struct stat value;
    if (fail_file_at && fstat(fd, &value) == 0 && S_ISREG(value.st_mode) && --fail_file_at == 0)
    {
        errno = EIO;
        return -1;
    }
    if (failures_left && fstat(fd, &value) == 0 && S_ISDIR(value.st_mode) &&
        value.st_ino == failing_directory)
    {
        if (skip_matching_syncs) skip_matching_syncs--;
        else { failures_left--; injected_failures++; errno = EIO; return -1; }
    }
    return real_sync(fd);
}
/* Intercept fsync to exercise synchronization failure handling. */
int __wrap_fsync(int fd) { return inject_sync(fd, __real_fsync); }
/* Intercept fdatasync to exercise synchronization failure handling. */
int __wrap_fdatasync(int fd) { return inject_sync(fd, __real_fdatasync); }
/** Arm one sync failure for the inode of the specified directory. */
static void fail_directory(const char *path)
{
    struct stat value;
    assert(stat(path, &value) == 0 && S_ISDIR(value.st_mode));
    failing_directory = value.st_ino; failures_left = 1; skip_matching_syncs = 0;
}
/* A real stdio stream whose reader can fail only after the requested bytes.
 * Other fopen calls still use the real filesystem. This distinguishes an EOF
 * read error from a clean EOF, including the exact-capacity boundary. */
static struct { size_t length, position; bool read_error, close_error; unsigned closes; } probe;
static unsigned first_reads;
FILE *__real_fopen(const char *path, const char *mode);
/** Emit synthetic bytes, then report clean EOF or an injected read error. */
static ssize_t probe_read(void *cookie, char *buffer, size_t capacity)
{
    (void)cookie;
    if (probe.position == probe.length)
    {
        if (probe.read_error) { errno = EIO; return -1; }
        return 0;
    }
    size_t bytes = probe.length - probe.position;
    if (bytes > capacity) bytes = capacity;
    memset(buffer, 0xa5, bytes); probe.position += bytes;
    return bytes;
}
/** Record stream cleanup and return the configured close status. */
static int probe_close(void *cookie)
{
    (void)cookie; probe.closes++;
    if (probe.close_error) { errno = EIO; return -1; }
    return 0;
}
/** Serve the synthetic read probe by name; open all real paths normally. */
FILE *__wrap_fopen(const char *path, const char *mode)
{
    if (!strcmp(path, "receipts/000000-00000.adu") && !strcmp(mode, "rb")) ++first_reads;
    if (strcmp(path, "test-read-probe") == 0)
    {
        assert(strcmp(mode, "rb") == 0);
        cookie_io_functions_t callbacks = { .read = probe_read, .close = probe_close };
        return fopencookie(&probe, "r", callbacks);
    }
    return __real_fopen(path, mode);
}
/** Check bounded reads, overflow detection, and cleanup across read and close failures. */
static void read_failures(void)
{
    uint8_t bytes[8]; size_t length;
    /* Probe error after eight successfully read bytes must not be clean EOF. */
    memset(&probe, 0, sizeof(probe)); probe.length = 8; probe.read_error = true;
    assert(read_file("test-read-probe", bytes, sizeof(bytes), &length) != 0);
    assert(length == 8 && probe.closes == 1);
    for (size_t size = 0; size <= 9; ++size)
    {
        for (unsigned errors = 0; errors < 4; ++errors)
        {
            memset(&probe, 0, sizeof(probe)); probe.length = size;
            probe.read_error = errors & 1; probe.close_error = errors & 2;
            int result = read_file("test-read-probe", bytes, sizeof(bytes), &length);
            assert((result == 0) == (size <= sizeof(bytes) && errors == 0));
            assert(length == (size < sizeof(bytes) ? size : sizeof(bytes)));
            for (size_t i = 0; i < length; ++i) assert(bytes[i] == 0xa5);
            assert(probe.closes == 1);
        }
    }
}
/** Write one unsigned network-order field into the fixture ADU. */
static void put32(uint8_t *p, uint32_t value)
{
    p[0] = value >> 24; p[1] = value >> 16; p[2] = value >> 8; p[3] = value;
}
/** Build the selected part of a two-part BPD1 segment. */
static void record(uint8_t *data, unsigned part)
{
    memset(data, 0, 44);
    memcpy(data, "BPD1", 4);
    put32(data + 24, part); put32(data + 28, 2);
    put32(data + 32, 1); put32(data + 36, 4);
    memcpy(data + 40, part ? "EFGH" : "ABCD", 4);
}
/** Give a published file a known timestamp and capture its identity for replay checks. */
static struct stat stamp(const char *path)
{
    struct timespec times[2] = {{123456789, 0}, {123456789, 0}};
    struct stat value;
    assert(utimensat(AT_FDCWD, path, times, 0) == 0);
    assert(stat(path, &value) == 0);
    return value;
}
/** Assert that replay preserved the published inode, size, and modification time. */
static void unchanged(const char *path, struct stat before)
{
    struct stat after;
    assert(stat(path, &after) == 0);
    assert(after.st_ino == before.st_ino && after.st_size == before.st_size);
    assert(after.st_mtim.tv_sec == before.st_mtim.tv_sec && after.st_mtim.tv_nsec == before.st_mtim.tv_nsec);
}
/** Replay a prior process's offers without restoring any live custody. */
static void offer_history(void)
{
    BPLib_CT_Context_t ct = {0};
    sequence_id = 7;
    restore_offers(&ct);
    assert(offer_fd >= 0 && ct.ObserveOffer == remember_offer);
    ct.ObserveOffer(7, 0);
    ct.ObserveOffer(7, 63);
    ct.ObserveOffer(7, 64);
    ct.ObserveOffer(8, 0); /* Beyond the durable allocation watermark. */
    assert(!BPLib_CT_WasRetired(&ct, 7, 0));
    /* Damage a record and append an incomplete one. */
    assert(pwrite(offer_fd, "x", 1, OFFER_BYTES + 15) == 1);
    assert(pwrite(offer_fd, "x", 1, 4 * OFFER_BYTES) == 1);
    restore_offers(&ct);
    assert(BPLib_CT_WasRetired(&ct, 7, 0));
    assert(BPLib_CT_WasRetired(&ct, 7, 64));
    assert(!BPLib_CT_WasRetired(&ct, 7, 63));
    assert(!BPLib_CT_WasRetired(&ct, 7, 1));
    assert(!BPLib_CT_WasRetired(&ct, 8, 0));
    assert(!ct.CurrDbSize && !ct.BundleCountInCustody && !ct.SeqTreeRoot.root);
    for (unsigned i = 0; i <= OFFER_SLOTS; ++i) ct.ObserveOffer(7, 1000+i);
    struct stat st;
    assert(fstat(offer_fd, &st) == 0 && st.st_size == OFFER_SLOTS * OFFER_BYTES);
    memset(&ct, 0, sizeof(ct));
    restore_offers(&ct);
    assert(!BPLib_CT_WasRetired(&ct, 7, 1000));
    assert(BPLib_CT_WasRetired(&ct, 7, 1000+OFFER_SLOTS));
    assert(close(offer_fd) == 0);
    offer_fd = -1;
    sequence_id = 0;
    assert(unlink("custody-offers") == 0);
}

/** Exercise authenticated receipt and completion publication, injected sync failures, and
 * immutable replay. */
int main(void)
{
    caller = pthread_self();
    assert(unsetenv("BPNODE_DEMO_LTP") == 0);
    read_failures();
    char directory[] = "/tmp/bpnode-demo-delivery-XXXXXX";
    int original = open(".", O_RDONLY | O_DIRECTORY); assert(original >= 0);
    assert(mkdtemp(directory) && chdir(directory) == 0);
    offer_history();
    /* Simulate the producer publishing both files after the first gap probe. */
    assert(mkdir("input", 0700) == 0);
    assert(write_file("input/stream", "1", 1, "input") == 0);
    assert(!final_queue_gap("input/00000000.adu"));
    assert(write_file("input/00000000.adu", "1", 1, "input") == 0);
    assert(write_file("input/eof", "1", 1, "input") == 0);
    assert(!final_queue_gap("input/00000000.adu"));
    assert(final_queue_gap("input/00000001.adu"));
    assert(unlink("input/00000000.adu") == 0 && unlink("input/eof") == 0);
    assert(unlink("input/stream") == 0 && rmdir("input") == 0);
    assert(mkdir("receipts", 0700) == 0 && mkdir("output", 0700) == 0);
    uint8_t first[44], second[44], end[40] = {0}, bytes[40]; size_t length;
    record(first, 0); record(second, 1);
    /* An empty stream can close, but only with a consistent EOF record. */
    uint8_t empty_session[40] = {0}; memcpy(empty_session, "BPE1", 4);
    put32(empty_session + 20, 1);
    assert(deliver(empty_session, sizeof(empty_session)) != 0);
    assert(access("output/complete", F_OK) != 0);
    put32(empty_session + 20, 0);
    assert(deliver(empty_session, sizeof(empty_session)) == 0);
    assert(read_file("output/complete", bytes, sizeof(bytes), &length) == 0 &&
           length == sizeof(empty_session) && memcmp(bytes, empty_session, length) == 0);
    assert(unlink("output/complete") == 0);
    /* Failed receipt-directory sync must fail again on duplicate replay, even
     * while the segment remains incomplete. The same inode must survive retry. */
    fail_directory("receipts");
    assert(deliver(first, sizeof(first)) != 0 && failures_left == 0);
    struct stat receipt = stamp("receipts/000000-00000.adu");
    fail_directory("receipts");
    assert(deliver(first, sizeof(first)) != 0 && failures_left == 0);
    assert(deliver(first, sizeof(first)) == 0 && access("output/ground-000000.ts", F_OK) != 0);
    unchanged("receipts/000000-00000.adu", receipt);
    /* Output exists after failed directory sync. Replay must retry the sync
     * without rewriting/renaming an otherwise identical published segment. */
    fail_directory("output");
    assert(deliver(second, sizeof(second)) != 0 && failures_left == 0);
    struct stat retry_output = stamp("output/ground-000000.ts");
    fail_directory("output");
    assert(deliver(second, sizeof(second)) != 0 && failures_left == 0);
    assert(deliver(second, sizeof(second)) == 0);
    unchanged("output/ground-000000.ts", retry_output);
    assert(read_file("output/ground-000000.ts", bytes, sizeof(bytes), &length) == 0);
    assert(length == 8 && memcmp(bytes, "ABCDEFGH", 8) == 0);
    struct stat published = stamp("output/ground-000000.ts");
    assert(deliver(first, sizeof(first)) == 0 && deliver(second, sizeof(second)) == 0);
    unchanged("output/ground-000000.ts", published);
    memcpy(end, "BPE1", 4); put32(end + 20, 1); put32(end + 32, 1);
    fail_directory("output");
    skip_matching_syncs = 1; /* Validate/sync segment, then fail completion sync. */
    assert(deliver(end, sizeof(end)) != 0 && failures_left == 0);
    struct stat completed = stamp("output/complete");
    fail_directory("output");
    skip_matching_syncs = 1; /* Validate/sync segment, then fail completion sync. */
    assert(deliver(end, sizeof(end)) != 0 && failures_left == 0);
    assert(deliver(end, sizeof(end)) == 0); unchanged("output/complete", completed);
    assert(injected_failures == 6);
    fail_directory("receipts");
    assert(deliver(end, sizeof(end)) != 0 && failures_left == 0);
    assert(deliver(end, sizeof(end)) == 0);
    assert(injected_failures == 7);
    first[40] ^= 1; assert(deliver(first, sizeof(first)) != 0); first[40] ^= 1;
    unchanged("output/ground-000000.ts", published);
    /* Existing content, truncation, and extra suffix must fail without replacement. */
    /* Keep these damaged outputs inline. At -O2 GCC can pool an array
     * of string pointers with the BPNode worker addresses in .data.rel.ro.local.
     * Retaining that section pulls the cFS task runtime into this isolated test. */
    static const char bad[][10] = {"XBCDEFGH", "ABC", "ABCDEFGHI"};
    for (size_t i = 0; i < 3; ++i)
    {
        assert(write_file("output/ground-000000.ts", bad[i], strlen(bad[i]), "output") == 0);
        published = stamp("output/ground-000000.ts");
        assert(deliver(first, sizeof(first)) != 0);
        assert(deliver(end, sizeof(end)) != 0); /* Readable damaged output cannot complete. */
        unchanged("output/ground-000000.ts", published);
        unchanged("output/complete", completed);
        assert(unlink("output/complete") == 0);
        assert(deliver(end, sizeof(end)) != 0 && access("output/complete", F_OK) != 0);
        assert(write_file("output/complete", end, sizeof(end), "output") == 0);
        completed = stamp("output/complete");
    }
    assert(unlink("output/ground-000000.ts") == 0);
    assert(deliver(end, sizeof(end)) == 0); /* EOF can reconstruct missing output from receipts. */
    unchanged("output/complete", completed);
    assert(read_file("output/ground-000000.ts", bytes, sizeof(bytes), &length) == 0);
    assert(length == 8 && memcmp(bytes, "ABCDEFGH", 8) == 0);
    published = stamp("output/ground-000000.ts");
    /* A readable output cannot substitute for missing or inconsistent receipts. */
    assert(unlink("receipts/000000-00001.adu") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    assert(write_file("receipts/000000-00001.adu", second, sizeof(second), "receipts") == 0);
    second[35] = 2; /* Authenticated-record metadata must agree with EOF. */
    assert(write_file("receipts/000000-00001.adu", second, sizeof(second), "receipts") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    second[35] = 1;
    assert(write_file("receipts/000000-00001.adu", second, sizeof(second), "receipts") == 0);
    assert(deliver(end, sizeof(end)) == 0);
    /* Validate the first receipt's count/session rather than trusting its filename. */
    put32(first + 28, 0);
    assert(write_file("receipts/000000-00000.adu", first, sizeof(first), "receipts") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    put32(first + 28, 65537);
    assert(write_file("receipts/000000-00000.adu", first, sizeof(first), "receipts") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    put32(first + 28, 2); first[4] ^= 1;
    assert(write_file("receipts/000000-00000.adu", first, sizeof(first), "receipts") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    first[4] ^= 1;
    assert(write_file("receipts/000000-00000.adu", first, sizeof(first), "receipts") == 0);
    assert(deliver(end, sizeof(end)) == 0);
    unchanged("output/ground-000000.ts", published);
    unchanged("output/complete", completed);
    assert(unlink("receipts/000000-00000.adu") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    assert(unlink("receipts/000000-00001.adu") == 0);
    assert(unlink("output/ground-000000.ts") == 0 && unlink("output/complete") == 0);
    /* Cross multiple block boundaries, including a final partial block.
     * Each EOF must read the first receipt exactly once and reject a
     * mismatched, short or extended publication before marking completion. */
    uint8_t large[40 + 4098];
    record(large, 0);
    put32(large + 28, 1);
    put32(large + 36, 4097);
    memset(large + 40, 0x5b, 4098);
    const char *destination = "output/ground-000000.ts";
    const char *single = "receipts/000000-00000.adu";
    /* Failure of either file sync must prevent publication. A synced
     * receipt can be retried after the output temporary file fails. */
    fail_file_at = 1;
    assert(deliver(large, 40 + 4097) != 0 && !fail_file_at);
    assert(access(single, F_OK) != 0 && access(destination, F_OK) != 0);
    fail_file_at = 2;
    assert(deliver(large, 40 + 4097) != 0 && !fail_file_at);
    assert(access(single, F_OK) == 0 && access(destination, F_OK) != 0);
    assert(unlink(single) == 0 && unlink("output/ground-000000.ts.tmp") == 0);
    /* Force failures on both sides of the overlap, independent of ordering. */
    assert(setenv("BPNODE_DEMO_LTP", "1", 1) == 0);
    /* The output is staged first. If it cannot be opened no worker
     * should start and neither final path may be published. */
    const char *staged = "output/ground-000000.ts.tmp";
    const char *pending = "receipts/000000-00000.adu.tmp";
    assert(mkdir(staged, 0700) == 0);
    assert(deliver(large, 40 + 4097) != 0 && starts == 0);
    assert(access(single, F_OK) != 0 && access(destination, F_OK) != 0);
    assert(rmdir(staged) == 0);
    assert(symlink("../untouched", pending) == 0);
    reject_start = true;
    fail_file_at = 2;
    assert(deliver(large, 40 + 4097) != 0 && !fail_file_at && starts == 1);
    assert(access("untouched", F_OK) != 0);
    assert(access(destination, F_OK) != 0 && unlink(single) == 0);
    assert(deliver(large, 40 + 4097) == 0 && starts == 2 && output_syncs == 0);
    assert(unlink(single) == 0 && unlink(destination) == 0);
    reject_start = false;
    assert(symlink("../untouched", staged) == 0);
    fail_file_at = 1;
    assert(deliver(large, 40 + 4097) != 0 && !fail_file_at && output_syncs == 1);
    assert(access("untouched", F_OK) != 0 && access(single, F_OK) != 0 && access(destination, F_OK) != 0);
    reject_output = true;
    assert(deliver(large, 40 + 4097) != 0 && output_syncs == 2);
    assert(access(single, F_OK) == 0 && access(destination, F_OK) != 0);
    reject_output = false;
    receipt = stamp(single);
    assert(deliver(large, 40 + 4097) == 0 && starts == 3);
    unchanged(single, receipt);
    assert(unlink(single) == 0 && unlink(destination) == 0);

    assert(deliver(large, 40 + 4097) == 0 && starts == 3 && output_syncs == 3);
    published = stamp(destination);
    assert(deliver(large, 40 + 4097) == 0 && starts == 3);
    unchanged(destination, published);
    assert(unlink(single) == 0 && unlink(destination) == 0);
    /* A blocked receipt can now overlap an in-flight output sync.
     * The borrowed fd must have been returned before deliver exits. */
    assert(mkdir(pending, 0700) == 0);
    assert(deliver(large, 40 + 4097) != 0 && starts == 3 && output_syncs == 4);
    assert(output_sync.fd < 0 && access(single, F_OK) != 0 && access(destination, F_OK) != 0);
    assert(rmdir(pending) == 0);
    /* Receipt barrier follows staging but precedes the final rename.
     * Neither failure path may be mistaken for successful delivery. */
    fail_directory("receipts");
    assert(deliver(large, 40 + 4097) != 0 && !failures_left);
    assert(access("output/ground-000000.ts.tmp", F_OK) == 0 && access(destination, F_OK) != 0);
    receipt = stamp(single);
    fail_directory("receipts");
    assert(deliver(large, 40 + 4097) != 0 && !failures_left && access(destination, F_OK) != 0);
    fail_directory("output");
    assert(deliver(large, 40 + 4097) != 0 && !failures_left);
    published = stamp(destination);
    fail_directory("receipts");
    assert(deliver(large, 40 + 4097) != 0 && !failures_left);
    fail_directory("output");
    assert(deliver(large, 40 + 4097) != 0 && !failures_left);
    assert(deliver(large, 40 + 4097) == 0);
    unchanged(single, receipt);
    unchanged(destination, published);
    large[40 + 1024] ^= 1;
    assert(write_file(destination, large + 40, 4097, "output") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    large[40 + 1024] ^= 1;
    assert(write_file(destination, large + 40, 4096, "output") == 0);
    assert(deliver(end, sizeof(end)) != 0);
    assert(write_file(destination, large + 40, 4098, "output") == 0);
    assert(deliver(end, sizeof(end)) != 0 && access("output/complete", F_OK) != 0);
    assert(write_file(destination, large + 40, 4097, "output") == 0);
    first_reads = 0;
    assert(deliver(end, sizeof(end)) == 0 && first_reads == 1);
    const char *archive = "output/videos/video-000001.ts";
    assert(archive_video(1, 0, 1) == 0);
    struct stat movie = stamp(archive);
    assert(archive_video(1, 0, 1) == 0);
    unchanged(archive, movie);
    large[40 + 4096] ^= 1;
    assert(write_file(archive, large + 40, 4097, "output/videos") == 0);
    assert(archive_video(1, 0, 1) != 0);
    assert(unlink(archive) == 0 && rmdir("output/videos") == 0);
    assert(unlink("receipts/000000-00000.adu") == 0);
    assert(unlink(destination) == 0 && unlink("output/complete") == 0);
    /* A valid zero-byte segment still has a receipt and a completed output. */
    record(first, 0); put32(first + 28, 1); put32(first + 36, 0);
    assert(deliver(first, 40) == 0 && deliver(end, sizeof(end)) == 0);
    assert(read_file("output/ground-000000.ts", bytes, sizeof(bytes), &length) == 0 && length == 0);
    assert(unlink("receipts/000000-00000.adu") == 0);
    assert(unlink("output/ground-000000.ts") == 0 && unlink("output/complete") == 0);
    /* Rebuild two files from retained receipts. A failed group barrier must
     * prevent EOF publication. On retry exactly one barrier precedes the
     * marker rename, so failing the second sync leaves the marker present. */
    record(first, 0);
    put32(first + 28, 1);
    put32(first + 32, 2);
    put32(end + 20, 2);
    put32(end + 32, 2);
    assert(write_file("receipts/000000-00000.adu", first, sizeof(first), "receipts") == 0);
    put32(first + 20, 1);
    assert(write_file("receipts/000001-00000.adu", first, sizeof(first), "receipts") == 0);
    fail_directory("output");
    assert(deliver(end, sizeof(end)) != 0 && !failures_left && access("output/complete", F_OK) != 0);
    assert(access("output/ground-000000.ts", F_OK) == 0 && access("output/ground-000001.ts", F_OK) == 0);
    fail_directory("output");
    skip_matching_syncs = 1;
    assert(deliver(end, sizeof(end)) != 0 && !failures_left && access("output/complete", F_OK) == 0);
    assert(deliver(end, sizeof(end)) == 0);
    assert(unlink("receipts/000000-00000.adu") == 0 && unlink("receipts/000001-00000.adu") == 0);
    assert(unlink("output/ground-000000.ts") == 0 && unlink("output/ground-000001.ts") == 0);
    assert(unlink("output/complete") == 0);
    assert(rmdir("receipts") == 0 && rmdir("output") == 0);
    assert(fchdir(original) == 0 && close(original) == 0 && rmdir(directory) == 0);
    puts("PASS: EOF/read/close error handling, directory-sync retry, validated completion, and immutable replay");
    assert(output_sync.started && starts == 3);
    BPNode_DemoStopSync();
    BPNode_DemoStopSync();
    assert(!output_sync.started && !begin_output_sync(-1));
    return 0;
}
