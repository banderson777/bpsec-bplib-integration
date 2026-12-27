# SPDX-License-Identifier: Apache-2.0
"""Exercise two compiled security endpoints through a pair of keyless relays."""
import json
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import time

import cbor2
from relay_metrics import COUNTER_TABLE, TCP, accounting, command, resources
from test_ion import bundle, require

CLOCK = time.monotonic_ns


class Endpoint:
    """Exchange bounded records with one private compiled endpoint."""

    def __init__(self, stack, exe, root, role, epoch, base, *, prefix=(), reverse=None):
        """Connect the test control pipes. Actual CCS uses a separate UDP socket."""
        self.role = role
        self.path = root/role
        command = [*prefix, exe, role, str(epoch), str(base+61)]
        if reverse is not None:
            command.append(str(reverse))
        self.proc = subprocess.Popen(command, cwd=self.path,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                     stderr=stack.enter_context((self.path/'events').open('ab')))
        stack.callback(self.stop)
        require(self.read(5) == b'READY', role+' startup')

    def read(self, size):
        """Fail on early exit or a stalled endpoint."""
        out = bytearray()
        while len(out) < size:
            require(select.select([self.proc.stdout], [], [], 7)[0], self.role+' timeout')
            part = self.proc.stdout.read(size-len(out))
            require(part, self.role+' exited')
            out.extend(part)
        return bytes(out)

    def call(self, op, seq, packet=b''):
        """Send a command and return its bounded response."""
        request = struct.pack('!cII', op, seq, len(packet)) + packet
        require(self.proc.stdin.write(request) == len(request), 'short endpoint write')
        size = int.from_bytes(self.read(4), 'big')
        require(size <= 17000, 'endpoint length')
        return self.read(size)

    def stop(self):
        """Terminate only this test child and release its private sockets."""
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=5)
        self.proc.stdin.close()
        self.proc.stdout.close()


def drop_attempt(sock, base, frame, namespace, middle):
    """Interrupt forward traffic at the selected boundary in this private namespace."""
    require(namespace == Path('/proc/self/ns/net').readlink(), 'network isolation')
    dest = base+34 if middle else base+32
    protocol = 'tcp' if middle in TCP else 'udp'
    chain = ('ip', COUNTER_TABLE, 'outage')
    command('nft', 'add', 'chain', *chain, '{ type filter hook input priority -10; }')
    try:
        command('nft', 'add', 'rule', *chain, protocol, 'dport', str(dest), 'counter', 'drop')
        require(sock.sendto(frame, ('127.0.0.1', base+32)) == len(frame), 'short attempt')
        time.sleep(.60)
        require(not select.select([sock], [], [], 0)[0], 'delivery during contact loss')
        report = json.loads(command('nft', '-j', 'list', 'chain', *chain))['nftables']
        counters = [x['counter'] for r in report if 'rule' in r for x in r['rule']['expr'] if 'counter' in x]
        require(len(counters) == 1 and counters[0]['packets'] >= 1 and
                counters[0]['bytes'] > 28, 'loss not demonstrated')
        if not middle:
            require(counters[0] == {'packets': 1, 'bytes': len(frame)+28}, 'unexpected access traffic')
        return counters[0]
    finally:
        command('nft', 'flush', 'chain', *chain)
        command('nft', 'delete', 'chain', *chain)


def check_cteb(original, returned, row):
    """Compare one complete decoded type-13 block, including its exact body and CRC."""
    def blocks(wire):
        """Keep all occurrences so a duplicated offer cannot be accepted."""
        return [b for b in cbor2.loads(wire)[1:] if b[0] == 13]

    expected, actual = blocks(original), blocks(returned)
    require(len(expected) == 1, 'source custody block')
    if expected != actual:
        row['changed_cteb'] = True
        # Record only the diagnostic for this lab's two known relay IDs.
        if len(actual) == 1:
            before = cbor2.loads(expected[0][4])
            after = cbor2.loads(actual[0][4])
            for node in (16, 17):
                if (isinstance(before, list) and len(before) == 3 and before[0] == 17 and
                        before[2] == [2, [10, 0]] and after == [17, before[1], [2, [node, 0]]]):
                    row['rewritten_admin'] = [10, node]
        raise ValueError('custody transfer block changed in transit')
    row['cteb_checks'] = row.get('cteb_checks', 0)+1


def exercise(args, case, folder, base, profile, row, sock, stack, clocks, snapshot):
    """Run encryption, durable acceptance, then service outage and source recovery."""
    epoch = time.time_ns()//1000000 - 946684800000
    for role in ('source', 'sink'):
        (folder/role).mkdir(mode=0o700)
    for key in ('bcb', 'bib'):
        material = os.urandom(64 if key == 'bib' else 32)
        for role in ('source', 'sink'):
            (folder/role/key).write_bytes(material)

    def start(role):
        """Launch a new endpoint with the original keys and admission database."""
        return Endpoint(stack, args.secure_endpoint, folder, role, epoch, base)

    source, sink = start('source'), start('sink')
    target = ('127.0.0.1', base+32)

    def peers():
        """Order CPU and memory as relay 16, relay 17, source, destination."""
        return clocks + [[(~e.proc.pid << 3) | 2] for e in (source, sink)]

    def transmit(frame):
        """Submit at ingress and receive the adjacent pair's output."""
        require(sock.sendto(frame, target) == len(frame), 'short injection')
        return sock.recv(65535)

    def meter():
        """Allow deferred transport traffic to settle before reading byte counters."""
        time.sleep(.10)
        return accounting(case[0], folder, profile.chain)

    tunnel = args.opaque_custody
    middle = case[0] if args.interrupt_link else None
    if middle:
        require(row['profile']['boundary'] == 'IPv4', 'not an IP link')
        row['interrupt_link'] = True
    window = args.custody_window
    if window:
        row['window'] = window
    row['opaque'] = tunnel
    row['boundary'] = row.pop('profile')['boundary']
    row['ready'] = resources(peers())
    frame = source.call(b'S', 0)
    blocks = cbor2.loads(frame)
    require(any(b[0] == 12 for b in blocks[1:]), 'missing confidentiality block')
    damaged = bytearray(frame)
    damaged[-2] ^= 1
    sink.call(b'X', 0, damaged)
    sink.call(b'D', 0, transmit(frame))
    row['tamper'] = True
    if case[0] == 'tls' and case[1] == 'HDTN':
        log = (folder/'16/console.log').read_text()
        require(all(x in log for x in ('preverified=true', 'subjectAltName matches',
                                        'using secure protocol: TLSv1.3')), 'server identity')
    total = meter()
    row['phases'] = []
    for index, name in enumerate(('encrypted', 'custody', 'interrupted')):
        phase = dict(name=name, lat_ns=[], return_bytes=0)
        before = resources(peers())
        first = snapshot(peers())
        prior_cpu = 0
        begin = CLOCK()
        end = 16*index+16
        last = 0
        grouped = index and window
        old_calls = old_ns = 0
        groups = []
        for seq in range(end-15, end+1):
            if grouped:
                if seq > last:
                    # Isolate the interrupted offer. All other outstanding
                    # groups, including the short tail, commit without a sleep.
                    first_id = seq
                    last = seq if seq in (33, 34) else min(seq+window-1, end)
                    groups.append(last-seq+1)
                    for i in range(seq, last+1):
                        source.call(b'B' if i == last else b'P', i)
                frame = source.call(b'G', seq)
            else:
                frame = source.call(b'S', seq)
            outgoing = bundle(frame, crc=True) if tunnel and index else frame
            if seq == 34:
                lost = CLOCK()
                phase['dropped'] = drop_attempt(sock, base, outgoing, args.network, middle)
                phase['pause_ns'] = CLOCK()-lost
                if middle and middle not in ('udp', 'epp', 'bibe'):
                    # A transport retry may already be queued. Do not duplicate the BP offer.
                    sent = lost
                    timeout = sock.gettimeout()
                    try:
                        sock.settimeout(12)
                        received = sock.recv(65535)
                    finally:
                        sock.settimeout(timeout)
                else:
                    prior_cpu = snapshot(peers())[3] - first[3]
                    phase['old_source'] = resources(peers())[2]
                    if grouped:
                        old_calls, old_ns = struct.unpack('!QQ', source.call(b'M', 0))
                    source.stop()
                    require(source.proc.returncode == -signal.SIGKILL, 'source still alive')
                    source = start('source')
                    first[3] = 0
                    require(source.call(b'R', seq) == frame, 'ciphertext retry changed')
                    phase['retry_ns'] = CLOCK()-lost
                    sent = CLOCK()
                    received = transmit(outgoing)
            else:
                sent = CLOCK()
                received = transmit(outgoing)
            phase['lat_ns'].append(CLOCK()-sent)
            if tunnel and index:
                outer = cbor2.loads(received)
                require(outer[0][3:5] == [[2, [50, 1]], [2, [10, 1]]] and
                        outer[-1][0] == 1 and outer[-1][4] == frame, 'outer delivery')
                received = outer[-1][4]
            if index:
                check_cteb(frame, received, row)
            op = (b'L' if seq == last else b'F') if grouped else b'D'
            ack = sink.call(op, seq, received)
            if index:
                if grouped and seq < last:
                    require(not ack, 'premature acceptance')
                    continue
                start_id = first_id if grouped else seq
                require(len(ack) == 4*(seq-start_id+1), 'incomplete acceptance group')
                for i, (length,) in enumerate(struct.iter_unpack('!I', ack), start_id):
                    require(length > 0, 'missing acceptance')
                    phase['return_bytes'] += length+28
                    command_id = (b'K' if i == seq else b'J') if grouped else b'A'
                    source.call(command_id, i)
                if seq == 34:
                    phase['recovery_ns'] = CLOCK()-lost
                    phase['resume_ns'] = phase['recovery_ns']-phase['pause_ns']
            else:
                require(not ack, 'unsolicited acceptance')
        phase['elapsed_ns'] = CLOCK()-begin
        cpu = [v-u for u, v in zip(first, snapshot(peers()))]
        cpu[3] += prior_cpu
        phase['cpu_ns'] = cpu
        if grouped:
            admissions, origin_ns = struct.unpack('!QQ', source.call(b'M', 0))
            receipts, dest_ns = struct.unpack('!QQ', sink.call(b'M', 0))
            require(admissions+old_calls == 2*len(groups) and receipts == len(groups), 'commit counts')
            phase.update(groups=groups, commits=[admissions+old_calls, receipts],
                         store_ns=[origin_ns+old_ns, dest_ns])
        if index and os.getenv("LAB_PUBLISH"):
            phase["publish_ns"], = struct.unpack("!Q", sink.call(b"P", 0))
            require(phase["publish_ns"] > 0, "missing publication")
        current = meter()
        phase['adjacent_bytes'] = current-total
        require(phase['adjacent_bytes'] >= 65536, 'incomplete link counters')
        total = current
        phase.update(before=before, after=resources(peers()))
        source.call(b'V', 0)
        sink.call(b'V', 16*index)
        phase['retained'] = 16*index
        row['phases'].append(phase)
    row['verified_ccs'] = 32
    row['wrong_ccs_rejected'] = True
    # The final bundle keeps bounded C and Rust peers alive through the last sample.
    sink.call(b'D', 49, transmit(source.call(b'S', 49)))
    return [p['elapsed_ns'] for p in row['phases']]
