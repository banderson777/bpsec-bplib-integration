#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Fresh OpenC3 7.7.0 project only. Generate credentials on the VM.
set -euo pipefail
umask 077
cd "$HOME/dtn-moc/cosmos"
[[ "$(git rev-parse --short=7 HEAD)" == 34c2d3d && ! -e .env.local && ! -e compose.override.yaml ]]
git diff --quiet -- openc3-redis/users.acl
(
  echo OPENC3_DEMO=false
  for key in TSDB REDIS BUCKET SR_REDIS SR_BUCKET SERVICE; do
      value=$(openssl rand -hex 20)
      echo "OPENC3_${key}_PASSWORD=$value"
  done
) > .env.local
python3 - <<'PY'
from pathlib import Path
import hashlib,re
env=dict(line.split('=',1) for line in Path('.env.local').read_text().splitlines() if '=' in line)
path=Path('openc3-redis/users.acl')
s=path.read_text()
for name,prefix in (('openc3',''),('scriptrunner','SR_')):
    digest=hashlib.sha256(env['OPENC3_'+prefix+'REDIS_PASSWORD'].encode()).hexdigest()
    s,count=re.subn(f'(?m)^(user {name} on )[>#]\\S+',lambda m:m[1]+'#'+digest,s)
    assert count==1
path.write_text(s)
PY
# Keep the unprivileged user's file and memory limits on AlmaLinux.
printf 'services:\n  openc3-tsdb:\n    ulimits: !reset {}\n' > compose.override.yaml
