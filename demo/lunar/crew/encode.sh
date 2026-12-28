#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Extract three distinct work areas from the two local simulation clips.
set -euo pipefail
out=${1:?camera asset directory}
mkdir -p "$out"
encode(){
 ffmpeg -v error -nostdin -ss "$2" -i "client-test/moon-$1.mp4" -an \
   -vf "crop=960:720:0:$3,scale=512:384,fps=20" -frames:v "$4" \
   -c:v libvpx-vp9 -deadline realtime -cpu-used 5 -threads 3 -g 20 \
   -lag-in-frames 0 -b:v 720k -minrate 720k -maxrate 720k -bufsize 360k \
   -f ivf "$out/$5.ivf"
}
encode 30s 0 140 98 1
encode 30s 5.15 50 91 2
encode 8s 0.1 90 79 3
