#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Initialize the local COSMOS Core UI once, without printing session material."""
import json
import os
from pathlib import Path
import secrets
import urllib.request as u

os.umask(0o077)
base = 'http://127.0.0.1:2900/openc3-api/auth/'
path = Path.home() / 'dtn-moc/operator.password'
if json.load(u.urlopen(base + 'token-exists', timeout=8))['result']:
    raise SystemExit('Operator authentication is already configured')
with path.open('x') as out:
    out.write(secrets.token_urlsafe(30) + '\n')
request = u.Request(base + 'set', json.dumps(dict(password=path.read_text().strip())).encode(),
                    {'Content-Type': 'application/json'})
u.urlopen(request, timeout=10).close()
if not json.load(u.urlopen(base + 'token-exists', timeout=8))['result']:
    raise SystemExit('Operator authentication was not configured')
print('Operator password stored in the private guest file', path)
