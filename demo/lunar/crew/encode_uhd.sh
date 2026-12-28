#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Encode a bounded, keyframe-aligned VP9 fixture for one suit.
set -euo pipefail
case "${2:-5000}" in
    2400) rate=2400k; buffer=1200k ;;
    1600) rate=1600k; buffer=800k ;;
    5000) rate=5M; buffer=2500k ;;
    3200) rate=3200k; buffer=1600k ;;
    *) echo "Expected 5000, 3200, 2400 or 1600 kbps" >&2; exit 2 ;;
esac
fps=${3:-20}
case "$fps" in 20|30) ;; *) echo "Expected 20 or 30 fps" >&2; exit 2 ;; esac
case "${4:-1}" in
    1) clip=30s; start=0; y=210; seconds=10 ;;
    2) clip=30s; start=5.15; y=50; seconds=10 ;;
    3) clip=8s; start=0.1; y=90; seconds=7 ;;
    *) echo "Expected camera 1, 2 or 3" >&2; exit 2 ;;
esac
ffmpeg -v error -nostdin -ss "$start" -i "client-test/moon-$clip.mp4" -an \
 -vf "crop=960:540:0:$y,scale=3840:2160:flags=bicubic,fps=$fps" -frames:v "$((seconds * fps))" \
 -c:v libvpx-vp9 -deadline realtime -cpu-used 6 -threads 4 -row-mt 1 -tile-columns 2 \
 -g "$fps" -lag-in-frames 0 -b:v "$rate" -minrate "$rate" -maxrate "$rate" -bufsize "$buffer" \
 -pix_fmt yuv420p -f ivf "${1:?new 4K fixture path}"
