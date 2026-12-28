# Live OpenC3 COSMOS DTN ground node

## Operator guide

Open [COSMOS Core](http://127.0.0.1:2900) in a browser **inside the
AlmaLinux guest**. As the service owner, read the generated password
privately with `cat ~/dtn-moc/operator.password`. Select scope `DEFAULT`,
target `MOC`. In Command Sender send `BPNODE_CMD_NOOP` or
`BPNODE_CMD_SEND_STORAGE_HK`. In Packet Viewer select `BPNODE_STORAGE_HK`
and check for a changed `CCSDS_SEQUENCE` after requesting housekeeping.
The automated probe does both commands and checks the reply.

```bash
systemctl --user status moc-podman moc-cosmos dtn-moc --no-pager
python3 ~/dtn-moc/probe.py
grep 'No-op command' ~/dtn-moc/flight.log | tail -1
```

### Observed on AlmaLinux 10.3, 28 December 2026 UTC

* Eight rootless COSMOS 7.7.0 services ran and initialization exited 0.
  The DTNFSW 1.0.0 gem passed validation and loaded. Operator authentication
  was enabled. Native BPNode logged `No-op command. v7.0.5` and returned
  fresh 72-byte storage telemetry (MID 0x083A, length field 65). The
  authenticated probe passed again after restarting the ground node.
* The running MOC was node 5 of a native five-node transfer. The four
  temporary upstream nodes sent a 9,000-byte sample in three chunks plus
  EOF. The output matched the manifest and all five outstanding custody
  counts reached zero. The test stopped the upstream processes and left
  the MOC running. Idle CLA timeouts can occur while no upstream peer runs.
* The host had FIPS enabled and SELinux enforcing. This used a regular
  unconfined lab account and rootless containers. Dedicated BPNode domain
  confinement, a full VM reboot and flight authorization were not tested.
  The [standalone SPP matrix](spp.md) ran independently of this mission.

## Interface and trust boundaries

[package.py](../demo/moc/package.py) builds a single-target profile from
the existing [BPNode DTNFSW plugin](../bpnode/cosmos/plugin.txt), preserving
its license and reusing the packet headers, command definitions, storage
dictionary, time conversions and checksum and length protocols. It updates
legacy Ruby imports and namespaces in the generated copy. The upstream
plugin and its six-target FLEET procedures remain unchanged. The separate
[generic cFS plugin](../cfs-bundle/tools/cfs-cosmos-plugin) is unused.
BPLib handles bundle processing inside the native mission.

The [cFE monitor](../demo/moc/monitor.c) joins the operator's network
namespace through the launch script. Its loopback UDP command socket
on 1234 accepts only eight-byte unsegmented 0x1838 commands with matching
length, XOR checksum and function code 0 or 44. It reconstructs the command
on the software bus and wakes the demo command pipe because this mission
runs without SCH_LAB. It forwards storage telemetry to loopback UDP 2234.
Keep all processes in that namespace trusted. A checksum cannot authenticate
an operator. No remote actuation or general command injection is enabled
by this profile. Use separate authenticated and replay-protected controls
before extending this interface beyond the isolated lab. Custody release
alone cannot prove execution.

## Reproduce on a fresh x86-64 lab account

Use a dedicated private login with subordinate UID/GID maps, user systemd,
Podman (tested 6.1.4), nsenter, unshare, flock, OpenSSL, Git, curl and the
[native build prerequisites](quickstart.md). Start at the integration
repository root with submodules, BSL and shared QCBOR built. Use the native
Makefiles generator and paths without spaces. Set QCBOR to the installation
prefix with the shared libraries under lib. Reserve loopback port 2900.
The commands below use Bash and a fresh deployment only. Never restage an
active mission or commit its credentials, Redis ACLs, private keys or state.

```bash
set -euo pipefail
umask 077
export MOC_HOME="$HOME/dtn-moc" MOC_STORE="$HOME/dtn-moc-store"
mkdir -m 700 "$MOC_HOME" "$MOC_STORE" "$MOC_HOME/bin"
git clone https://github.com/OpenC3/cosmos-project.git "$MOC_HOME/cosmos"
git -C "$MOC_HOME/cosmos" checkout --detach 34c2d3d7c79e2217307a1ccb77c4fe3fc8cdfec5
(
  cd "$MOC_HOME/bin"
  file=docker-compose-linux-x86_64
  curl -fL "https://github.com/docker/compose/releases/download/v5.8.1/$file" -o "$file"
  echo "cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359  $file" | sha256sum -c -
  chmod 700 "$file"
  ln -s "$file" docker-compose
)
pod=(podman --root "$MOC_STORE/storage" --runroot "$XDG_RUNTIME_DIR/moc-run")
for name in buckets cosmos-cmd-tlm-api cosmos-init cosmos-script-runner-api operator redis traefik tsdb
do
  "${pod[@]}" pull "docker.io/openc3inc/openc3-$name:7.7.0"
done
bash demo/moc/configure.sh
B="$PWD/build/native"
export CMAKE_PREFIX_PATH="$QCBOR"
python3 demo/five_node.py build --build-dir "$B" --ltp --epp
bash demo/moc/stage.sh "$B" "$PWD/BSL/build/default" "$QCBOR/lib"
loginctl enable-linger "$USER"
bash "$MOC_HOME/units.sh"
"${pod[@]}" ps -a
```

Choose a private, persistent local filesystem with sufficient free space for
MOC_STORE before starting. The tested VM used a separate store under
/var/tmp because home space was limited. Keep that directory out of
temporary-file cleanup and plan durable storage before operational use.
The setup follows the [OpenC3 Podman guide](https://docs.openc3.com/docs/guides/podman)
with a dedicated user socket. Root inside the rootless containers maps to
the login user. The local override disables demo data, generates service
credentials and matching Redis ACL hashes, and lets TSDB inherit the
account limits. Keep this instance isolated during first login.

### Install and verify the BPNode profile

Wait for init to exit successfully and for the API to respond. In the
same shell, claim the unconfigured operator account once. The password
file is created exclusively. Never run first_login.py to reset a login.

```bash
curl -fsS --retry 30 --retry-all-errors --retry-delay 2 http://127.0.0.1:2900/openc3-api/auth/token-exists
python3 demo/moc/first_login.py
python3 demo/moc/package.py "$MOC_HOME/plugin"
"${pod[@]}" run --rm --user 0:0 -e VERSION=1.0.0 -v "$MOC_HOME/plugin:/project:Z" \
  -w /project --entrypoint gem docker.io/openc3inc/openc3-operator:7.7.0 \
  build openc3-cosmos-dtnfsw.gemspec
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/moc-podman.sock"
export OPENC3_USER_ID=0 OPENC3_GROUP_ID=0
dc() {
  (cd "$MOC_HOME/cosmos" && "$MOC_HOME/bin/docker-compose" --env-file .env --env-file .env.local \
    -p dtnmoc -f compose.yaml -f compose.override.yaml "$@")
}
for action in validate load
do
  dc run --rm -T --no-deps -v "$MOC_HOME/plugin:/openc3/local:z" -w /openc3/local \
    openc3-cosmos-cmd-tlm-api ruby /openc3/bin/openc3cli "$action" \
    /openc3/local/openc3-cosmos-dtnfsw-1.0.0.gem DEFAULT
done
```

Wait for MOC_INT to connect. Run the probe whenever needed. The delivery
check consumes the freshly staged sample once and refuses stale completion.
The nested user namespace gives the cFS processes a nonzero UID and GID.

```bash
python3 "$MOC_HOME/probe.py"
pid=$("${pod[@]}" inspect -f '{{.State.Pid}}' dtnmoc-openc3-operator-1)
"${pod[@]}" unshare nsenter -t "$pid" -n -- unshare --user --map-user=1001 --map-group=1001 -- \
  python3 demo/moc/check_delivery.py
```

If the operator container is recreated, run `systemctl --user restart dtn-moc`
to join the new namespace. If the Podman API restart leaves the UI
unreachable while the containers are healthy, use `dc restart openc3-traefik`
in the configured shell and rerun the probe. Monitor the size of flight.log,
the TSDB and the native storage. Keep the private Podman socket local.

## Original offline preflight

The [ERB check](../scripts/check_cosmos_moc.rb) previously rendered nine
templates for each of six targets with Ruby 3.3.14 and OpenC3 7.3.1-beta0
library files. All 54 passed. The original interfaces use UDP 1234–1239
and 2234–2239 with common message IDs. The offline check exercises no
commands or services. The [procedure inventory](standards-review/procedures.csv)
records references and syntax checks only.

```bash
ruby -I "$COSMOS_SOURCE/openc3/lib" scripts/check_cosmos_moc.rb
```

The [five-node flight test](spp-flight.md) selects SPP in the C and Rust
contact tables and verifies both directions through ION with a live COSMOS MOC.
