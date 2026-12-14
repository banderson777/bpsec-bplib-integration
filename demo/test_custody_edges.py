"""Run one bounded, five-process C custody regression in a new lab directory.

Use a separate port range and run directory per invocation. The destination
and source use the combined BIB/BCB profile; the three relays have no keys.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import select
import socket
import sqlite3
import struct
import subprocess
import time

import cbor2
from five_node import check_nodes, node_command, prepare, segment_records, verify, wait_for_nodes
from test_report_archive import read_exact


class Lab:
    """Own the cFS children and evidence for one isolated, gated file transfer."""

    def __init__(self, run, build, port, timeout, *, security="experimental-combined"):
        """Prepare one control segment and EOF; hold source input until released."""
        run.mkdir(parents=True, exist_ok=False)
        if security not in ('bib', 'bcb', 'experimental-combined'):
            raise ValueError('unsupported test security profile')
        self.security = security
        self.run, self.port, self.timeout = run, port, timeout
        source = run / 'segments'
        source.mkdir()
        (source / 'segment-000000.ts').write_bytes(bytes(range(256)) * 4)
        self.runtime = run / 'runtime'
        prepare(self.runtime, build, source, 4096)
        self.inputs = self.runtime / 'node1/input'
        self.gate = self.inputs / 'release'
        self.gate.unlink()
        self.output = self.runtime / 'node5/output'
        self.receipts = self.runtime / 'node5/receipts'
        self.key = run / 'integrity.key'
        with os.fdopen(
                os.open(self.key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as key:
            key.write(os.urandom(64))
        self.confined = os.environ.get('BPNODE_ALMA_CONFINED') == '1'
        if self.confined:
            if os.environ.get('BPNODE_TEST_SELINUX_DOMAIN') != 'bpnode_t':
                raise ValueError('confined runs require bpnode_t')
            subprocess.run(['chcon', '-R', '-t', 'bpnode_lab_data_t', run], check=True)
            for path in [self.key, *self.runtime.glob('node*/video.key')]:
                subprocess.run(['chcon', '-t', 'bpnode_lab_key_t', path], check=True)
            for path in self.runtime.glob('node*/cf/*.so'):
                subprocess.run(['chcon', '-t', 'bpnode_lab_lib_t', path], check=True)
            for path in self.runtime.glob('node*/core-cpu1'):
                subprocess.run(['chcon', '-t', 'bpnode_exec_t', path], check=True)
        self.nodes = {}
        self.evidence = {}

    def start(self, node, *, port=None, **settings):
        """Launch BPNode with per-process settings and track its current log generation."""
        cmd, env = node_command(self.runtime, node, self.port if port is None else port)
        env.update(settings)
        if node in (1, 5):
            env["BPNODE_DEMO_SECURITY_PROFILE"] = self.security
            if self.security == "bcb":
                env.pop('BPNODE_DEMO_BIB_KEY_FILE', None)
            else:
                env['BPNODE_DEMO_BIB_KEY_FILE'] = str(self.key)
        if node == 1:
            env['BPNODE_DEMO_FEED_GATE'] = '1'
        with (self.run / f'node{node}.log').open('ab') as log:
            offset = log.tell()
            if self.confined:
                # The private core links libstdbuf directly across the SELinux transition.
                env.update(_STDBUF_O='L', _STDBUF_E='L')
            else:
                cmd = ['stdbuf', '-oL', '-eL', *cmd]
            proc = subprocess.Popen(cmd, env=env,
                                    cwd=self.runtime / f'node{node}', stdout=log, stderr=subprocess.STDOUT)
        proc.log_offset = offset
        self.nodes[node] = proc
        wait_for_nodes({node: proc}, self.run)
        domain = os.environ.get('BPNODE_TEST_SELINUX_DOMAIN')
        if domain:
            context = Path(f'/proc/{proc.pid}/attr/current').read_bytes().rstrip(b'\0\n').decode()
            if context.split(':')[2] != domain:
                raise RuntimeError(f'node {node} SELinux context {context} does not use {domain}')
            self.evidence.setdefault('selinux_contexts', {}).setdefault(node, []).append(context)


    def stop(self, node):
        """Reap a local cFS process before restarting it or ending a test."""
        proc = self.nodes.pop(node)
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    def database(self, node, mode='ro'):
        """Open only an existing test database; writes are reserved for clearing the test trigger."""
        path = self.runtime / f'node{node}/bplib-storage.db'
        return sqlite3.connect(f'{path.as_uri()}?mode={mode}', uri=True, timeout=3)

    def held(self, node):
        """Return committed custody identifiers at a single node."""
        with closing(self.database(node)) as db:
            return {row[0] for row in db.execute('SELECT bundle_id FROM bundle_data WHERE is_custodial=1')}

    def wait(self, predicate, description):
        """Bound each checkpoint and detect cFS exits or failed BPNode initialization."""
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            check_nodes(self.nodes, self.run)
            value = predicate()
            if value:
                return value
            time.sleep(0.1)
        raise TimeoutError(f'{description}; inspect {self.run}')

    def no_delivery(self):
        """Fail if the destination has published any receipt, segment, or completion marker."""
        if (any(self.receipts.glob('*.adu')) or any(self.output.glob('ground-*.ts'))
                or (self.output / 'complete').exists()):
            raise AssertionError('unexpected destination receipt or publication')

    def finished(self):
        """Require completion plus zero durable custody at every node."""
        return (self.output / 'complete').is_file() and all(not self.held(n) for n in range(1, 6))

    def validate(self):
        """Compare source/output bytes, exclude extra deliveries, and count completion events."""
        verify(self.runtime, 0)
        if sorted(p.name for p in self.output.glob('ground-*.ts')) != ['ground-000000.ts']:
            raise AssertionError('unexpected published segment')
        if sorted(p.name for p in self.receipts.glob('*.adu')) != ['000000-00000.adu']:
            raise AssertionError('unexpected chunk receipt')
        if (self.run / 'node5.log').read_text(errors='replace').count('DEMO complete:') != 1:
            raise AssertionError('expected exactly one publication of completion')


def storage_recovery(lab):
    """Remove the live relay's failing SQLite trigger after proving the source hop retained custody."""
    for n in (5, 4, 3, 2, 1):
        lab.start(n, **({'BPNODE_DEMO_STORAGE_FAIL': '1'} if n == 3 else {}))
    # Feed live traffic in phases: the data bundle fails before the EOF is admitted.
    tail = lab.inputs / '00000001.adu'
    pending = tail.with_suffix('.pending')
    tail.rename(pending)
    (lab.inputs / 'stream').touch()
    lab.gate.touch()
    log = lab.run / 'node3.log'
    lab.wait(lambda: 'Batch commit failed' in log.read_text(errors='replace') and lab.held(2),
             'no failed transaction with upstream custody')
    retained = lab.held(2)
    lab.evidence['upstream_ids_at_refusal'] = sorted(retained)
    lab.evidence['receiver_ids_at_refusal'] = sorted(lab.held(3))
    if len(retained) != 1 or lab.held(3):
        raise AssertionError('unexpected custody ownership during failed admission')
    lab.no_delivery()
    # Keep the fault active for one scheduled retry. EOF stays gated so a
    # second failed transaction must belong to the same retained data bundle.
    lab.wait(lambda: log.read_text(errors='replace').count('Batch commit failed') >= 2,
             'no scheduled retry of the refused bundle while the contact stayed up')
    if lab.held(2) != retained or lab.held(3):
        raise AssertionError('custody ownership changed after the repeated refusal')
    lab.no_delivery()
    with closing(lab.database(3, 'rw')) as db:
        db.execute('DROP TRIGGER demo_storage_full')
        db.commit()
    lab.evidence['relay_inserts_restored'] = True
    pending.rename(tail)
    lab.wait(lab.finished, 'custody or output failed to recover after restoring inserts')
    for node, contact in ((2, 1), (3, 0)):
        event = f'DEMO node={node} contact={contact} started'
        if (lab.run / f'node{node}.log').read_text(errors='replace').splitlines().count(event) != 1:
            raise AssertionError('recovery required a contact restart')
    lab.evidence['failed_insert_batches'] = log.read_text(errors='replace').count('Batch commit failed')
    lab.evidence['contact_restarts_on_refused_hop'] = 0
    return {}


def expiration_outage(lab):
    """Hold short- and long-lived bundles at relay 2; reconnect only after the short ID disappears."""
    for n in (5, 4, 2):
        lab.start(n)
    saved = lab.run / 'control-input'
    saved.mkdir()
    for record in lab.inputs.glob('*.adu'):
        record.rename(saved / record.name)
    session = (lab.runtime / 'node1/session').read_bytes()
    # Native cFS can report zero DTN creation time. A source restart then reuses
    # its channel sequence from zero. Consume two IDs while the relay hop is down
    # so the short bundle has a distinct BP identity from both control bundles.
    for index in range(2):
        (lab.inputs / f'{index:08}.adu').write_bytes(
            next(segment_records(session, index + 2, b'local warmup', 4096)))
    (lab.inputs / 'stream').touch()
    lifetime_ms = 30000
    lab.start(1, BPNODE_DEMO_BUNDLE_LIFETIME_MS=str(lifetime_ms))
    lab.gate.touch()
    lab.wait(lambda: len(lab.held(2)) == 2, 'relay never held both warmup bundles')
    lab.wait(lambda: not lab.held(1), 'source did not release warmup custody')
    lab.wait(lambda: not lab.held(2), 'warmup bundles did not expire with the relay hop closed')
    offered = time.monotonic()
    pending = lab.inputs / 'expiring.pending'
    pending.write_bytes(next(segment_records(session, 1, b'expiring segment', 4096)))
    pending.rename(lab.inputs / '00000002.adu')
    original = lab.wait(lambda: lab.held(2), 'short-lived bundle never reached the disconnected relay')
    if len(original) != 1:
        raise AssertionError('expected one short-lived ID')
    lab.wait(lambda: not lab.held(1), 'source did not release short-lived custody')
    lab.stop(1)
    lab.gate.unlink()
    (lab.inputs / '00000002.adu').unlink()
    (lab.inputs / 'stream').unlink()
    for record in saved.glob('*.adu'):
        record.replace(lab.inputs / record.name)
    lab.start(1)  # Original long-lived control data and EOF; same session and keys.
    lab.gate.touch()
    def coexisting_ids():
        """Identify both controls alongside the expiring bundle in one database snapshot."""
        ids = lab.held(2)
        if len(ids) == 3 and original <= ids:
            return ids

    together = lab.wait(coexisting_ids, 'short and long lifetimes never coexisted during the outage')
    controls = together - original
    lab.wait(lambda: lab.held(2) == controls, 'expired ID still held or controls lost while offline')
    elapsed = time.monotonic() - offered
    if elapsed < lifetime_ms / 1000:
        raise AssertionError(f'short bundle disappeared early after {elapsed:.3f}s')
    lab.no_delivery()
    lab.start(3)
    lab.wait(lab.finished, 'control delivery or custody drain failed after reconnection')
    return {'expired_id': next(iter(original)), 'expiry_observed_seconds': round(elapsed, 3), 'surviving_ids_before_reconnect': sorted(controls)}


def mixed_security(lab):
    """Restart a custodian with corrupted ciphertext on disk, then admit valid traffic."""
    # Keep the last hop down. Only the first payload is deliberately corrupted
    # after native protection. Use segment 9 so any bad publication is visible.
    data, eof = [(lab.inputs / f'{i:08}.adu').read_bytes() for i in range(2)]
    (lab.inputs / '00000001.adu').unlink()
    session = (lab.runtime / 'node1/session').read_bytes()
    (lab.inputs / '00000000.adu').write_bytes(next(segment_records(session, 9, b'reject me', 4096)))
    (lab.inputs / 'stream').touch()
    for n in (4, 3, 2):
        lab.start(n)
    lifetime_ms = 45000
    lab.start(1, BPNODE_DEMO_TAMPER_CIPHERTEXT='1', BPNODE_DEMO_BUNDLE_LIFETIME_MS=str(lifetime_ms))
    offered = time.monotonic()
    lab.gate.touch()
    bad = lab.wait(lambda: lab.held(4), 'corrupted record never entered final relay custody')
    if len(bad) != 1:
        raise AssertionError(f'expected one corrupted bundle, found {bad}')
    lab.wait(lambda: all(not lab.held(n) for n in (1, 2, 3)), 'upstream custody failed to clear')
    lab.stop(4)
    if lab.held(4) != bad:
        raise AssertionError('custody lost during relay shutdown')
    lab.start(4)
    lab.start(5)
    log = lab.run / 'node5.log'
    lab.wait(lambda: 'security rejected bundle at node=5' in log.read_text(errors='replace'),
             'receiver never rejected the recovered corrupt bundle')
    lab.no_delivery()
    if lab.held(4) != bad:
        raise AssertionError('final relay released custody on failed authentication')
    # The normal data and completion record use the same route and keys.
    for i, record in enumerate((data, eof), start=1):
        tmp = lab.inputs / 'next.pending'
        tmp.write_bytes(record)
        tmp.rename(lab.inputs / f'{i:08}.adu')
    lab.wait(lambda: not (lab.held(4) & bad), 'corrupt custody did not expire')
    elapsed = time.monotonic() - offered
    if elapsed < lifetime_ms / 1000:
        raise AssertionError(f'corrupt custody cleared before expiry at {elapsed:.2f}s')
    lab.wait(lab.finished, 'valid application records or final custody did not drain')
    return {'corrupt_id': next(iter(bad)), 'configured_lifetime_ms': lifetime_ms,
            'release_observed_seconds': round(elapsed, 3), 'authenticated_rejections':
            log.read_text(errors='replace').count('security rejected bundle at node=5')}


def relay_handshake(sender, receiver, sender_eid=b'ipn:40.0', receiver_eid=b'ipn:50.0'):
    """Forward the lab's unextended TCPCLv4 contact and session headers in protocol order."""
    for src, dst in ((sender, receiver), (receiver, sender)):
        contact = read_exact(src, 6)
        if contact != b'dtn!\x04\0':
            raise ValueError('unexpected TCPCL contact header')
        dst.sendall(contact)
    for src, dst, eid in ((sender, receiver, sender_eid), (receiver, sender, receiver_eid)):
        header = read_exact(src, 21)
        if header[0] != 7 or int.from_bytes(header[-2:], 'big') != len(eid):
            raise ValueError('unexpected TCPCL session header')
        rest = read_exact(src, len(eid) + 4)
        if rest != eid + bytes(4):
            raise ValueError('unexpected peer identity or extensions')
        dst.sendall(header + rest)


def forward_retry(lab, sender, receiver):
    """Forward the replacement duplex session until delivery and custody release are observable."""
    deadline = time.monotonic() + lab.timeout
    while time.monotonic() < deadline:
        check_nodes(lab.nodes, lab.run)
        if lab.finished():
            return
        ready, _, _ = select.select([sender, receiver], [], [], 0.2)
        for src in ready:
            data = src.recv(65536)
            if not data:
                raise EOFError('replacement session closed before custody drained')
            dst = receiver if src is sender else sender
            dst.sendall(data)
    raise TimeoutError('replacement TCPCL session did not complete delivery')


def connect_destination(lab, port):
    """Wait for the real listener to reopen without consuming a probe contact.

    The upstream socket may reconnect before the sink has finished closing
    the previous contact. Retry only connection refusal under the existing
    checkpoint deadline. The custody timer still starts at the original cut.
    """
    def connect():
        """Return the actual proxy socket, or defer while the listener is absent."""
        try:
            return socket.create_connection(('127.0.0.1', port), timeout=lab.timeout)
        except ConnectionRefusedError:
            return None

    return lab.wait(connect, 'destination listener unavailable')


def tcpcl_disconnect(lab):
    """Cut a genuine protected segment in flight, then allow the native relay to retry over a fresh session."""
    # Give only node 5 a separate listener. The proxy controls the last hop in both directions.
    destination = lab.port + 6
    lab.start(5, port=destination - 5)
    with socket.create_server(('127.0.0.1', lab.port + 5)) as listener:
        listener.settimeout(lab.timeout)
        for n in (3, 2, 1, 4):
            lab.start(n)
        sender, _ = listener.accept()
        with sender, connect_destination(lab, destination) as receiver:
            sender.settimeout(lab.timeout)
            relay_handshake(sender, receiver)
            # Expose only the data record; EOF will be new traffic on the replacement session.
            tail = lab.inputs / '00000001.adu'
            pending = tail.with_suffix('.pending')
            tail.rename(pending)
            (lab.inputs / 'stream').touch()
            lab.gate.touch()
            header = read_exact(sender, 22)
            kind, flags, _, extensions, length = struct.unpack('>BBQIQ', header)
            if (kind, flags, extensions) != (1, 3, 0) or not 1 < length <= 4096:
                raise ValueError('expected one bounded, complete TCPCL data segment')
            wire = read_exact(sender, length)
            blocks = cbor2.loads(wire)
            if not {11, 12} <= {b[0] for b in blocks[1:]}:
                raise AssertionError('interrupted bundle did not contain BIB and BCB')
            cut = length // 2
            # No transfer ACK can be valid. The configured custody timeout
            # must not hold the failed send once the next contact is usable.
            cut_at = time.monotonic()
            receiver.sendall(header + wire[:cut])
            receiver.shutdown(socket.SHUT_WR)
            if receiver.recv(1):
                raise AssertionError('receiver replied to an incomplete transfer')
        retained = lab.held(4)
        if len(retained) != 1 or lab.held(5):
            raise AssertionError('partial transfer changed custody ownership')
        lab.no_delivery()
        with closing(lab.database(4)) as db:
            retry_ms, = db.execute('SELECT retransmit_trigger FROM bundle_data WHERE bundle_id=?',
                                   (next(iter(retained)),)).fetchone()
        sender, _ = listener.accept()
        with sender, connect_destination(lab, destination) as receiver:
            sender.settimeout(lab.timeout)
            relay_handshake(sender, receiver)
            ready_at = time.monotonic()
            # Keep EOF gated until we observe the original source identity.
            retry_header = read_exact(sender, 22)
            kind, flags, _, extensions, size = struct.unpack('>BBQIQ', retry_header)
            if (kind, flags, extensions) != (1, 3, 0) or not 1 < size <= 4096:
                raise AssertionError('invalid retry segment')
            retry_wire = read_exact(sender, size)
            arrived = time.monotonic()
            if cbor2.loads(retry_wire)[0] != blocks[0] or lab.held(4) != retained:
                raise AssertionError('retry changed primary identity or prematurely released custody')
            if retry_ms <= 0 or 1000 * (arrived - cut_at) >= retry_ms:
                raise AssertionError('unacknowledged send waited for the full custody retry period')
            receiver.sendall(retry_header + retry_wire)
            pending.rename(tail)
            forward_retry(lab, sender, receiver)
    return {'declared_bytes': length, 'forwarded_bytes': cut, 'upstream_ids_after_cut': sorted(retained),
            'configured_retry_ms': retry_ms, 'cut_to_retry_ms': round(1000 * (arrived - cut_at), 2),
            'ready_to_retry_ms': round(1000 * (arrived - ready_at), 2)}


def main():
    """Run one fault on real native processes and write evidence only after checking final state."""
    cases = {'storage': storage_recovery, 'expiration': expiration_outage, 'disconnect': tcpcl_disconnect, 'mixed-security': mixed_security}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=cases)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True, help='new directory for evidence and node logs')
    parser.add_argument('--port-base', type=int, default=36500)
    parser.add_argument('--timeout', type=int, default=120, help='seconds per fault/recovery checkpoint')
    args = parser.parse_args()
    if not 1024 <= args.port_base <= 65529 or args.timeout <= 0:
        parser.error('choose a port base from 1024 through 65529 and a positive timeout')
    lab = Lab(args.run_dir.resolve(), args.build_dir.resolve(), args.port_base, args.timeout)
    try:
        evidence = lab.evidence
        evidence.update(cases[args.case](lab))
        lab.validate()
        evidence['final_custody'] = {n: sorted(lab.held(n)) for n in lab.nodes}
        if any(evidence['final_custody'].values()):
            raise AssertionError('custody returned after delivery')
        (lab.run / 'result.json').write_text(json.dumps(evidence, indent=2) + '\n')
        print(f'PASS {args.case}: {json.dumps(evidence)}')
    except Exception as error:
        # Preserve the ownership and retry timers before shutting down the nodes.
        rows = {}
        for node in lab.nodes:
            try:
                with closing(lab.database(node)) as db:
                    rows[node] = [dict(zip(('id', 'egress_attempted', 'retry_ms'), row))
                                  for row in db.execute('SELECT bundle_id, egress_attempted, retransmit_trigger '
                                                        'FROM bundle_data WHERE is_custodial=1 ORDER BY bundle_id')]
            except sqlite3.Error as db_error:
                rows[node] = str(db_error)
        lab.evidence.update(error=str(error), custody_at_failure=rows)
        (lab.run / 'failure.json').write_text(json.dumps(lab.evidence, indent=2) + '\n')
        raise
    finally:
        for node in sorted(lab.nodes):
            lab.stop(node)


if __name__ == '__main__':
    main()
