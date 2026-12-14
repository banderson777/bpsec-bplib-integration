/* Match rust-rewrite/examples/stcp_chain.rs using the native STCP adapter. */
#include "bplib_tcp_cla.h"
#include <arpa/inet.h>
#include <endian.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static BPLib_TCPCLA_t tx[4], rx[4];
static size_t bytes;
static uint64_t count;
static struct timespec finish;

/** Terminate this standalone benchmark on any failed transport or worker invariant. */
static void require(int ok, const char *op)
{
    if (!ok) {
        fprintf(stderr, "%s failed\n", op);
        exit(1);
    }
}

/** Create one loopback connection, handing socket ownership to its two adapters. */
static void link_pair(int i)
{
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(addr);
    int server = socket(AF_INET, SOCK_STREAM, 0);
    int client = socket(AF_INET, SOCK_STREAM, 0);
    require(server >= 0 && client >= 0 && !bind(server, (void *)&addr, len) &&
            !listen(server, 1) && !getsockname(server, (void *)&addr, &len) &&
            !connect(client, (void *)&addr, len), "loopback");
    int peer = accept(server, NULL, NULL);
    close(server);
    require(peer >= 0 && BPLib_TCPCLA_Init(&tx[i], bytes, 0) == BPLIB_SUCCESS &&
            BPLib_TCPCLA_Init(&rx[i], bytes, 0) == BPLIB_SUCCESS &&
            BPLib_TCPCLA_Attach(&tx[i], client) == BPLIB_SUCCESS &&
            BPLib_TCPCLA_Attach(&rx[i], peer) == BPLIB_SUCCESS, "attach");
}

/** Send exactly one configured frame with a 30-second timeout on link i. */
static void send_frame(int i, void *frame)
{
    require(BPLib_TCPCLA_Send(&tx[i], frame, bytes, 30000) == BPLIB_SUCCESS, "send");
}

/** Receive in sequence on the assigned link. The last worker records completion
 * on the monotonic clock. The parent keeps the index alive through pthread_join. */
static void *forward(void *arg)
{
    int i = *(int *)arg;
    /* Frame sizes need not be multiples of eight. Decode only the prefix. */
    unsigned char *frame = malloc(bytes);
    require(frame != NULL, "allocate");
    for (uint64_t id = 0; id < count; ++id) {
        size_t len = 0;
        require(BPLib_TCPCLA_Receive(&rx[i], frame, bytes, &len, 30000) == BPLIB_SUCCESS &&
                len == bytes, "receive");
        uint64_t sequence;
        memcpy(&sequence, frame, sizeof(sequence));
        require(be64toh(sequence) == id, "sequence");
        if (i < 3) send_frame(i + 1, frame);
    }
    if (i == 3) clock_gettime(CLOCK_MONOTONIC, &finish);
    free(frame);
    return NULL;
}

/** Measure four STCP hops for a positive frame count and 8-byte to 16-MiB frames.
 * Arguments are trusted benchmark inputs. The first eight bytes carry the sequence. */
int main(int argc, char **argv)
{
    if (argc != 3) return 2;
    count = strtoull(argv[1], NULL, 10);
    bytes = strtoul(argv[2], NULL, 10);
    if (!count || bytes < 8 || bytes > 16777216) return 2;
    pthread_t threads[4];
    int index[] = {0, 1, 2, 3};
    struct timespec start;
    link_pair(0);
    clock_gettime(CLOCK_MONOTONIC, &start);
    for (int i = 0; i < 4; ++i) {
        if (i < 3) link_pair(i + 1);
        require(!pthread_create(&threads[i], NULL, forward, &index[i]), "worker");
    }
    unsigned char *frame = calloc(1, bytes);
    require(frame != NULL, "allocate");
    for (uint64_t id = 0; id < count; ++id) {
        uint64_t sequence = htobe64(id);
        memcpy(frame, &sequence, sizeof(sequence));
        send_frame(0, frame);
    }
    free(frame);
    for (int i = 0; i < 4; ++i) {
        require(!pthread_join(threads[i], NULL), "join");
        BPLib_TCPCLA_Destroy(&tx[i]);
        BPLib_TCPCLA_Destroy(&rx[i]);
    }
    double seconds = finish.tv_sec - start.tv_sec + (finish.tv_nsec - start.tv_nsec) * 1e-9;
    printf("%.2f MiB/s\n", (double)count * bytes / 1048576 / seconds);
}
