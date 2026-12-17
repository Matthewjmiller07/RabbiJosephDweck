#!/bin/zsh
# Choose a file in the macOS Open dialog that a web page just opened in Chrome (any size: the Chrome extension's own
# upload tool is capped at 10 MB). Needs Accessibility permission for Terminal.
#   pick_file.sh "/path/to/video.mp4"
f="$1"
[[ -f "$f" ]] || { echo "no such file: $f"; exit 1; }
osascript - "$f" <<'OSA'
on run argv
	set p to item 1 of argv
	tell application "Google Chrome" to activate
	delay 1.5
	tell application "System Events"
		tell process "Google Chrome"
			-- wait for the Open sheet/dialog
			repeat 20 times
				if exists sheet 1 of front window then exit repeat
				delay 0.5
			end repeat
			keystroke "g" using {command down, shift down}
			delay 1
			keystroke p
			delay 1
			key code 36 -- Return: go to the file
			delay 1.5
			key code 36 -- Return: Open
		end tell
	end tell
end run
OSA
