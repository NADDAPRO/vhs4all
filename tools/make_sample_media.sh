#!/usr/bin/env bash
# Make a fake "movie drive" for development: a few short H.264/AAC 1080p MP4s
# (same format as the real Resolve exports) plus some photos.
# Usage: tools/make_sample_media.sh [DEST] [SECONDS]   (default ~/vhs4all-media, 180 s)
set -euo pipefail
DEST="${1:-$HOME/vhs4all-media}"
SECS="${2:-180}"
mkdir -p "$DEST/Movies/.thumbs" "$DEST/Photos/Summer 1992"

mk() {  # name, test pattern
  local out="$DEST/Movies/$1.mp4"
  [ -f "$out" ] && return
  # Label goes in a text file so quotes/apostrophes in the name can't break the filter.
  local label; label="$(mktemp)"
  printf '%s  %%{pts:hms}' "$1" > "$label"
  ffmpeg -hide_banner -loglevel error -f lavfi -i "$2=size=1920x1080:rate=24000/1001:duration=$SECS" \
    -f lavfi -i "sine=frequency=440:duration=$SECS" \
    -vf "drawtext=textfile=$label:fontsize=72:fontcolor=white:box=1:boxcolor=black@0.6:x=(w-tw)/2:y=h-160" \
    -c:v libx264 -profile:v high -level 4.0 -preset veryfast -crf 28 -pix_fmt yuv420p \
    -c:a aac -b:a 192k -movflags +faststart "$out"
  rm -f "$label"
  ffmpeg -hide_banner -loglevel error -ss 5 -i "$out" -frames:v 1 -vf scale=480:-2 "$DEST/Movies/.thumbs/$1.jpg"
}
mk "1987 - Christmas at Grandma's" testsrc2
mk "1992 - Lake House Summer" smptehdbars
mk "Tape_07_FinalExport1080p" rgbtestsrc

cat > "$DEST/Movies/library.json" <<'JSON'
{ "files": { "Tape_07_FinalExport1080p.mp4": { "title": "Easter at the Farm", "year": 1995 } } }
JSON

for i in 1 2 3 4 5; do
  f="$DEST/Photos/Summer 1992/photo$i.jpg"
  [ -f "$f" ] || ffmpeg -hide_banner -loglevel error -f lavfi -i "testsrc2=size=1600x1200:duration=1" \
    -vf "hue=h=$((i*60)),drawtext=text='Photo $i':fontsize=160:fontcolor=white:x=(w-tw)/2:y=(h-th)/2" \
    -frames:v 1 "$f"
done
echo "Sample media in $DEST"
