#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run as the MOC owner after staging a native mission and COSMOS stack.
set -euo pipefail
umask 077
M=$HOME/dtn-moc
G=${MOC_STORE:?Set MOC_STORE to the private Podman graph parent}
[[ "$G" = /* && -O "$G" && ! -L "$G" && "$G" =~ ^[A-Za-z0-9_./-]+$ ]]
[[ -f "$M/run/node5/cf/moc.so" && -x "$M/bin/docker-compose" ]]
units="$HOME/.config/systemd/user"
mkdir -p "$units"
cat > "$units/moc-podman.service" <<EOF
[Unit]
Description=DTN MOC private Podman API
[Service]
ExecStart=/usr/bin/flock --shared $G /usr/bin/podman --root $G/storage --runroot %t/moc-run system service --time=0 unix://%t/moc-podman.sock
Restart=on-failure
[Install]
WantedBy=default.target
EOF
cat > "$units/moc-cosmos.service" <<EOF
[Unit]
Description=OpenC3 COSMOS ground stack
Requires=moc-podman.service
After=moc-podman.service
[Service]
Type=oneshot
ExecStart=/bin/bash $M/start-stack.sh
RemainAfterExit=yes
Restart=on-failure
RestartSec=15
[Install]
WantedBy=default.target
EOF
cat > "$units/dtn-moc.service" <<EOF
[Unit]
Description=BPNode ground station with OpenC3 monitor
After=moc-cosmos.service
Wants=moc-cosmos.service
StartLimitIntervalSec=0
[Service]
Environment=MOC_STORE=$G
ExecStart=/bin/bash $M/monitor.sh
StandardOutput=append:$M/flight.log
StandardError=inherit
Restart=always
RestartSec=10
[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable moc-podman moc-cosmos dtn-moc
systemctl --user start dtn-moc
