"""Run one confined AlmaLinux BPK1 trial with fresh endpoint-only keys."""

import argparse
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
import test_custody_edges as edges
from five_node import prepare, verify

os.umask(0o077)
os.environ.update(BPNODE_ALMA_CONFINED="1", BPNODE_TEST_SELINUX_DOMAIN="bpnode_t")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("stack", choices=["c", "rust"])
parser.add_argument(
    "mode",
    choices=["live", "gap", "setup-loss", "early-data", "rotate", "restart-pins"],
)
parser.add_argument("--mission", type=Path, required=True)
parser.add_argument(
    "--rust-bin", type=Path, help="Directory containing full_endpoint and custody_node"
)
parser.add_argument("--port", type=int, default=31000)
parser.add_argument("--segments", type=int, default=256)
args = parser.parse_args()
kind, mode, count, port = args.stack, args.mode, args.segments, args.port
rust = kind == "rust"
if rust and not args.rust_bin:
    parser.error("--rust-bin is required for Rust")
if count < 8 or not 1024 <= port <= 32761:
    parser.error("Use at least eight records and a confined port range")
if (
    not __debug__
    or Path("/proc/sys/crypto/fips_enabled").read_text().strip() != "1"
    or subprocess.check_output(["getenforce"]).strip() != b"Enforcing"
):
    parser.error("Requires FIPS, enforcing SELinux and enabled assertions")
base = args.rust_bin.resolve() if rust else None
root = Path(tempfile.mkdtemp(prefix=f"pqtrial-{kind}-{mode}-", dir=Path.home()))
print(root, flush=True)
subprocess.run(["chcon", "-t", "bpnode_lab_data_t", root], check=True)


def fixture(directory, build, segments, chunk):
    """Prepare deterministic 4096-byte segments."""
    for i in range(count):
        (segments / f"segment-{i:06}.ts").write_bytes(
            hashlib.shake_256(str(i).encode()).digest(4096)
        )
    prepare(directory, build, segments, chunk)


edges.prepare = fixture
lab = edges.Lab(root / "native", args.mission.resolve(), port, 150)
lab.output.mkdir(exist_ok=True)
expected = [p.read_bytes() for p in sorted(lab.inputs.glob("*.adu"))]
assert len(expected) == count + 1
source, sink = lab.runtime / "node1", lab.runtime / "node5"
os.environ["BPNODE_DEMO_SECURITY_PROFILE"] = "experimental-combined"
os.environ["BPNODE_DEMO_PQ"] = "1"
for path in [source / "video.key", sink / "video.key", lab.key]:
    path.unlink()


def provision(alg, key, pub):
    """Install a private key and the corresponding pinned peer key."""
    subprocess.run(["openssl", "genpkey", "-algorithm", alg, "-out", key], check=True)
    subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", pub], check=True)
    subprocess.run(["chcon", "-t", "bpnode_lab_key_t", key, pub], check=True)


provision("ML-DSA-65", source / "sign.pem", sink / "sign.pub")
provision("ML-KEM-768", sink / "kem.pem", source / "kem.pub")
clock = time.monotonic


def wait(predicate, seconds=150):
    """Check liveness while waiting for a transfer milestone."""
    limit = clock() + seconds
    while not predicate():
        for n, p in lab.nodes.items():
            if p.poll() != None:
                raise RuntimeError((n, p.returncode))
        if clock() > limit:
            raise TimeoutError(str(predicate))
        time.sleep(0.02)


def addr(n):
    """Resolve a loopback relay address."""
    return f"127.0.0.1:{port+n}"


def start(n):
    """Start a confined node and retain its observed SELinux context."""
    if not rust:
        lab.start(n, port=port + 1 if n == 5 and divert else port)
        return
    cwd = lab.runtime / f"node{n}"
    if n in (1, 5):
        cmd = [
            base / "full_endpoint",
            "source" if n == 1 else "sink",
            addr(2 if n == 1 else (6 if divert else 5)),
            str(count + 1),
        ]
    else:
        cmd = [base / "custody_node", "run", "store.db", addr(n), addr(n + 1)]
    with (lab.run / f"node{n}.log").open("ab") as log:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT)
    lab.nodes[n] = p
    wait(lambda: (cwd / ("ready" if n in (1, 5) else "store.db")).exists(), 10)
    time.sleep(0.06)
    context = Path(f"/proc/{p.pid}/attr/current").read_bytes().strip(b"\0\n").decode()
    assert context.split(":")[2] == "bpnode_t", context
    lab.evidence.setdefault("selinux_contexts", {}).setdefault(n, []).append(context)


def held(n):
    """Read durable custody IDs without changing the database."""
    if not rust:
        return lab.held(n)
    db = lab.runtime / f"node{n}/store.db"
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as c:
        return {
            x[0]
            for x in c.execute("select hex(id) from records where frame is not null")
        }


def received(i):
    """Check atomic segment publication."""
    return (lab.output / (f"ground-{i:06}.ts")).exists()


def drained():
    """Exclude only the Rust archival sink from pending custody."""
    return all(not held(n) for n in range(1, 5 if rust else 6))


def complete():
    """Check for the verified EOF marker."""
    return (lab.output / "complete").exists()


def cut_package(listener):
    """Interrupt a real last-hop control transfer before the signature arrives."""
    import socket
    import struct

    listener.settimeout(30)
    client, _ = listener.accept()
    with client, socket.create_connection(("127.0.0.1", port + 6), timeout=10) as peer:
        client.settimeout(10)
        if rust:
            header = edges.read_exact(client, 4)
            size = int.from_bytes(header, "big")
        else:
            edges.relay_handshake(client, peer)
            header = edges.read_exact(client, 22)
            msg, flags, _, ext, size = struct.unpack(">BBQIQ", header)
            assert (msg, flags, ext) == (1, 3, 0)
        assert 4485 < size <= 17000
        wire = edges.read_exact(client, size)
        packet = (source / "pq.source").read_bytes()[:4485]
        assert len(packet) == 4485 and packet in wire
        cut = wire.index(packet) + 1176
        peer.sendall(header + wire[:cut])
        peer.shutdown(socket.SHUT_WR)
        assert not peer.recv(1), "an incomplete frame was acknowledged"
        return dict(frame_bytes=size, cut_bytes=cut)


def no_plaintext(duration, retained):
    """Observe pending custody, no fallback and a live receiver throughout the delay."""
    deadline = clock() + duration
    while clock() < deadline:
        lab.no_delivery()
        assert not (sink / "pq.package").exists()
        assert retained <= held(4)
        assert all(p.poll() is None for p in lab.nodes.values())
        time.sleep(0.05)


def restart_sink():
    """Restart the receiver in its existing durable directory."""
    lab.stop(5)
    if rust:
        (sink / "ready").unlink(missing_ok=True)
    start(5)


def reject_restart(n, reason):
    """Require an explicit initialization failure before the node can send or accept data."""
    directory = lab.runtime / f"node{n}"
    if rust:
        (directory / "ready").unlink(missing_ok=True)
        command = [
            base / "full_endpoint",
            "source" if n == 1 else "sink",
            addr(2 if n == 1 else 5),
            str(count + 1),
        ]
        env = os.environ.copy()
        failure = (
            b"stale or invalid BPK1 source package"
            if n == 1
            else b"invalid BPK1 signature, identity or session"
        )
    else:
        command, env = edges.node_command(lab.runtime, n, port)
        env.update(_STDBUF_O="L", _STDBUF_E="L", BPNODE_DEMO_FEED_GATE="1")
        failure = b"Error initializing BPLib"
    log = lab.run / f"reject-{n}-{reason}.log"
    with log.open("wb") as out:
        proc = subprocess.Popen(
            command, cwd=directory, env=env, stdout=out, stderr=subprocess.STDOUT
        )
        try:
            wait(lambda: failure in log.read_bytes() or proc.poll() is not None, 10)
            assert failure in log.read_bytes(), log
            assert (
                not (directory / "ready").exists()
                and b" installed ML-KEM" not in log.read_bytes()
            )
            lab.no_delivery()
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def check_pins(info):
    """Try both stale key directions, stale sessions and mutated signatures in private state."""
    lab.stop(1)
    lab.stop(5)
    other = root / "alternate"
    other.mkdir()
    provision("ML-DSA-65", other / "sign.pem", other / "sign.pub")
    provision("ML-KEM-768", other / "kem.pem", other / "kem.pub")
    checks = []
    for n, directory, names in [
        (1, source, ["sign.pem", "kem.pub"]),
        (5, sink, ["sign.pub", "kem.pem"]),
    ]:
        for name in names:
            path = directory / name
            saved = root / ("saved-" + name)
            path.rename(saved)
            try:
                (other / name).rename(path)
                reject_restart(n, name)
                checks.append(f"{n}-{name}")
            finally:
                saved.replace(path)
        for name, offset in [
            ("session", 0),
            ("pq.source" if n == 1 else "pq.package", 4484),
        ]:
            path = directory / name
            original = path.read_bytes()
            changed = bytearray(original)
            changed[offset] ^= 1
            try:
                path.write_bytes(changed)
                reject_restart(n, name)
                checks.append(f"{n}-{name}")
            finally:
                path.write_bytes(original)
        if rust:
            (directory / "ready").unlink(missing_ok=True)
    info["rejections"] = checks
    start(5)
    start(1)


def qualify(info, listener):
    """Exercise first contact, staged trust rotation or a missing receiver package."""
    pkg = sink / "pq.package"
    if mode == "setup-loss":
        info.update(cut_package(listener))
        listener.close()
        retained = held(4)
        assert len(retained) == 1
        no_plaintext(3, retained)
        restart_sink()
    elif mode == "rotate":
        wait(lambda: len(held(4)) == 1, 30)
        retained = held(4)
        # Check the package actually names the newly provisioned keys.
        control = (source / "pq.source").read_bytes()
        for offset, name in [(24, "sign.pub"), (56, "kem.pub")]:
            der = subprocess.check_output(
                ["openssl", "pkey", "-pubin", "-in", fresh / name, "-outform", "DER"]
            )
            assert control[offset : offset + 32] == hashlib.sha256(der).digest()
        no_plaintext(3, retained)
        (fresh / "sign.pub").replace(sink / "sign.pub")
        restart_sink()
        no_plaintext(3, retained)
        (fresh / "kem.pem").replace(sink / "kem.pem")
        restart_sink()
    wait(lambda: pkg.exists() and drained(), 40)
    original = pkg.read_bytes()
    assert original == (source / "pq.source").read_bytes()[:4485]
    info["establish_s"] = clock() - t
    lab.no_delivery()
    if mode == "early-data":
        # Model an incomplete recipient restore. Hold back the durable package
        # while one actual encrypted data frame arrives at the recovered node.
        lab.stop(5)
        pkg.rename(root / "delayed")
        if rust:
            (sink / "ready").unlink(missing_ok=True)
        start(5)
        path = lab.inputs / "00000000.hold"
        path.rename(path.with_suffix(".adu"))
        wait(lambda: len(held(4)) == 1, 30)
        no_plaintext(3, held(4))
        lab.stop(5)
        (root / "delayed").rename(pkg)
        if rust:
            (sink / "ready").unlink(missing_ok=True)
        start(5)
        wait(lambda: received(0) and drained(), 40)
    elif mode == "restart-pins":
        check_pins(info)
    else:
        restart_sink()
    assert pkg.read_bytes() == original
    for p in sorted(lab.inputs.glob("*.hold")):
        p.rename(p.with_suffix(".adu"))
    (lab.inputs / "eof").touch()
    info["resume_s"] = clock() - t


fault = mode not in ("live", "gap")
divert = mode == "setup-loss"
listener = None
if mode == "rotate":
    fresh = root / "new"
    fresh.mkdir()
    (sink / "sign.pub").rename(fresh / "sign.pub")
    (sink / "kem.pem").rename(fresh / "kem.pem")
    (fresh / "kem.pub").write_bytes((source / "kem.pub").read_bytes())
    provision("ML-DSA-65", root / "prior-sign.pem", sink / "sign.pub")
    provision("ML-KEM-768", sink / "kem.pem", root / "prior-kem.pub")
try:
    if divert:
        listener = socket.create_server(("127.0.0.1", port + 5))
    if mode == "gap" or fault:
        (lab.inputs / "stream").touch()
        for p in sorted(lab.inputs.glob("*.adu"))[0 if fault else 1 :]:
            p.rename(p.with_suffix(".hold"))
    for n in ((5, 3, 2, 1, 4) if divert else (5, 4, 3, 2, 1)):
        start(n)
    if not rust and not divert:
        wait(
            lambda: all(
                "contact=1 started"
                in (lab.run / f"node{n}.log").read_text(errors="replace")
                or "contact=0 started"
                in (lab.run / f"node{n}.log").read_text(errors="replace")
                for n in range(1, 6)
            ),
            30,
        )
    if not divert:
        time.sleep(1)
    t = clock()
    lab.gate.touch()
    info = dict(stack=kind, mode=mode, segments=count, path=str(root))
    if fault:
        divert = False
        qualify(info, listener)
    if mode == "gap":
        wait(lambda: received(0))
        lab.stop(4)
        down = clock()
        for p in sorted(lab.inputs.glob("*.hold")):
            p.rename(p.with_suffix(".adu"))
        (lab.inputs / "eof").touch()
        wait(lambda: len(held(3)) >= 4, 30)
        lab.stop(3)
        rows = held(3)
        assert rows and not received(1)
        start(3)
        assert rows <= held(3)
        time.sleep(max(0, down + 10 - clock()))
        assert not received(1)
        restore = clock()
        start(4)
        info.update(offline_s=restore - down, survived=len(rows))
    wait(complete)
    end = clock()
    quiet_since = None
    limit = clock() + 90
    while clock() < limit:
        if not drained():
            quiet_since = None
        elif quiet_since is None:
            quiet_since = clock()
        elif clock() - quiet_since >= 6:
            break
        if any(p.poll() is not None for p in lab.nodes.values()):
            raise RuntimeError("node exited during custody check")
        time.sleep(0.1)
    else:
        raise TimeoutError("custody did not stay empty for six seconds")
    info.update(seconds=end - t, drain_s=quiet_since - t, KiB_s=4 * count / (end - t))
    if mode == "gap":
        info["recovery_s"] = end - restore
    if rust:
        assert len(held(5)) == count + 2
        assert [p.read_bytes() for p in sorted(lab.receipts.glob("*.adu"))] == expected[
            :-1
        ]
        assert (lab.output / "complete").read_bytes() == expected[-1]
        verify(lab.runtime, 0)
        assert len(list(lab.output.glob("ground-*.ts"))) == count
    else:
        verify(lab.runtime, 0)
        assert len(list(lab.output.glob("ground-*.ts"))) == count
        assert len(list(lab.receipts.glob("*.adu"))) == count
    for n in list(lab.nodes):
        lab.stop(n)
    assert drained(), "custody present after shutdown"
    for n in range(1, 6):
        path = lab.runtime / f"node{n}" / ("store.db" if rust else "bplib-storage.db")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("pragma quick_check").fetchone() == ("ok",)
    packet = (sink / "pq.package").read_bytes()
    assert len(packet) == 4485 and (source / "pq.source").read_bytes()[:4485] == packet
    assert packet[:4] == b"BPK1" and packet[8:24] == (sink / "session").read_bytes()
    for n in (2, 3, 4):
        assert not any((lab.runtime / f"node{n}").glob("*.pem"))
    info["package_bytes"] = len(packet)
    info["pending"] = [len(held(n)) for n in range(1, 5 if rust else 6)]
    info.update(lab.evidence)
    info["sha256"] = hashlib.sha256(b"".join(x[40:] for x in expected[:-1])).hexdigest()
    (root / "metrics.json").write_text(json.dumps(info))
    print(json.dumps(info), flush=True)
finally:
    if listener:
        listener.close()
    for n in list(lab.nodes):
        lab.stop(n)
