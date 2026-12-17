#!/bin/zsh
# Bring the Chrome window whose tab URL contains $1 to the front (so a "Select files" click opens the macOS Open dialog).
#   front_tab.sh studio.youtube.com
osascript - "$1" <<'OSA'
on run argv
  set needle to item 1 of argv
  tell application "Google Chrome"
    repeat with w in windows
      set i to 0
      repeat with t in tabs of w
        set i to i + 1
        if URL of t contains needle then
          set active tab index of w to i
          set minimized of w to false
          set index of w to 1
          activate
          return "front"
        end if
      end repeat
    end repeat
  end tell
  return "not found"
end run
OSA
