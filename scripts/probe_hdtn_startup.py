# SPDX-License-Identifier: Apache-2.0
"""Force the real router socket to run before the first capability install in a disposable build."""
import argparse
import json
from pathlib import Path


def inject(root):
    """Delay only the capability installation. Keep the original socket and link handlers."""
    path = root/'module/ingress/src/receive.cpp'
    text = path.read_text()
    edits = [
        ('    AllOutductCapabilitiesTelemetry_t aoct;',
         '    bool observedRouter = false;\n    AllOutductCapabilitiesTelemetry_t aoct;'),
        ('if (m_aoctNeedsProcessing.load(std::memory_order_relaxed) &&',
         'if (observedRouter && m_aoctNeedsProcessing.load(std::memory_order_relaxed) &&'),
        ('            if (items[2].revents & ZMQ_POLLIN) { //events from Router',
         '''            if (items[2].revents & ZMQ_POLLIN) { //events from Router
                if (!observedRouter) {
                    LOG_INFO(subprocess) << "LAB forcing router before initial capabilities";
                    observedRouter = true;
                }''')]
    if 'LAB forcing router' in text:
        raise ValueError('already instrumented')
    for old, new in edits:
        if text.count(old) != 1:
            raise ValueError('unexpected ingress source')
        text = text.replace(old, new)
    path.write_text(text)


def check(folder, stage):
    """Require the scheduling witness and expected failure or verified end-to-end recovery."""
    row, = map(json.loads, (folder/'results.jsonl').read_text().splitlines())
    if row['case'] != ['udp', 'HDTN', 'ION']:
        raise ValueError('wrong case')
    log = (folder/'udp-HDTN-ION/16/console.log').read_text(errors='replace')
    forced = log.index('LAB forcing router before initial capabilities')
    installed = log.index('Ingress received initial 1 outduct telemetries')
    lost = log.find('link up message received with out of bounds outductArrayIndex 0')
    ready = log.find('Ingress sending bundles to egress for outductArrayIndex=0')
    if stage == 'before':
        valid = (forced < lost < installed and ready == -1 and
                 row.get('error') == 'RuntimeError node 16 startup failed (status None)')
    else:
        valid = (forced < installed < ready and lost == -1 and 'error' not in row and
                 row['verified_ccs'] == row['cteb_checks'] == 32 and row['tamper'] and
                 row['wrong_ccs_rejected'] and row['interrupt_link'] and not row['opaque'])
    if not valid:
        raise ValueError(f'unexpected {stage} result')
    print(stage, 'verified', 'lost link' if stage == 'before' else 'direct delivery')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['inject', 'before', 'after'])
    parser.add_argument('path', type=Path)
    args = parser.parse_args()
    if args.mode == 'inject':
        inject(args.path)
    else:
        check(args.path, args.mode)
