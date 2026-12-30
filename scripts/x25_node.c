/* One Linux BPv7 worker for compare_x25.py. Descriptors belong to this process. */
#include "bplib_tcp_cla.h"
#include <bsl/BPSecLib_Private.h>
#include <bsl/dynamic/PublicInterfaceImpl.h>
#include <bsl/mock_bpa/agent.h>
#include <bsl/mock_bpa/decode.h>
#include <bsl/mock_bpa/encode.h>
#include <bsl/mock_bpa/log.h>
#include <syslog.h>
#include <endian.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "line %d failed %s\n", __LINE__, #test); exit(1); } } while (0)
enum { BATCH = 4194304, MIN_BYTES = 65536 };
static MockBPA_PrimaryBlock_t primary = {.version = 7, .crc_type = BSL_BUNDLECRCTYPE_16,
    .timestamp = {.bundle_creation_time = 850000000000}, .lifetime = 3600000};
static BPLib_TCPCLA_t rx, tx;

/** Read a Linux system-wide monotonic stamp or the process CPU clock. */
static uint64_t ns(clockid_t clock)
{
    struct timespec t;
    CHECK(clock_gettime(clock, &t) == 0);
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

/** Initialize the owned fields used by both codecs. */
static void init_primary(MockBPA_PrimaryBlock_t *p)
{
    BSL_HostEID_Init(&p->dest_eid);
    BSL_HostEID_Init(&p->src_node_id);
    BSL_HostEID_Init(&p->report_to_eid);
    BSL_Data_Init(&p->encoded);
}

/* Prepare the primary block for the unprotected test path. */
static void clear_primary(MockBPA_PrimaryBlock_t *p)
{
    BSL_HostEID_Deinit(&p->dest_eid);
    BSL_HostEID_Deinit(&p->src_node_id);
    BSL_HostEID_Deinit(&p->report_to_eid);
    BSL_Data_Deinit(&p->encoded);
}

/** Use the BSL BPv7 codecs for both CRC-protected blocks. */
static size_t encode(uint8_t *wire, size_t size, uint8_t *payload, uint64_t seq)
{
    QCBOREncodeContext enc;
    UsefulBufC result;
    MockBPA_CanonicalBlock_t block = {.blk_type = 1, .blk_num = 1,
        .crc_type = BSL_BUNDLECRCTYPE_16, .btsd = payload, .btsd_len = size};
    primary.timestamp.seq_num = seq;
    QCBOREncode_Init(&enc, (UsefulBuf){wire, size + 256});
    QCBOREncode_OpenArrayIndefiniteLength(&enc);
    CHECK(!bsl_mock_encode_primary(&enc, &primary));
    CHECK(!bsl_mock_encode_canonical(&enc, &block));
    QCBOREncode_CloseArrayIndefiniteLength(&enc);
    CHECK(QCBOREncode_Finish(&enc, &result) == QCBOR_SUCCESS && result.ptr == wire);
    return result.len;
}

/** Verify both CRCs, the fixed IPN route, sequence and every payload byte. */
static void validate(uint8_t *wire, size_t len, uint8_t *payload, size_t size, uint64_t seq)
{
    static const uint8_t route[] = {0x9f,0x89,7,0,1, 0x82,2,0x82,5,1, 0x82,2,0x82,1,1, 0x82,2,0x82,1,0};
    CHECK(len > sizeof(route) && !memcmp(wire, route, sizeof(route)));
    QCBORDecodeContext dec;
    MockBPA_PrimaryBlock_t p = {0};
    MockBPA_CanonicalBlock_t b = {0};
    init_primary(&p);
    QCBORDecode_Init(&dec, (UsefulBufC){wire, len}, QCBOR_DECODE_MODE_NORMAL);
    QCBORDecode_EnterArray(&dec, NULL);
    CHECK(!bsl_mock_decode_primary(&dec, &p));
    CHECK(!bsl_mock_decode_canonical(&dec, &b));
    QCBORDecode_ExitArray(&dec);
    CHECK(QCBORDecode_Finish(&dec) == QCBOR_SUCCESS);
    CHECK(p.timestamp.seq_num == seq && p.timestamp.bundle_creation_time == primary.timestamp.bundle_creation_time
          && p.lifetime == primary.lifetime && b.blk_type == 1 && b.blk_num == 1 && !b.flags
          && b.crc_type == BSL_BUNDLECRCTYPE_16 && b.btsd_len == size && !memcmp(b.btsd, payload, size));
    BSL_free(b.btsd);
    clear_primary(&p);
}

/** Hold one validated bundle on disk during a scheduled egress closure. */
static uint64_t hold(uint8_t *wire, size_t len)
{
    uint64_t deadline = ns(CLOCK_MONOTONIC) + 250000000;
    FILE *file = tmpfile();
    CHECK(file && fwrite(wire, 1, len, file) == len && !fflush(file) && !fdatasync(fileno(file)));
    CHECK(!fseek(file, 0, SEEK_SET));
    struct timespec until = {deadline / 1000000000, deadline % 1000000000};
    CHECK(!clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &until, NULL));
    uint64_t reopened = ns(CLOCK_MONOTONIC);
    CHECK(fread(wire, 1, len, file) == len && !fclose(file));
    return reopened;
}

/* Connect the selected endpoint to the test transport. */
static void attach(BPLib_TCPCLA_t *link, int fd, size_t cap)
{
    CHECK(fd >= 3 && BPLib_TCPCLA_Init(link, cap, 0) == BPLIB_SUCCESS);
    CHECK(BPLib_TCPCLA_Attach(link, fd) == BPLIB_SUCCESS);
}

/** Run one warm batch, synchronize with the driver and measure one transfer. */
int main(int argc, char **argv)
{
    CHECK(argc == 7);
    int node = atoi(argv[1]), pause_midway = atoi(argv[6]);
    size_t size = strtoul(argv[2], NULL, 10), count = strtoul(argv[3], NULL, 10);
    CHECK(node >= 1 && node <= 5 && size >= MIN_BYTES && size <= BATCH && !(BATCH % size));
    size_t width = BATCH / size, cap = size + 256;
    CHECK(count >= 2 * width && count <= 65536 && !(count % (2 * width)));
    if (node > 1) attach(&rx, atoi(argv[4]), cap);
    if (node < 5) attach(&tx, atoi(argv[5]), cap);
    mock_bpa_LogSetLeastSeverity(LOG_ERR);
    CHECK(!BSL_HostDescriptors_Set(MockBPA_Agent_Descriptors(NULL)));
    BSL_LibCtx_t ctx;
    CHECK(!BSL_API_InitLib(&ctx));
    init_primary(&primary);
    CHECK(!BSL_HostEID_DecodeFromText(&primary.dest_eid, "ipn:5.1"));
    CHECK(!BSL_HostEID_DecodeFromText(&primary.src_node_id, "ipn:1.1"));
    CHECK(!BSL_HostEID_DecodeFromText(&primary.report_to_eid, "ipn:1.0"));
    uint8_t *payload = malloc(BATCH), *wires = malloc(width * cap);
    uint64_t *times = calloc(count, sizeof(*times));
    size_t lengths[BATCH / MIN_BYTES];
    CHECK(payload && wires && times);
    for (size_t i = 0; i < BATCH; i++) payload[i] = (uint8_t)(31 * i + 17);
    uint64_t start_cpu = 0, encode_ns = 0, reopened = 0;
    for (size_t base = 0; base < count + width; base += width) {
        if (base == width) {
            puts("READY");
            CHECK(!fflush(stdout) && getchar() == '\n');
            start_cpu = ns(CLOCK_PROCESS_CPUTIME_ID);
        }
        uint64_t start = ns(CLOCK_MONOTONIC);
        if (node == 1) {
            for (size_t j = 0; j < width; j++) {
                uint64_t id = htobe64(base + j);
                memcpy(payload + j * size, &id, 8);
                lengths[j] = encode(wires + j * cap, size, payload + j * size, base + j);
            }
            if (base) encode_ns += ns(CLOCK_MONOTONIC) - start;
        }
        for (size_t j = 0; j < width; j++) {
            size_t seq = base + j;
            uint8_t *wire = wires + j * cap;
            if (node > 1) {
                CHECK(BPLib_TCPCLA_Receive(&rx, wire, cap, &lengths[j], 30000) == BPLIB_SUCCESS);
                uint64_t id = htobe64(seq);
                memcpy(payload, &id, 8);
                validate(wire, lengths[j], payload, size, seq);
                if (node == 3 && pause_midway && seq == width + count / 2)
                    reopened = hold(wire, lengths[j]);
            }
            if (base) times[seq - width] = node == 1 ? start : ns(CLOCK_MONOTONIC);
            if (node < 5) CHECK(BPLib_TCPCLA_Send(&tx, wire, lengths[j], 30000) == BPLIB_SUCCESS);
            if (node == 5 && !seq) {
                FILE *sample = fopen("sample", "wbx");
                CHECK(sample && fwrite(wire, 1, lengths[j], sample) == lengths[j] && !fclose(sample));
            }
        }
    }
    uint64_t cpu = ns(CLOCK_PROCESS_CPUTIME_ID) - start_cpu;
    printf("%" PRIu64 " %" PRIu64 " %" PRIu64 " 0\n", cpu, encode_ns, reopened);
    for (size_t i = 0; i < count; i++) printf("%" PRIu64 "\n", times[i]);
    if (node > 1) BPLib_TCPCLA_Destroy(&rx);
    if (node < 5) BPLib_TCPCLA_Destroy(&tx);
    free(payload);
    free(wires);
    free(times);
    clear_primary(&primary);
    CHECK(!BSL_API_DeinitLib(&ctx));
    BSL_HostDescriptors_Clear();
    return 0;
}
