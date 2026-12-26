# SPDX-License-Identifier: Apache-2.0
"""Exercise the exact native publication functions with injected directory failures."""
from pathlib import Path
import subprocess
import tempfile

HEADER = r"""#define _GNU_SOURCE
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <errno.h>
#include <assert.h>
#include <pthread.h>
#include <stdlib.h>
#include <fcntl.h>
#include <unistd.h>
#include <string.h>
#include <sys/stat.h>
static pthread_mutex_t file_lock = PTHREAD_MUTEX_INITIALIZER;
static char *fail_dir;
static int sync_dir(const char *path)
{
    if (fail_dir && !strcmp(path,fail_dir)) return -1;
    int fd=open(path,O_DIRECTORY|O_RDONLY);
    if(fd<0) return -1;
    int result=fsync(fd);
    return close(fd) || result ? -1 : 0;
}
"""
MAIN = r"""static int deliver_test(void) {
    uint8_t payload[45]={0}, previous[45];
    memcpy(payload+40,"hello",5);
    int result=deliver_single("receipts/r","output/o",payload,45,previous,45);
    assert(output_sync.fd==-1);
    return result;
}
int main(void) {
    assert(!mkdir("receipts",0700) && !mkdir("output",0700));
    assert(!mkdir("receipts/r.tmp",0700));
    assert(deliver_test() && !rmdir("receipts/r.tmp"));
    assert(!symlink("not-a-target","output/o"));
    assert(deliver_test() && !access("receipts/r",F_OK));
    struct stat info;
    assert(!lstat("output/o",&info) && S_ISLNK(info.st_mode));
    assert(!unlink("output/o") && !unlink("receipts/r"));
    fail_dir="receipts";
    assert(deliver_test() && access("output/o",F_OK));
    assert(!unlink("receipts/r"));
    fail_dir="output";
    assert(deliver_test());
    char buf[16];size_t n;
    assert(!read_file("output/o",buf,sizeof(buf),&n) && n==5 && !memcmp(buf,"hello",5));
    assert(!unlink("output/o") && !unlink("receipts/r"));
    fail_dir=NULL;
    assert(!deliver_test());
    assert(!read_file("output/o",buf,sizeof(buf),&n) && n==5 && !memcmp(buf,"hello",5));
    assert(!unlink("output/o") && !unlink("receipts/r"));
    BPNode_DemoStopSync();
    assert(!deliver_test());
    return 0;
}
"""


def main():
    """Compile a small driver without needing a cFS startup or a network."""
    src = (Path(__file__).resolve().parents[1]/'bpnode/fsw/src/bpnode_demo.c').read_text()
    reader = src[src.index('static int read_file('):src.index('/** Sync a directory entry')]
    worker = src[src.index('/* The demo delivers under file_lock'):src.index('\n#endif', src.index('static int deliver_single('))]
    with tempfile.TemporaryDirectory() as path:
        binary = Path(path)/'check'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-pthread',
                        '-x', 'c', '-', '-o', binary], input=HEADER+reader+worker+MAIN,
                       text=True, check=True)
        subprocess.run([binary], cwd=path, check=True, timeout=10)


if __name__ == '__main__':
    main()
