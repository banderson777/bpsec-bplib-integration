#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the local COSMOS API, send two allowed commands and require fresh BPNode telemetry."""
import json
import os
from pathlib import Path
import time
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:2900/openc3-api/'


def post(endpoint, data, token=None):
    """Talk to the loopback-only web service without printing credentials."""
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = token
    with urlopen(Request(BASE + endpoint, json.dumps(data).encode(), headers), timeout=10) as resp:
        return resp.read()


def main():
    """Authenticate as the local operator and check the CCSDS storage packet."""
    home = Path(os.environ.get('MOC_HOME', Path.home() / 'dtn-moc'))
    password = (home / 'operator.password').read_text().strip()
    token = post('auth/verify', {'password': password}).decode().strip()

    def api(method, *args):
        """Fail on JSON-RPC errors."""
        reply = json.loads(post('api', dict(jsonrpc='2.0', method=method, params=list(args),
                                            keyword_params={'scope': 'DEFAULT'}, id=1), token))
        if 'error' in reply:
            raise RuntimeError(reply['error']['message'])
        return reply['result']

    def telemetry(key):
        """Read one field of the local storage packet."""
        return api('tlm', 'MOC BPNODE_STORAGE_HK ' + key)

    previous = telemetry('CCSDS_SEQUENCE')
    api('cmd', 'MOC BPNODE_CMD_NOOP')
    time.sleep(.3)
    api('cmd', 'MOC BPNODE_CMD_SEND_STORAGE_HK')
    for attempt in range(50):
        # A cold cFE restart can reuse the previous sequence number.
        if attempt == 5:
            api('cmd', 'MOC BPNODE_CMD_SEND_STORAGE_HK')
        time.sleep(.2)
        current = telemetry('CCSDS_SEQUENCE')
        if current is not None and current != previous:
            fields = {k: telemetry(k) for k in ('CCSDS_STREAMID', 'CCSDS_LENGTH', 'BYTES_MEM_IN_USE',
                                               'BYTES_MEM_FREE', 'TIME_MONOTONIC_CNT')}
            if fields['CCSDS_STREAMID'] != 0x83a or fields['CCSDS_LENGTH'] != 65:
                raise RuntimeError('wrong cFE packet layout')
            print('PASS fresh MOC housekeeping', current, fields)
            return
    raise TimeoutError('no new storage packet')


if __name__ == '__main__':
    main()
