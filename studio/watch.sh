#!/bin/zsh
# Inbox watcher (run by launchd: ~/Library/LaunchAgents/com.rjd.haftara-inbox.plist).
# Each new video in the inbox folders is produced once: Sofer.ai transcript → Parasha Reader → thumbnail → full episode
# → reels → /approve. Dropbox videos are usually online-only placeholders, so each one is first read
# into the local Videos folder (that downloads it in full), and produced from there. Finished videos are listed in work/processed.txt; failed ones in
# work/failed.txt with their size (delete the line to try again; a new upload with a different size is retried anyway).
export PATH="/usr/local/bin:/opt/homebrew/bin:/Library/TeX/texbin:$HOME/.local/bin:$PATH"
cd "$(dirname "$0")" || exit 1
LOCAL="$(cd ../Videos && pwd)"
inboxes=("${(@f)$(python3 -c 'import json,os;[print(p) for p in json.load(open("config.json"))["inbox"] if os.path.isdir(p)]')}")
ledger=work/processed.txt failed=work/failed.txt
mkdir -p work && touch "$ledger" "$failed"
mkdir work/.lock 2>/dev/null || exit 0           # one run at a time
trap 'rmdir work/.lock' EXIT

for inbox in $inboxes; do
for f in "$inbox"/*.(mp4|mov|m4v|MP4|MOV)(N); do
  name=$(basename "$f")
  grep -qxF "$name" "$ledger" && continue
  size=$(stat -f %z "$f")
  grep -qxF "$name $size" "$failed" && continue
  # wait until the upload / copy has finished: size unchanged for 60s
  sleep 60; [[ "$(stat -f %z "$f")" != "$size" || "$size" -lt 1000000 ]] && continue
  src="$f"
  if [[ "$(cd "$inbox" && pwd)" != "$LOCAL" ]]; then
    src="$LOCAL/$name"
    if [[ ! -f "$src" || "$(stat -f %z "$src")" != "$size" ]]; then
      python3 notify.py "${name%.*}" "New video in Dropbox. Downloading it ($((size / 1000000)) MB)…"
      # read, not cp: cp of an online-only Dropbox file fails ("Resource deadlock avoided"); reading downloads it
      cat "$f" > "$src.partial" && [[ "$(stat -f %z "$src.partial")" == "$size" ]] && mv "$src.partial" "$src" || { rm -f "$src.partial"; echo "$name $size" >> "$failed"
        python3 notify.py "${name%.*}" "Couldn't download it from Dropbox."; continue; }
    fi
  fi
  echo "$name" >> "$ledger"
  python3 notify.py "${name%.*}" "New video found. Starting: Sofer.ai transcript → Reader → thumbnail → episode → reels"
  if ! ./run.sh "$src" > "work/${name%.*}.log" 2>&1; then
    grep -vxF "$name" "$ledger" > "$ledger.tmp"; mv "$ledger.tmp" "$ledger"
    echo "$name $size" >> "$failed"
    python3 notify.py "${name%.*}" "Stopped: $(tail -1 "work/${name%.*}.log" | cut -c1-150)"
  fi
done
done
