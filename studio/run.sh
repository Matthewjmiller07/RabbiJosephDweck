#!/bin/zsh
# Launcher for the Finder Quick Action "RJD · Make Haftara Episode + Reels" (and handy from Terminal):
#   run.sh "<video from Rabbi Dweck>.mp4"
export PATH="/usr/local/bin:/opt/homebrew/bin:$HOME/.local/bin:$PATH"
cd "$(dirname "$0")" || exit 1
f="$1"
if [[ -z "$f" ]] || ! ffprobe -v error -select_streams v:0 -show_entries stream=codec_type -of csv=p=0 "$f" 2>/dev/null | grep -q video; then
  echo "Not a video file: $f"
  exit 1
fi
echo "▶ $(basename "$f")"
log="work/$(basename "${f%.*}").log"
mkdir -p work
python3 -u produce.py "$f" 2>&1 | tee "$log"
link=$(grep -o 'https://rabbijosephdweck.netlify.app/approve[^ ]*' "$log" | tail -1)
if [[ -n "$link" ]]; then
  osascript -e "display notification \"Ready for approval\" with title \"RJD · $(basename "${f%.*}")\" sound name \"Glass\""
  sleep 120 && open "$link" &
  echo "\n✓ Done. Approval page (opens when the site has deployed): $link"
else
  osascript -e "display notification \"Something went wrong — see Terminal\" with title \"RJD · $(basename "${f%.*}")\" sound name \"Basso\""
  exit 1
fi
