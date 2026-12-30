#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build only in a private, new peers directory under the XFS lab.
set -euo pipefail
umask 077
: "${T:?absolute lab root}" "${RUST_REPO:?Rust checkout}" "${IS:?ION sources}"
[[ "$T" = /* && -d "$T/base/src/BSL" && "$RUST_REPO" = /* && "$IS" = /* ]]
C=$(cd "$(dirname "$0")/.." && pwd)
cd "$T"
mkdir peers
cp -r "$C/integration" peers/
for name in BSL bplib bpnode; do ln -s "$T/base/src/$name" "peers/$name"; done
for name in scripts client-test demo; do ln -s "$C/$name" "peers/$name"; done
mkdir peers/rust
git -C "$RUST_REPO" ls-files -z | tar -C "$RUST_REPO" --null -T - -cf - | tar -xf - -C peers/rust
cd peers
# Lab-only port assignments. ION and HDTN use a configured return link.
# Bind data at the adjacent port. For an ION receiver, listen only to its
# reported output socket, use its input socket for sends and constrain
# random LTP IDs to the range representable at both ends.
python3 - <<'PY'
from pathlib import Path
for name,old,new in [('integration/bplib_ltp_cla.c','    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0)', '''    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(port - 1),
                                .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    if (bind(fd, (struct sockaddr *)&local, sizeof(local)) == 0 &&
        connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0)'''),
('rust/src/ltp.rs','let socket = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0))?;',
'let socket = UdpSocket::bind((Ipv4Addr::LOCALHOST, peer.port() - 1))?;')]:
 p=Path(name);s=p.read_text()
 assert s.count(old)==1,name
 p.write_text(s.replace(old,new))
PY

python3 - <<'PY'
from pathlib import Path
p=Path("integration/bplib_ltp_cla.c")
s=p.read_text().replace('static int transmit(int fd,', '''static struct sockaddr_in ion_peer;
static int transmit(int fd,''').replace('    struct msghdr msg = {.msg_iov = vec,', '''    if (!dest && ion_peer.sin_port) dest = &ion_peer;
    struct msghdr msg = {.msg_iov = vec,''').replace('initial(UINT32_MAX)', 'initial(getenv("LAB_ION_REPORT_PORT") ? INT32_MAX : UINT32_MAX)').replace('    if (bind(fd, (struct sockaddr *)&local, sizeof(local)) == 0 &&', '''    const char *report_port = getenv("LAB_ION_REPORT_PORT");
    if (report_port)
    {
        ion_peer = addr;
        addr.sin_port = htons((uint16_t)strtoul(report_port, NULL, 10));
    }
    if (bind(fd, (struct sockaddr *)&local, sizeof(local)) == 0 &&''')
p.write_text(s)
p=Path("rust/src/ltp.rs")
s=p.read_text()
# Patch the isolated lab copy only. Both serial and windowed senders now
# use SenderIo. Keep the connected socket filtered to the report source.
def replace_one(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit("unexpected Rust LTP adapter anchor: " + old)
    s = s.replace(old, new)

replace_one("initial(u32::MAX)?", 'initial(if std::env::var_os("LAB_ION_REPORT_PORT").is_some() {i32::MAX as u32} else {u32::MAX})?')
replace_one("socket.connect(sender.peer)?;", '''let mut reports = sender.peer;
                if let Ok(port) = std::env::var("LAB_ION_REPORT_PORT") {
                    reports.set_port(port.parse().expect("lab report port"));
                }
                socket.connect(reports)?;''')
# The loopback data port is one above the local bind, even on a cached
# socket. Keep raw segment assembly, length checks and retry logic intact.
s += '''
fn lab_send(socket: &UdpSocket, data: &[u8]) -> io::Result<usize> {
    if std::env::var_os("LAB_ION_REPORT_PORT").is_none() {
        return socket.send(data);
    }
    let port = socket.local_addr()?.port().checked_add(1)
        .ok_or(io::ErrorKind::InvalidInput)?;
    socket.send_to(data, (Ipv4Addr::LOCALHOST, port))
}
'''
replace_one("socket.send(packet)?", "lab_send(socket, packet)?")
replace_one("socket.send(&packet)?", "lab_send(socket, &packet)?")
replace_one("self.socket.send(&self.link.packet(header(kind, fields))?)?",
            "lab_send(&self.socket, &self.link.packet(header(kind, fields))?)?")
p.write_text(s)
PY
export CPATH="${JANSSON_HEADER:-/usr/include}:$MLIB" LD_LIBRARY_PATH="$T/base/src/BSL/build/default/src:$QCBOR/lib"
CFLAGS='-O2 -Wno-error=maybe-uninitialized -Wno-error=array-bounds -Wno-error=stringop-overread' cmake -S integration -B build -DCMAKE_PREFIX_PATH="$QCBOR" -DCFS_BUILD="$T/base/native/cfs" -DBPNODE_ENABLE_LTP=ON -DBPNODE_ENABLE_EPP=ON
cmake --build build -j4 --target mixed_cla_peer
cd rust;CARGO_TARGET_DIR="$T/peers/target" cargo build --release --locked --features ltp,epp --example mixed_cla_peer
cp "$T/peers/target/release/examples/mixed_cla_peer" "$T/peers/rpeer"
cd "$T"
cc -Wall -Werror -fPIC -shared -O2 -I"$C/integration" "$C"/integration/{ion_epp_provider,bplib_epp_cla}.c -o peers/build/ion_epp.so
sed 's|"/tmp/spp_loopback_fifo"|"../spp_loopback_fifo"|' "$IS/bpv7/spp/stub/spp_loopback_provider.c" >peers/spp.c
cc -shared -fPIC -O2 -pthread peers/spp.c -o peers/build/spp.so
cc -shared -fPIC -O2 -pthread "$IS/bpv7/file/stub/file_simple_provider.c" -o peers/build/file.so
