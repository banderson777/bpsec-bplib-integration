#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Require the BSL Memcheck profile and preserve its private CTest evidence."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def main():
    """Run all BSL tests and reject missing Memcheck or Unity evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("log", type=Path, help="new, private output file")
    args = parser.parse_args()
    os.umask(0o077)
    ctest = ["ctest", "--test-dir", str(args.build.resolve())]
    tests = json.loads(subprocess.check_output(ctest + ["--show-only=json-v1"]))["tests"]
    if len(tests) < 16 or "test_CryptoInterface" not in {t["name"] for t in tests}:
        raise SystemExit("Incomplete BSL test build")
    required = {"--tool=memcheck", "--track-origins=yes", "--leak-check=full", "--error-exitcode=2"}
    for test in tests:
        cmd = test.get("command", [])
        if not cmd or Path(cmd[0]).name != "valgrind" or not required.issubset(cmd):
            raise SystemExit(f"Missing Memcheck settings on {test['name']}")
    with args.log.open("xb") as out:
        subprocess.run(ctest + ["--no-tests=error", "-V"], stdout=out, stderr=subprocess.STDOUT, check=True)
    text = args.log.read_text(errors="replace")
    summaries = re.findall(r"ERROR SUMMARY: (\d+) errors from (\d+) contexts", text)
    results = re.findall(r"(\d+) Tests (\d+) Failures (\d+) Ignored", text)
    if len(summaries) != len(tests) or any(row != ("0", "0") for row in summaries):
        raise SystemExit("Missing or failed Memcheck results")
    if len(results) != len(tests) or any(int(n) == 0 or failed != "0" or skipped != "0"
                                         for n, failed, skipped in results):
        raise SystemExit("Missing, failed or ignored Unity tests")
    print(f"{len(tests)} BSL executables, {sum(int(r[0]) for r in results)} tests, zero Memcheck errors")


if __name__ == "__main__":
    main()
