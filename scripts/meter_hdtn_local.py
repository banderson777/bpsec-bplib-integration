# SPDX-License-Identifier: Apache-2.0
"""Add length-only probes to a disposable Linux HDTN matrix build."""
from pathlib import Path
import sys

# Called only on IPC or local encapsulation paths. Each process owns a
# different working directory. No frame contents are saved.
HEADER = """
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <cstdlib>
namespace {
inline void CountLocalRelayBytes(unsigned long long bytes) {
    static auto total = []() -> unsigned long long* {
        int fd = open("local.bytes", O_RDWR | O_NOFOLLOW);
        if (fd < 0) std::abort();
        auto ptr = mmap(nullptr, sizeof(unsigned long long), PROT_READ | PROT_WRITE,
                        MAP_SHARED, fd, 0);
        close(fd);
        if (ptr == MAP_FAILED) std::abort();
        return static_cast<unsigned long long*>(ptr);
    }();
    __atomic_fetch_add(total, bytes, __ATOMIC_RELAXED);
}
}
"""


def instrument(root):
    """Count committed IPC transmissions and completed local stream receptions."""
    probes = [
        ('ltp/src/LtpIpcEngine.cpp',
         'm_myTxIpcControlPtr->m_circularIndexBuffer.CommitWrite();', 'p.bytesTransferred'),
        ('util/include/EncapAsyncDuplexLocalStream.h',
         'm_onFullEncapPacketReceivedCallback(m_receivedFullEncapPacket_swappable,',
         'uint64_t(decodedEncapPayloadSize) + decodedEncapHeaderSize')]
    changes = []
    for name, marker, value in probes:
        path = root/'common'/name
        source = path.read_text()
        if source.count(marker) != 1 or 'CountLocalRelayBytes' in source:
            raise ValueError(f'unexpected or already instrumented source: {path}')
        text = source.replace(marker, f'CountLocalRelayBytes({value});\n        {marker}')
        changes.append((path, text))
    for path, text in changes:
        path.write_text('#ifndef HDTN_LAB_LOCAL_BYTES\n#define HDTN_LAB_LOCAL_BYTES\n' +
                        HEADER + '#endif\n' + text)


if __name__ == '__main__':
    instrument(Path(sys.argv[1]))
