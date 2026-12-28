// SPDX-License-Identifier: Apache-2.0
#include <openssl/evp.h>
#include <openssl/provider.h>
#include <openssl/rand.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "failed at %d\n", __LINE__); exit(1); } } while (0)
// Lab reproducer only. Stage 0 supplies the detached tag before AAD, stage 1
// after AAD, and stage 2 after the payload. Keep the latter out of release gates.
int main(int argc, char **argv)
{
    CHECK(argc == 2 && strlen(argv[1]) == 1 && argv[1][0] >= '0' && argv[1][0] <= '2');
    int stage = atoi(argv[1]);
    CHECK(EVP_default_properties_is_fips_enabled(NULL));
    for (int k=0;k<2;k++) {
        EVP_CIPHER *cipher = EVP_CIPHER_fetch(NULL,k ? "AES-128-GCM" : "AES-256-GCM","fips=yes");
        CHECK(cipher && !strcmp(OSSL_PROVIDER_get0_name(EVP_CIPHER_get0_provider(cipher)), "fips"));
        unsigned char key[32], iv[16], aad[2]={0,1}, pt[64]={0}, ct[96]={0}, out[96]={0}, tag[16];
        CHECK(RAND_bytes(key,32)==1);
        for (int size=0;size<=64;size+=8) {
            CHECK(RAND_bytes(iv,16)==1);
            for (int enc=1;enc>=0;enc--) {
                EVP_CIPHER_CTX *ctx=EVP_CIPHER_CTX_new();
                int len=0, final=0;
                CHECK(ctx && EVP_CipherInit_ex(ctx,cipher,NULL,NULL,NULL,enc)==1);
                CHECK(EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_SET_IVLEN,16,NULL)==1);
                CHECK(EVP_CipherInit_ex(ctx,NULL,NULL,key,iv,enc)==1);
                if (!enc && stage==0) CHECK(EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_SET_TAG,16,tag)==1);
                CHECK(EVP_CipherUpdate(ctx,NULL,&len,aad,2)==1);
                if (!enc && stage==1) CHECK(EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_SET_TAG,16,tag)==1);
                CHECK(EVP_CipherUpdate(ctx,enc?ct:out,&len,enc?pt:ct,size)==1 && len==size);
                if (!enc && stage==2) CHECK(EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_SET_TAG,16,tag)==1);
                CHECK(EVP_CipherFinal_ex(ctx,(enc?ct:out)+len,&final)==1 && !final);
                if (enc) CHECK(EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_GET_TAG,16,tag)==1);
                else CHECK(!memcmp(pt,out,size));
                EVP_CIPHER_CTX_free(ctx);
            }
        }
        EVP_CIPHER_free(cipher);
    }
    return 0;
}
