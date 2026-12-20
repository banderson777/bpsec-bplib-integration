"""Recheck private Rust sink archives with the independent Python reference peer."""
import argparse
from contextlib import closing
import hmac
from pathlib import Path
import sqlite3
import sys


def require(ok, message):
    """Keep check failures active under Python optimization."""
    if not ok:
        raise ValueError(message)


def audit(root, peer):
    """Open every archived GCM target, verify the BIB and match the original input."""
    runtime = root / "native/runtime"
    sink = runtime / "node5"
    session = (sink / "session").read_bytes()
    key = (sink / "video.key").read_bytes()
    mac = (root / "native/integrity.key").read_bytes()
    require((len(session), len(key), len(mac)) == (16, 32, 64), "invalid key or session size")
    cipher = peer.AESGCM(key)
    source = runtime / "node1/input"
    count = len(list(source.glob("*.adu")))
    seen, ivs = set(), set()
    with closing(sqlite3.connect((sink / "store.db").as_uri() + "?mode=ro", uri=True)) as db:
        for (frame,) in db.execute("SELECT frame FROM records WHERE frame IS NOT NULL"):
            i = int.from_bytes(frame[8:16], "big")
            require(frame[:8] == session[:8] and i < count and i not in seen, "bad frame ID")
            seen.add(i)
            require(frame[16] == 0x9f and frame[-1] == 0xff, "bad bundle framing")
            primary, bib, pcb, bcb, payload = peer.decode_sequence(frame[17:-1], 5)
            require(primary[:6] == [7, 0, 1, peer.DESTINATION, [2, [10, 1]], peer.SOURCE]
                    and primary[6][1] == i, "wrong route or sequence")
            require(bib[:4] == peer.BIB_HEADER and payload[:4] == peer.PAYLOAD_HEADER
                    and len(bib) == len(payload) == 5, "unexpected headers")
            piv, plain = peer.unprotect_target(cipher, primary, payload, peer.PAYLOAD_BCB, pcb)
            biv, decoded = peer.unprotect_target(cipher, primary, bib, peer.BIB_BCB, bcb)
            require(piv != biv and piv not in ivs and biv not in ivs, "repeated IV under one key")
            ivs.update((piv, biv))
            fields = peer.decode_sequence(decoded, 6)
            require(fields[:5] == [[1], 1, 1, peer.SOURCE, [[1, 7], [3, 7]]], "bad BIB context")
            ippt = peer.protected_input(primary, payload, bib) + peer.encode_sequence([plain])
            expected = hmac.digest(mac, ippt, "sha512")
            require(len(fields[5]) == 1 and len(fields[5][0]) == 1, "bad BIB results")
            identifier, received = fields[5][0][0]
            require(identifier == 1 and hmac.compare_digest(received, expected), "invalid HMAC")
            require(plain[4:20] == session and plain == (source / f"{i:08}.adu").read_bytes(),
                    "input mismatch")
    require(count and len(seen) == count, "missing archived records")
    return count


def main():
    """Read completed lab directories only. Print aggregate counts without keys."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rust", type=Path, help="trusted Rust repository checkout")
    parser.add_argument("build", type=Path, help="private build_secure.sh output directory")
    args = parser.parse_args()
    sys.path.insert(0, str(args.rust.resolve() / "examples"))
    import combined_reference_peer as peer
    root = args.build.resolve()
    runs = [run for pattern in ("run-*", "nested-*") for run in root.glob(pattern)
            if (run / "native/runtime/node5/store.db").is_file()]
    require(runs, "no Rust trials found")
    records = sum(audit(run, peer) for run in runs)
    print(f"Verified {len(runs)} Rust trials, {records} records, {2*records} GCM tags and {records} BIBs")


if __name__ == "__main__":
    main()
