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
    struct msghdr msg = {.msg_iov = vec,''').replace('    return (id >> 1) + 1;', '''    return (id >> (getenv("LAB_ION_REPORT_PORT") ? 33 : 1)) + 1;''').replace('    if (bind(fd, (struct sockaddr *)&local, sizeof(local)) == 0 &&', '''    const char *report_port = getenv("LAB_ION_REPORT_PORT");
    if (report_port)
    {
        ion_peer = addr;
        addr.sin_port = htons((uint16_t)strtoul(report_port, NULL, 10));
    }
    if (bind(fd, (struct sockaddr *)&local, sizeof(local)) == 0 &&''')
p.write_text(s)
p=Path("rust/src/ltp.rs")
s=p.read_text().replace('    Ok((u64::from_ne_bytes(bytes) >> 1) + 1)', '''    let shift = if std::env::var_os("LAB_ION_REPORT_PORT").is_some() { 33 } else { 1 };
    Ok((u64::from_ne_bytes(bytes) >> shift) + 1)''')
# Bind/connect only on first use, but make the lab send adapter visible
# for both new and reused sockets. Leave unrelated functions untouched.
start=s.index('fn exchange(')
end=s.index('struct Block {', start)
body=s[start:end]
connect='        socket.connect(peer)?;'
ready='    let session = random_id()?;'
assert body.count(connect)==body.count(ready)==1
body=body.replace(connect, '''        let mut reports = peer;
        if let Ok(value) = std::env::var("LAB_ION_REPORT_PORT") {
            reports.set_port(value.parse::<u16>().expect("test report port"));
        }
        socket.connect(reports)?;''')
body=body.replace('socket.send(', 'send_lab(').replace(ready,
    '    let send_lab = |data: &[u8]| socket.send_to(data, peer);\n'+ready)
# Connected UDP receives from ION's report port. Keep sending raw LTP
# data and retries to its separate data port after the vectored refactor.
# The wrapped link has no split-port peer and retains its native path.
for part,retry in [("start..end","false"),("cp.clone()","true")]:
    original=f"link.send_data(&socket, &mut packet, &wire[{part}], {retry})?;"
    assert body.count(original)==1,original
    append="packet.extend_from_slice(&wire[start..end]);" if retry=="false" else ""
    body=body.replace(original, f"""if matches!(link, Link::Raw) {{
                    {append}
                    send_lab(&packet)?;
                }} else {{
                    {original}
                }}""")
s=s[:start]+body+s[end:]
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
