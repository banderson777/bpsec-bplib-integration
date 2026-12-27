"""Check local source inventory, Python docstrings, and guide file links.

Run with Python 3 from any directory; no third-party packages or imports needed.
This is a structural check, not proof of prose accuracy or dependency coverage.
"""
import ast
import csv
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("integration", "client-test", "demo", "scripts", "cfs-buildconfig")
PYTHON_DIRS = ("client-test", "demo", "scripts", "docs")
GUIDES = (
    "README.md", "docs/code-guide.md", "docs/ltp.md", "docs/ltp-lunar.md", "docs/epp.md", "docs/epp-interop.md", "docs/lunanet-v5.md", "docs/build-and-test.md", "docs/quickstart.md", "docs/publishing.md", "THIRD_PARTY.md",
    "docs/windows-build.md", "docs/security-fixes-validation.md",
    "docs/five-node-video-test.md", "docs/dig-requirements-trace.md", "docs/bsl-documents.md", "docs/alma10-confined.md", "docs/alma10-pq.md", "docs/node-performance.md",
    "docs/review-2026-12-14.md", "docs/standards-profiles.md", "docs/rust-custody.md", "docs/ion-interop.md", "docs/hdtn-ion-security.md", "docs/c-rust-assurance.md", "docs/mixed20.md", "docs/hdtn-ground.md", "docs/hdtn-native.md",
    "docs/review-2026-10-06.md", "docs/review-2026-10-29.md",
    "docs/deployment-validation-2026-10-29.md", "docs/storage-review-2026-10-29.md",
    "docs/storage-completion-2026-10-29.md", "docs/crc-review-2026-10-29.md", "docs/ccs-review-2026-10-30.md", "docs/ccs-sender-review-2026-10-30.md", "docs/publication-durability-review-2026-10-30.md", "docs/completion-validation-review-2026-10-30.md", "docs/file-read-error-review-2026-10-30.md", "docs/custody-index-review-2026-10-30.md", "docs/custody-admission-review-2026-10-30.md", "docs/storage-parallel-review-2026-10-30.md", "docs/sqlite-bindings-review-2026-10-31.md", "docs/storage-completeness-review-2026-10-31.md", "docs/custody-transactions-review-2026-10-31.md", "docs/sql-ownership-review-2026-10-31.md", "docs/db-size-review-2026-11-01.md", "docs/selection-review-2026-11-01.md", "docs/egress-retry-review-2026-11-01.md", "docs/accounting-review-2026-11-01.md", "docs/scalar-accounting-review-2026-11-01.md",
    "integration/README.md", "integration/bpnode-tcpclv4-example.md",
    "client-test/README.md",
)


def check_inventory(errors):
    """Require every direct local source/build manifest in the guide inventory."""
    guide = (ROOT / "docs/code-guide.md").read_text(encoding="utf-8")
    count = 0
    for directory in SOURCE_DIRS:
        base = ROOT / directory
        # The mission source is nested; other directories can contain build
        # trees, virtual environments, and runtime artifacts.
        paths = base.rglob("*") if directory == "cfs-buildconfig" else base.iterdir()
        for path in sorted(paths):
            if not path.is_file() or (path.suffix not in (".c", ".cpp", ".h", ".py", ".sh", ".cmake", ".scr") and path.name not in (
                    "CMakeLists.txt", "requirements.txt")):
                continue
            name = path.relative_to(ROOT).as_posix()
            if f"`{name}`" not in guide:
                errors.append(f"source absent from inventory: {name}")
            count += 1
    return count


def check_python(errors):
    """Check module, class, function, and nested helper docs, including test fixtures."""
    count = 0
    paths = (path for directory in PYTHON_DIRS for path in (ROOT / directory).glob("*.py"))
    for path in sorted(paths):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        name = path.relative_to(ROOT).as_posix()
        if not ast.get_docstring(tree):
            errors.append(f"missing module docstring: {name}")
        for member in ast.walk(tree):
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not ast.get_docstring(member):
                    errors.append(f"missing docstring: {name}:{member.lineno} {member.name}")
                count += 1
    return count


def check_links(errors):
    """Check relative inline Markdown file links; ignore URLs and anchor targets."""
    count = 0
    for name in GUIDES:
        path = ROOT / name
        source = path.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^\s)]+)\)", source):
            parts = urlsplit(target)
            if parts.scheme or parts.netloc or not parts.path:
                continue
            if not (path.parent / unquote(parts.path)).exists():
                errors.append(f"broken relative link: {name}: {target}")
            count += 1
    return count


def check_dig_index(errors):
    """Check the published Release 3 row count, unique identifiers, page references and obligations."""
    path = ROOT / "docs/dig-requirements-trace.csv"
    seen = set()
    profiles = (ROOT / "docs/standards-profiles.md").read_text(encoding="utf-8")
    linked = set()
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            code = row["DIG ID"]
            if code in seen or not re.fullmatch(r"DTN[.][3-6][.][0-9]{5}", code):
                errors.append(f"duplicate or malformed DIG identifier: {code}")
            seen.add(code)
            # Evidence identifiers connect scoped tests to the full DIG index.
            for ref in re.findall(r"profile evidence \[([A-Z]+[0-9]+)\]", row["Review disposition"]):
                linked.add(ref)
                if f"| {ref} |" not in profiles:
                    errors.append(f"missing evidence for {code}: {ref}")
            if not re.fullmatch(r"[1-9][0-9]*(?:–[1-9][0-9]*)?", row["PDF page"]):
                errors.append(f"invalid source page for {code}")
            if not row["Extracted obligation (verify against PDF)"].strip():
                errors.append(f"missing obligation for {code}")
    for ref in {"EPP1", "EPP2", "LTP1", "LTP2", "LTP3", "CCS1", "CCS2", "CCS3", "SEC1", "SEC2", "REC1", "HSEC1", "HCT1", "HCT2"} - linked:
        errors.append(f"unlinked standards evidence: {ref}")
    if len(seen) != 964:
        errors.append(f"expected 964 unique Release 3 identifiers, found {len(seen)}")
    return len(seen)


def main():
    """Print check results and fail if any documented structural gap is found."""
    errors = []
    inventory = check_inventory(errors)
    callables = check_python(errors)
    links = check_links(errors)
    requirements = check_dig_index(errors)
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Documentation checks passed: {inventory} inventory entries, "
          f"{callables} Python classes/callables, {links} relative links, {requirements} DIG identifiers.")


if __name__ == "__main__":
    main()
