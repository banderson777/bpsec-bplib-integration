# SPDX-License-Identifier: Apache-2.0
"""Join bounded profile obligations to named executions. Fail on stale or ambiguous links."""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
RUST = Path(sys.argv[1]).resolve()
NPR = RUST / "docs/npr7150"
CROSS = "https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/"
SECURITY = "integration/bplib_bsl_security.c"
TCP = "integration/bplib_tcp_cla.c"
LTP = "integration/bplib_ltp_cla.c"
SPP = "integration/bplib_spp_cla.c"
RULES = {
    "primary": ("bplib/ci/cbor/src/bplib_cbor_crc.c", "src/bundle.rs", "Recompute the indicated CRC over the encoded block and reject a mismatch.", "BP05"),
    "canonical": ("bplib/ci/cbor/src/bplib_cbor_decode_canonical.c", "src/bundle.rs", "Check the encoded fields and CRC presence against the block shape.", ""),
    "extensions": ("bplib/ci/cbor/src/bplib_cbor_decode_bundle.c", "src/bpsec.rs", "Parse extension blocks before admission and apply the supported unknown-block handling flags.", "BP08 BP12"),
    "identity": (SECURITY, "src/bundle.rs", "Resolve the endpoint representation before comparing identity and distinguish a null report destination.", ""),
    "lifetime": ("bplib/bpa/stor/src/bplib_stor_sql.c", "src/bpsec.rs", "Retain timing state and discard expired work. Rust also checks age and hop changes during forwarding.", ""),
    "reports": (SECURITY, "src/report_archive.rs", "Check the report identity and integrity policy before publication. The C checks cover component boundaries.", ""),
    "bib": (SECURITY, "src/bib.rs", "Verify the protected data with the configured scope and HMAC key. Reject ambiguous parameters.", "SEC08 SEC09 SEC17"),
    "bcb": (SECURITY, "src/bpsec.rs", "Match the configured endpoints and security source. Require tag verification before releasing plaintext.", "SEC04 SEC05 SEC11 SEC12 SEC13 SEC16"),
    "tcp": (TCP, "src/tcpcl.rs", "Negotiate session parameters, check transfer order and compare cumulative acknowledgments with the transmitted extent.", "TCP03 TCP05 TCP06 TCP07 TCP08 TCP16"),
    "size": (TCP, "src/tcpcl.rs", "Enforce the configured encoded length during transfer. Transport limits and application payload limits differ.", ""),
    "custody": ("bplib/bpa/ct/src/bplib_ct_ccs.c", "src/custody.rs", "Decode bounded disposition ranges and correlate custody decisions to outstanding offers.", "SEC14 TCP10"),
    "durability": ("bplib/bpa/stor/src/bplib_stor_sql_cust.c", "src/host_custody.rs", "Use transactions for admission and release. Retain ownership across failed commits and replay.", "TCP12 TCP15"),
    "ltp": (LTP, "src/ltp.rs", "Validate session and report bounds, track red-data coverage and retransmit only outstanding work.", "LTP02 LTP04 LTP05 LTP07 LTP11 LTP13 LTP14 LTP15 LTP16 LTP17"),
    "epp": ("integration/bplib_epp_cla.c", "src/epp.rs", "Inspect the protocol identifier and encoded length before delivering BP or LTP data. Exclude idle packets.", "EPP03 EPP05"),
    "ltp-timers": (LTP, "src/ltp.rs", "Retain pending exchanges through contact interruption and bound cancellation retries.", "LTP03 LTP12 LTP18"),
    "spp": (SPP, "src/spp.rs", "Validate the managed channel, APID, packet type, length and unsegmented flags before handing up data.", "SPP02 SPP03 SPP04 SPP05"),
    "sequence": (SPP, "src/epp.rs", "Maintain the sequence count per managed channel as contacts close and reopen.", "SPP01 T039"),
}


def read(path):
    """Read the header once and preserve test names exactly."""
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def write(name, columns, rows):
    """Publish one reproducible CSV with Unix line endings."""
    with (HERE/name).open("w", newline="") as dest:
        writer = csv.writer(dest, lineterminator="\n")
        writer.writerow(columns.split())
        writer.writerows(rows)


def additional(key, ref, requirement, tests, gap):
    """Allocate the same fields to packet and timer obligations as earlier checkpoints."""
    return dict(zip(("checkpoint", "reference", "bounded behavior", "C checks",
                     "Rust checks", "related DIG suffixes", "still to verify"),
                    (key, ref, requirement, tests, "", "", gap)))


def generate():
    """Require actual green executions for every linked test in both implementations."""
    cases = read(HERE.parent/"standards-review/standards.csv")
    cases.extend([
        additional("ltp-timers", "RFC 5326 §§6–7 and CCSDS 734.1-B-1",
                   "Suspend or resume timers and cancel interrupted sessions",
                   "ltp_regression;ltp_reply_regression", "Independent BPA notifications and physical loss of signal"),
        additional("spp", "CCSDS 133.0-B-2 §4", "Deliver only supported space packets",
                   "spp_api;spp_regression", "Segmentation, other managed services and actual flight links"),
        additional("sequence", "CCSDS 133.0-B-2 §4.1.3.4", "Preserve packet sequence continuity",
                   "spp_api;spp_regression", "Cold reset, multi-producer arbitration and mission reset policy"),
    ])
    traces = {r["id"]: r for r in read(NPR/"traces.csv")}
    results = {(r["package"], r["target"], r["name"]): r for r in read(HERE/"rust.csv")}
    passed = {r["test"] for r in read(HERE/"c.csv") if r["result"] == "Passed"}
    if len(passed)!=54 or len(results)!=620 or len(traces)!=617:
        raise ValueError("Check the selected runs")
    dig = {r["id"] for r in read(HERE.parent/"standards-review/dig.csv")}
    matrix, links = [], []
    overview = ["# C and Rust requirements verification traceability matrix", "",
                "Read the [scope, test procedure and source documents](README.md) before using this table. "
                "Each row is partial. Use [case links](cases.csv) to expand the IDs into target, procedure and observed result.", ""]
    for row in cases:
        key = row["checkpoint"]
        c, rust, method, extra = RULES[key]
        if not (BASE/c).is_file() or not (RUST/rust).is_file():
            raise ValueError((c,rust))
        ctests = row["C checks"].split(";")
        ids = []
        for query in filter(None, row["Rust checks"].split(";")):
            match, = [k for k,v in traces.items() if v["name"] == query or v["name"].endswith("::"+query)]
            ids.append(match)
        ids = list(dict.fromkeys(ids + extra.split()))
        for test in ctests:
            if test not in passed:
                raise ValueError(test)
            links.append([key, "C", test, "CTest", test, "Passed"])
        for tid in ids:
            r = traces[tid]
            result = results[r["package"],r["target"],r["name"]]
            if (result["result"] != "ok" or r["result"] != "ok" or
                    int(result["executions_run1"]) < 1 or result["executions_run1"] != result["executions_run2"]):
                raise ValueError(tid)
            links.append([key,"Rust",tid,r["target"],r["name"],"ok"])
        dig_ids = ["DTN."+n for n in row["related DIG suffixes"].split()]
        if set(dig_ids)-dig:
            raise ValueError(set(dig_ids)-dig)
        requirement, ref, gap = (row[x] for x in ("bounded behavior","reference","still to verify"))
        matrix.append([key,ref,requirement,method,c,rust," ".join(ctests)," ".join(ids)," ".join(dig_ids),"Partial",gap])
        overview.extend([f"## {requirement}", "", f"**{ref}** · `{key}`", "", method, "",
                         f"* C uses `{c}`. Check " + ", ".join(f"`{t}`" for t in ctests) + ".",
                         f"* [Rust]({CROSS}{rust}) has these test IDs — " + ", ".join(ids) + ".",
                         f"* Further verification needed — {gap}.", ""])
    if {x[0] for x in matrix} != RULES.keys():
        raise ValueError("Review the checkpoint inventory")
    write("matrix.csv", "checkpoint reference requirement method C_path Rust_path C_tests Rust_ids related_DIG status gap", matrix)
    write("cases.csv", "checkpoint language id target procedure result", links)
    (HERE/"matrix.md").write_text("\n".join(overview))
    print(len(matrix), "checkpoints,", len(links), "links,", len({(x[1],x[2]) for x in links}), "distinct tests")


if __name__ == "__main__":
    generate()
