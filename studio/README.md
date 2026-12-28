# Haftara Studio: raw recording → finished episode + reels → approval page

**One click:** in Finder, right-click the video Rabbi Dweck sent → **Quick Actions → RJD · Make Haftara Episode + Reels**.
Terminal opens and shows progress. When it's done you get a notification, and the approval page opens:
https://rabbijosephdweck.netlify.app/approve

From Terminal: `./run.sh "/path/Haftarat Noah 2026 - Beautiful People.mp4"` (or `python3 produce.py <video> --no-publish` to build without posting).

Name the file `Haftarat <Parasha> <Year> - <Title>.mp4` (`<Title> _ Haftarat <Parasha> <Year>.mp4` also works). The parasha and title on the cards come from the filename.

## What it makes (in `../Final/<Parasha> - <Title>/`)
- **Full episode, 16:9:** opening title card → opening logo card (the seal) → the class → closing card (YouTube · Spotify · the app).
  "A Touching Story" plays under the cards, ducks when he starts speaking and fades out a few seconds in. It comes back
  ducked about 16 seconds before the end, then rises over the closing card. You get a 1080p master for YouTube and a
  720p review copy for the approval page.
- **Reels, 9:16:** the parasha's name (large, gold) and the hook stay at the top all the way through (with the author underneath when
  the hook is a quote: `credit` in picks.json), captions run with the spoken word in gold, and nothing covers his face. All text, his face
  and the end cards stay inside `brand.SAFE_*`: the strictest margins across Instagram, Facebook, YouTube Shorts and TikTok (288px top,
  672px bottom, 192px on the right where the buttons are). `safezone.py <video>` checks every caption and card; run it after layout changes. Music plays quietly, ducked under his voice.
  Each reel ends on a card sending viewers to the full class on YouTube, Spotify or the app.

## How the reels are picked
`work/<slug>/picks.json`. If the file is missing, `claude -p` writes it using Rabbi Dweck's criteria: the point stated
in the first sentence, succinct, clear on one listen, stands alone, 30–50 seconds. To change a reel, edit its hook,
`start`/`end` or `fixes` (spelling fixes for garbled Hebrew, e.g. `["Me ye lechlanu.", "Mi yelech lanu?"]`), delete
that reel's MP4 in `Final/`, and run again. Everything else is cached, so only that reel is rebuilt.

## Files
- `brand.py`: the look (navy, cream Marcellus, gold rules, the seal) and the animated cards. Change the design here.
- `produce.py`: the pipeline (transcribe → pick → render → upload → approval page).
- `run.sh`: the launcher the Quick Action calls.
- Assets come from `../Assets/` (music, logo). The workflow lives in `~/Library/Services/`.

Needs ffmpeg, whisper-cli (+ `~/.cache/hyperframes/whisper/models/ggml-small.en.bin`), python3 with Pillow and numpy, and the `claude` CLI.

## Hands-off flow (2026-10-14)
1. **Inbox → production** (`watch.sh`, launchd `com.rjd.haftara-inbox`): a new video in the inbox folder (config.json `inbox`:
   the Dropbox folder "Haftara Videos - Parasha 2026-27" once the Dropbox app is installed) is produced once:
   Sofer.ai transcript → Parasha Reader Stage 1 (English PDF + editor Google Doc) → thumbnail → reels → full episode → /approve.
   `work/processed.txt` lists videos already done (delete a line to redo one).
2. **Approval → posting** (`poster.py`, launchd `com.rjd.haftara-poster`, every 15 min): items approved on /approve by an
   approver in config.json are uploaded in Chrome by `claude -p --chrome`: full episode → YouTube + Spotify for Creators;
   reels → YouTube Shorts + TikTok + Meta Business Suite. The week (Hebcal, Israel): full episode Wednesday 19:00; reels
   Thu 19:00 and Fri 10:00, then (if more are approved) Wed 10:00 and Tue 19:00. At most two before the episode, and those
   end on a "Coming soon: the full Parasha class is out this Wednesday" card (prerelease.py). One reel a day; extras don't post. Approve a week's reels together
   so the Clip #1, #2… numbers follow the order they go out. `post_mode`: "draft" (private/drafts, for checking) or "live".
3. **Pings** (`notify.py`): Mac notification + ntfy push to the topic in config.json, at every finished stage and every post.
   On /approve a reel can be given an earlier date (e.g. to record when a hand-posted one went out), and an approved reel
   has a **Post now** button: the next pass publishes it, whatever the date or week (never on Shabbat).
Keys: `secrets.json` (Sofer.ai). Chrome must stay signed in to YouTube, Spotify for Creators, TikTok and Meta Business Suite.

## Several versions of one item (2026-12-27)
An item in `approvals.json` can carry `versions` (first = default). `/approve` shows one card with a version switcher; **Approve saves the
version on screen** in `dweck_reel_picks.style`, and `poster.py` uses that version's `file` (and, for the full episode, that version's chapters:
the description's `texts`).

- `versions.py reels <video>`: each pick in both looks, classic (navy) and "expanded" (the room continues above and below him), no music.
  The expanded look needs a plate from Descript, `work/<slug>/expand/<id>-expanded.mp4`:
  1. `versions.py reels` writes the clean clip `expand/<id>-43.mp4`. Import it into a 1080×1920 Descript composition, set the layer to X 540, Y 1005, W 1080.
  2. In the Descript app: Transform → Expand the Frame (Underlord and the MCP can't run it). It costs about 5 AI credits per second.
     To halve that, speed the clip up 2× first; `expanded_reel` notices and slows the plate down again.
  3. Export 1080p as the plate. Descript redraws him slightly, so the real footage always goes back on top, aligned automatically.
  4. Check every moment his hands move: Descript invents hands. Fix with `patch` in picks.json (see `patch_plate`; use a piece expanded at normal
     speed, or a hands-down moment) and `raise` (hides a stray fingertip at the seam).
- `versions.py stills <video>` / `epic <video>`: the epic full cut, from `work/<slug>/epic.json` (cold open lines, chapters, source panels, closer framing; times in class seconds). Check the stills before the long render.
- `prerelease.py <reel>`: the coming-Wednesday ending, for each no-music file.
- `publish_versions.py <video>`: uploads and writes `approvals.json` from `work/<slug>/publish.json`; it doesn't commit.
