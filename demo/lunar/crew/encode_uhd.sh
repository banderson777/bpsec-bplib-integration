#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Replace suit 1 in a private copy of the crew fixtures.
set -euo pipefail
case "${2:-5000}" in
    5000) rate=5M; buffer=2500k ;;
    3200) rate=3200k; buffer=1600k ;;
    *) echo "Expected 5000 or 3200 kbps" >&2; exit 2 ;;
esac
fps=${3:-20}
case "$fps" in 20|30) ;; *) echo "Expected 20 or 30 fps" >&2; exit 2 ;; esac
ffmpeg -v error -nostdin -i client-test/moon-30s.mp4 -an \
 -vf "crop=960:540:0:210,scale=3840:2160:flags=bicubic,fps=$fps" -frames:v "$((10 * fps))" \
 -c:v libvpx-vp9 -deadline realtime -cpu-used 6 -threads 4 -row-mt 1 -tile-columns 2 \
 -g "$fps" -lag-in-frames 0 -b:v "$rate" -minrate "$rate" -maxrate "$rate" -bufsize "$buffer" \
 -pix_fmt yuv420p -f ivf "${1:?new 4K fixture path}"
