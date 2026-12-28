# SPDX-License-Identifier: Apache-2.0
"""Audit Release 3 DIG trace identity, hierarchy, verification methods and drift."""
import argparse
import csv
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT/'docs/dig-requirements-trace.csv'
ID = r'DTN\.[3-6]\.\d{5}'


def require(test, message):
    """Fail closed even under optimized Python."""
    if not test:
        raise ValueError(message)


def source(pages, level):
    """Read the recommendation body, excluding TBx and the L5 appendix index."""
    text = ''
    for page, content in enumerate(pages, 1):
        if page < 13 or (level == 5 and page > 52):
            continue
        text += f'\n@{page}\n' + content
    tokens = list(re.finditer(r'(?m)^ *(?:(@\d+)|(3\.\d+(?:\.\d+)*) +$|('
                              + ID.replace('[3-6]', str(level)) + r')\b)', text))
    page, section, title = 0, '', ''
    records = {}
    for idx, token in enumerate(tokens):
        p, sec, ident = token.groups()
        if p:
            page = int(p[1:])
        elif sec:
            section = sec
            title = text[token.end():].strip().splitlines()[0].strip()
        else:
            end = next((m.start() for m in tokens[idx+1:] if not m[1]), len(text))
            body = text[token.end():end]
            body = re.sub(r'(?m)^(?:@\d+| *450\.2-DTN[ -]DIG-L\d *| *Preliminary Release 3 *| *\d{1,3} *)$', '', body)
            flat = ' '.join(body.split())
            parent = re.search(r'(?m)^ *Parent[s]?: *([^\n]+(?:\n *(?:DTN\.[3-6]\.\d{5}[, ]*)+)*)', body)
            ids = re.findall(ID, parent[1]) if parent else []
            method = re.search(r'Verification(?: Method)?: *(Test, Inspection|Analysis, Test|Test|Inspection|Analysis|Demonstration|TBD)', flat)
            require(ident not in records and section, f'duplicate or unallocated {ident}')
            records[ident] = (page, section, title, ids, method[1] if method else '', flat.split('Rationale:')[0].strip())
    return records


def plan(level, section, text):
    """Give a section-based acceptance procedure, keeping conditional allocations open."""
    if level == '3':
        return 'service', 'Verify the selected end-to-end service level against its mission agreement'
    if level == '4':
        if section == '3.2.3':
            return 'management', 'Exercise authorized and denied updates through mission network management'
        if section == '3.2.2':
            return 'provider', 'Check provider configuration and observe both success and loss across a route'
        return 'endpoint', 'Exercise the allocated application interface and verify both indication and persisted state'
    # A negative condition must stay in the nonfragmented review.
    if not re.search(r'not a fragment|non-fragment', text, re.I) and re.search(r'\bfragment(?:s|ation|ed)?\b|\breassembl\w+', text, re.I):
        return 'fragment scope', 'Check the applicability condition and require a fragment-capable profile where mandated'
    if level == '5':
        kind = section[2:]
        group = dict(zip('1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16'.split(),
                         'adu create ingest custody report compressed fragment fragment route delivery storage command telemetry health management security'.split()))[kind]
    else:
        group = {
            '3.2.1': 'adu', '3.2.2': 'create', '3.2.3': 'storage', '3.2.4': 'delivery',
            '3.2.5': 'custody', '3.2.6': 'report', '3.2.7': 'compressed', '3.2.8': 'contact',
            '3.2.9': 'command', '3.2.10': 'policy', '3.2.11': 'telemetry', '3.2.12': 'counter',
            '3.2.13': 'shutdown', '3.3.1': 'adu', '3.3.2': 'create', '3.3.3': 'ingest',
            '3.3.4': 'storage', '3.3.5': 'fragment', '3.3.6': 'delivery', '3.3.7': 'route',
            '3.3.8': 'custody', '3.3.9': 'report', '3.3.10': 'compressed', '3.3.11': 'contact',
            '3.3.12': 'command', '3.3.13': 'policy', '3.3.14': 'telemetry', '3.3.15': 'counter',
            '3.3.16': 'shutdown', '3.4': 'cla', '3.4.1': 'ingest', '3.4.2': 'route',
            '3.4.3': 'command', '3.4.4': 'telemetry', '3.4.5': 'shutdown', '3.5.1': 'event',
            '3.5.2': 'configuration', '3.5.3': 'command',
        }[section]
    return group, {
        'adu': 'Register and remove an application and check channel state, permissions and indications',
        'create': 'Decode a newly emitted wire image independently and compare each configured field and type',
        'ingest': 'Replay a valid and invalid field and check disposition, reason, counters and stored bytes',
        'custody': 'Interrupt before and after durable admission and verify the exact signal, retry and release identities',
        'report': 'Trigger the requested event and compare recipient, flags, reason, timestamp and stored report',
        'compressed': 'Aggregate multiple sources and gaps and verify report destinations, bounds and reset behavior',
        'fragment': 'Exercise reordered, overlapping and missing fragments only in a profile implementing this service',
        'route': 'Withdraw and restore the next hop and compare egress, queue and expiration state',
        'delivery': 'Compare application bytes, durable acknowledgment and duplicate behavior across restart',
        'storage': 'Force a failed commit and restart and verify custody, counters and recovery',
        'command': 'Submit valid, unauthorized and invalid directives and check effect and rejection telemetry',
        'telemetry': 'Compare each requested field, unit and emission interval against the operational interface',
        'health': 'Trigger the monitored event and observe safe mode, recovery and reporting',
        'management': 'Verify management message handling against the configured service and identity',
        'security': 'Exercise the selected target and policy with valid, rejected and absent protection',
        'contact': 'Stop and resume during transfer and observe resource reclamation and status indications',
        'policy': 'Apply allowed and rejected policy changes and inspect persistent state and enforcement',
        'counter': 'Snapshot the exact counter before, after, on repeated input and after a reset directive',
        'shutdown': 'Stop with work pending and check persistence, signaled events and clean restart',
        'cla': 'Check both directions including failure, contact termination and the upstream indication',
        'event': 'Induce and clear the specified condition and verify the exact event and severity',
        'configuration': 'Start with valid, absent and incompatible values and inspect initialization status',
    }[group]


def changed(root, base):
    """Compare the complete source tree with the earlier inspection baseline."""
    def git(*args):
        """Read tracked paths and submodule revisions from an existing checkout."""
        return subprocess.check_output(['git', '-C', root, *args], text=True).splitlines()
    paths = set(git('diff', '--name-only', base, '--'))
    if root == ROOT:
        for module in ('BSL', 'bpnode', 'bplib'):
            prior, = git('rev-parse', f'{base}:{module}')
            paths.update(module+'/'+p for p in git('-C', module, 'diff', '--name-only', prior, '--'))
    return paths


def locator(root, edits, hint):
    """Test historical candidate references without treating a file match as verification."""
    if not hint:
        return 'none'
    status = 'unchanged'
    for item in hint.split('; '):
        name, _, number = item.partition(':')
        path = root/name
        if not path.is_file() or root not in path.resolve().parents:
            return 'missing'
        if number.isdigit() and int(number) > len(path.read_bytes().splitlines()):
            return 'past end'
        if name in edits:
            status = 'changed'
    return status



def procedures(ids, output):
    """List existing OpenC3 references, distinguishing placeholders from repeated citations."""
    import ast
    records = []
    for path in sorted((ROOT/'bpnode/cosmos/targets').glob('*/procedures/**/*.py')):
        text = path.read_text()
        if not re.search(ID, text):
            continue
        try:
            ast.parse(text)
            syntax = 'parsed'
        except SyntaxError as error:
            syntax = f'check source line {error.lineno}'
        for n, line in enumerate(text.splitlines(), 1):
            for ident in re.findall(ID, line):
                kind = 'placeholder' if re.search(r"""['"]:\s*['"]U['"]""", line) else 'reference'
                records.append((ident, 'yes' if ident in ids else 'no', str(path.relative_to(ROOT)), n, kind, syntax))
    require(records, 'missing BPNode COSMOS procedure tree')
    with (output/'procedures.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['id', 'in Release 3', 'procedure', 'line', 'reference type', 'syntax only'])
        w.writerows(sorted(records))
    tagged = {r[0] for r in records}
    print('OpenC3', len(tagged & ids), 'indexed IDs and', len(tagged - ids), 'other IDs')


def audit(directory, rust, output):
    """Validate the physical pages against the supplied PDFs and write per-ID review records."""
    import pymupdf
    from standards_gates import GATES
    docs = {}
    inputs = []
    for level, expected in enumerate((18, 150, 170, 626), 3):
        pdf, = directory.glob(f'450*DIG-L{level}*.pdf')
        with pymupdf.open(pdf) as document:
            pages = [p.get_text() for p in document]
        subset = source(pages, level)
        require(len(subset) == expected, f'L{level} identifiers')
        docs.update(subset)
        inputs.append([level, len(pages), len(subset), sha256(pdf.read_bytes()).hexdigest()])
    with TRACE.open() as f:
        data = list(csv.reader(f))[1:]
    with (rust/'dig-review-index.csv').open() as f:
        companion = list(csv.reader(f))[1:]
    require(len(data) == len(companion) == len(docs) == 964 and
            {x[0] for x in data} == {x[0] for x in companion} == set(docs), 'index drift')
    c_diff = changed(ROOT, 'fba13de')
    r_diff = changed(rust, '8812b3b')
    links = {}
    for name, _, _, _, _, refs, _ in GATES:
        for ref in refs.split():
            key = 'DTN.'+ref
            require(key in docs, key)
            links.setdefault(key, []).append(name)
    results = []
    for ident, page, old, ch, rh, prior in data:
        actual, section, title, parents, method, clause = docs[ident]
        require(actual == int(page.split('–')[0]), ident+' page')
        require('shall' in clause.lower(), ident+' missing normative text')
        require(ident[4] == '3' or (parents and all(p in docs for p in parents)), ident+' parent')
        require(ident[4] in '34' or method, ident+' verification method')
        same = re.sub(r'\W', '', old) == re.sub(r'\W', '', clause)
        group, followup = plan(ident[4], section, clause)
        refs = ' '.join(links.get(ident, []))
        state = 'related checks only' if refs else 'open'
        if group in ('fragment', 'fragment scope'):
            state = 'check profile applicability'
        results.append([ident, actual, section, title, ' '.join(parents), method or 'not listed',
                        'aligned' if same else 'read full source', group, locator(ROOT, c_diff, ch),
                        locator(rust, r_diff, rh), refs, state, followup])
    output.mkdir(exist_ok=True, parents=True)
    with (output/'dig.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['id','PDF start','section','allocation','parents','method','prior summary',
                    'review area','C locator','Rust locator','related checkpoints','status','next acceptance check'])
        w.writerows(results)
    with (output/'sources.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['level','pages','recommendations','source SHA-256'])
        w.writerows(inputs)
    procedures(set(docs), output)
    for col in (6, 8, 9, 11):
        print(col, dict(Counter(r[col] for r in results)))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ('pdf_directory', 'rust', 'output'):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    audit(args.pdf_directory, args.rust.resolve(), args.output)
