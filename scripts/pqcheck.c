/* Test only. Exchange a binary BPK1 package and compare the traffic key digest. */
#include "bpnode_pq.h"
#include <openssl/sha.h>
#include <stdio.h>
#include <string.h>

/** Test one provisioned session. With "send" write a binary packet to stdout,
 * otherwise consume exactly one from stdin. Emit only a comparison digest on
 * stderr. Return 0 on success, 1 on rejection or 2 on setup/output failure. */
int main(int argc, char **argv)
{
    unsigned char packet[PQ_SIZE], keys[96], session[16], digest[SHA256_DIGEST_LENGTH];
    int send = argc == 2 && strcmp(argv[1], "send") == 0;
    if (argc != 1 && !send)
        return 2;
    FILE *file = fopen("session", "rb");
    if (!file)
        return 2;
    int valid = fread(session, 1, sizeof(session), file) == sizeof(session) &&
                fgetc(file) == EOF && !ferror(file);
    if (fclose(file) || !valid)
        return 2;
    if (!send && (fread(packet, 1, sizeof(packet), stdin) != sizeof(packet) ||
                  getchar() != EOF || ferror(stdin)))
        return 1;
    if (BPNode_Package(send, session, packet, keys))
        return 1;
    if (send && (BPNode_CheckSavedPackage(session, packet) ||
                 fwrite(packet, 1, sizeof(packet), stdout) != sizeof(packet) || fflush(stdout)))
        return 2;
    if (!SHA256(keys, sizeof(keys), digest))
        return 2;
    for (size_t i = 0; i < sizeof(digest); ++i)
        fprintf(stderr, "%02x", digest[i]);
    fputc('\n', stderr);
    return 0;
}
