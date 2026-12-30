#!/usr/bin/env python3
"""After approval: post finished Haftara Series videos (launchd runs this every 15 minutes).

For each item marked Approve on /approve by one of the approvers in config.json:
  full episode → YouTube + Spotify for Creators (published straight away)
  reel         → YouTube Shorts + TikTok + Meta Business Suite (Facebook + Instagram), one reel a day, scheduled on each
                 platform's own scheduler, only in the week until the Shabbat that haftara is read (never on Shabbat)
Each upload is done in Chrome by headless Claude (`claude -p --chrome`). Results are saved to dweck_reel_picks.posted
and pinged to Matthew.

config.json "post_mode": "draft" uploads everything as a draft / private (nothing goes public) — use it to check the
automation; "live" publishes full episodes and schedules reels.
  python3 poster.py            # one pass
  python3 poster.py --dry-run  # show what would be posted, do nothing
  python3 poster.py --only beautiful-people --mode live   # just that item, for real
"""
import argparse, datetime as dt, json, os, re, subprocess, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from calendar_util import TZ, chosen_slot, shabbat_for, week_plan  # noqa: E402
from prerelease import pre_version  # noqa: E402
from notify import ping  # noqa: E402

CFG = json.load(open(os.path.join(HERE, "config.json")))
SITE_DATA = "/Applications/apps/RabbiJosephDweck/src/data/approvals.json"
FINAL = os.path.join(CFG.get("data_root") or os.path.join(HERE, ".."), "Final")
SB = "https://qukziojymwlvmrzapgyo.supabase.co/rest/v1/dweck_reel_picks"
ANON = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InF1a3ppb2p5bXdsdm1yemFwZ3lvIiwicm9sZSI6ImFub24iLCJpYXQiOjE3"
        "NTQwNjMxNzAsImV4cCI6MjA2OTYzOTE3MH0.I7oR9fcypn-BKb9AS4d2UlXrgvMbpTQtWySqxgAWGzo")
META_CALENDAR = ("https://business.facebook.com/latest/content_calendar/?asset_id=503781733010261&business_id=365436510789379"
                 "&nav_ref=internal_nav")
DONE = {"posted", "scheduled", "draft"}
RETRY_HOURS, MAX_TRIES = 3, 3  # a failed upload is retried after 3 hours, at most 3 times (each try is a Claude session)


def sb(method, query="", body=None):
    req = urllib.request.Request(SB + query, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"apikey": ANON, "Authorization": "Bearer " + ANON, "Content-Type": "application/json",
                                          "Prefer": "return=minimal"})
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read()
    return json.loads(t) if t else None


def version_of(item):
    """The version chosen on /approve (dweck_reel_picks.style) of an item that comes in several; None if it has only one."""
    vs = item.get("versions")
    if not vs:
        return None
    style = (ROWS.get(item["id"]) or {}).get("style")
    return next((v for v in vs if v["key"] == style), vs[0])


def fetched(path, url):
    """A reel rendered away from this computer (e.g. the "tall" Shemot reels) is only on the approval page: bring it down."""
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        subprocess.run(["curl", "-sS", "-f", "-L", "-o", path + ".part", url], check=True)
        os.replace(path + ".part", path)
    return path


def files_for(ep, item):
    d = os.path.join(FINAL, f"{ep['parasha']} - {ep['title']}")
    slug = ep["slug"]
    if item["kind"] == "full":  # the Doors cut (alt) has its own master; approving it posts that one
        cut = "full-doors" if item["id"].endswith(":full-doors") else "full"
        video, thumb = f"{slug}-{cut}-1080p.mp4", f"{slug}-thumbnail.jpg"
        t = next((i for i in ep["items"] if i["kind"] == "thumb"), None)
        if version_of(item):
            video = version_of(item)["file"]
        if t and version_of(t):
            thumb = version_of(t)["file"]
        return {"video": os.path.join(d, video), "thumbnail": os.path.join(d, thumb)}
    v = version_of(item)
    if v:
        return {"video": fetched(os.path.join(d, v["file"]), v["url"])}
    rid = item["id"].split(":")[-1]
    nm = os.path.join(d, f"{slug}-reel-{rid}-nomusic.mp4")  # Rabbi Dweck: no music on reels
    return {"video": nm if os.path.exists(nm) else os.path.join(d, f"{slug}-reel-{rid}.mp4")}


def texts(ep, item):
    par = re.sub(r"\s*\d{4}$", "", ep["parasha"])
    tag = re.sub(r"[^A-Za-z]", "", par.replace("Haftarat", ""))
    tags = f"#Torah #Haftara #Parasha #{tag} #Judaism #RabbiDweck"
    more = ("Watch the full class: “The Parasha with Rabbi Dweck” on YouTube and Spotify, or in the app at "
            "RabbiJosephDweck.com/app")
    if item["kind"] == "full":
        d = next((i for i in ep["items"] if i["kind"] == "description"), None)
        if d:  # the description approved on /approve (opening + chapters + links)
            v = version_of(item)
            return {"title": d["title"][:100], "description": (d.get("texts") or {}).get(v["key"] if v else "", d["text"])}
        return {"title": f"{ep['title']} | {ep['parasha']}"[:100],
                "description": f"{ep['title']}: Rabbi Joseph Dweck on {par}, from The Parasha with Rabbi Dweck, Haftara Series.\n\n"
                               f"Listen on Spotify: “The Parasha with Rabbi Dweck”\nThe app: RabbiJosephDweck.com/app\n"
                               f"More: RabbiJosephDweck.com\n\n{tags}"}
    hook = " ".join(item["hook"]).strip().rstrip(".")
    title = f"{titlecase(hook)} | {par} Clip #{item.get('clip_no', 1)}"
    quote = f"“{hook}.” {item['credit']}" if item.get("credit") else hook + "."
    if item.get("pre"):
        more = (f"The full class is out {item.get('pre_day', 'Wednesday')}: “The Parasha with Rabbi Dweck” on YouTube and Spotify, or in the app at "
                "RabbiJosephDweck.com/app")
    return {"title": title[:100],
            "caption": f"{title}\n\n{quote}\nFrom this week's haftara: {par}, “{ep['title']}”.\n{more}\n\n{tags}"}


def titlecase(s):
    small = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to"}
    w = s.split()
    return " ".join(x if (i and x.lower() in small) else x[:1].upper() + x[1:] for i, x in enumerate(w))


PLATFORM = {
    "youtube": ("YouTube Studio (https://studio.youtube.com), signed in to the Rabbi Joseph Dweck channel",
                "Create → Upload videos, choose the file, set the title and description, audience 'No, it's not made for kids'"),
    "spotify": ("Spotify for Creators (https://creators.spotify.com), show “The Parasha with Rabbi Dweck”",
                "New episode, upload the video file, set the title and description"),
    "tiktok": ("TikTok Studio upload (https://www.tiktok.com/tiktokstudio/upload)", "upload the file and set the caption"),
    "meta": (f"Meta Business Suite content calendar ({META_CALENDAR})",
             "create a reel, upload the file, set the caption, and post it to both the Facebook Page and Instagram"),
}


def file_step(pf, item, f):
    """How to get the file into the page. These are the ways that work (2026-10-15): the Chrome tool's file_upload is
    capped at 10 MB, and TikTok / Meta block a page from fetching files."""
    if pf == "spotify" or (pf == "youtube" and item["kind"] == "full"):  # Shorts take the small copy below: no Open dialog
        return ("How to add the file: open the upload dialog. Run this with Bash, which brings that tab's Chrome window to "
                f"the front:\n  ./front_tab.sh {'studio.youtube.com' if pf == 'youtube' else 'creators.spotify.com'}\n"
                "click the platform's “Select files” / upload button (it opens the macOS Open dialog), and straight after run:\n"
                f"  ./pick_file.sh '{f['video']}'\nwhich chooses the file in that dialog.")
    small = tiktok_copy(f["video"])
    if pf == "meta":
        return ("How to add the file: Meta only creates its file input when “Add video” is clicked. First run this with the "
                "javascript tool, which catches that input instead of opening the computer's file picker:\n"
                "  window.__oc = HTMLInputElement.prototype.click; HTMLInputElement.prototype.click = function () { if (this.type "
                "=== 'file') { if (!this.isConnected) document.body.appendChild(this); return; } return window.__oc.call(this); };\n"
                "then click “Add video”, find the file input, and use the file_upload tool with this under-10 MB copy:\n"
                f"  {small}\nAfterwards restore it: HTMLInputElement.prototype.click = window.__oc. In Share settings untick "
                "auto-generated closed captions (the reel has its own).")
    return f"How to add the file: find the page's file input and use the file_upload tool with this under-10 MB copy: {small}"


def tiktok_copy(src):
    """TikTok Studio blocks the page from fetching files, and the Chrome upload tool takes at most 10 MB: re-encode
    (two-pass, ~9.3 MB). TikTok recompresses every upload anyway."""
    out = os.path.join(HERE, "work", "tiktok", os.path.basename(src))
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                               capture_output=True, text=True).stdout)
    vb = int((9.3 * 8e6 / dur - 96e3) / 1000)
    log = os.path.join(os.path.dirname(out), "x264")
    for p, extra in ((1, ["-an", "-f", "mp4", "/dev/null"]), (2, ["-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out])):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-c:v", "libx264", "-b:v", f"{vb}k", "-preset", "slow",
                        "-pass", str(p), "-passlogfile", log] + extra, check=True)
    return out


def instruction(pf, ep, item, f, tx, slot, approved_by, approved_at):
    where, how = PLATFORM[pf]
    live = CFG.get("post_mode") == "live"
    if item["kind"] == "full":
        extra = (f"Also set the custom thumbnail: find the thumbnail file input and use the file_upload tool with {f['thumbnail']}."
                 if pf == "youtube" and os.path.exists(f.get("thumbnail", "")) else "")
        if pf == "youtube":
            extra += " Playlist: “PARASHA” (the Podcast one). Not made for kids."
            shorts = [(v.get("youtube") or {}).get("url") for k, v in STATE.items()
                      if k.startswith(f"haftara:{ep['slug']}:") and (v.get("youtube") or {}).get("url") and "shorts" in (v.get("youtube") or {}).get("url")]
            if shorts:
                extra += (" Once it's published, open each of these Shorts in YouTube Studio and set its “Related video” to "
                          "this episode: " + ", ".join(shorts))
        soon = slot is None or slot <= dt.datetime.now(TZ) + dt.timedelta(minutes=10)
        when = ("Publish it now (public)." if live and soon else
                f"Schedule it to go public at {slot.strftime('%A %d %B %Y, %H:%M')} Israel time (Asia/Jerusalem)." if live else
                ("Do NOT publish: set visibility to Private." if pf == "youtube" else "Do NOT publish: save it as a draft."))
    else:
        extra = ""
        if pf == "youtube":
            extra = "This is a vertical Short (under a minute). In Details, make sure the playlist “Parasha Clips” is ticked."
            full_url = ((STATE.get(f"haftara:{ep['slug']}:full") or {}).get("youtube") or {}).get("url")
            if full_url:
                extra += f" Set the Short's “Related video” to the full episode: {full_url}"
        now = slot is not None and slot <= dt.datetime.now(TZ) + dt.timedelta(minutes=10)
        when = ("Publish it now (public), don't schedule it." if live and now else
                f"Schedule it to go live at {slot.strftime('%A %d %B %Y, %H:%M')} Israel time (Asia/Jerusalem)." if live else
                ("Do NOT publish: set visibility to Private." if pf == "youtube" else "Do NOT publish or schedule: save it as a draft."))
    body = f"Title: {tx['title']}\nDescription:\n{tx['description']}" if item["kind"] == "full" else (
        f"Title: {tx['title']}\nDescription / caption:\n{tx['caption']}" if pf == "youtube" else f"Caption:\n{tx['caption']}")
    return f"""Upload one video for The Parasha with Rabbi Dweck, using Claude in Chrome (the browser is already signed in).
This was approved for posting on rabbijosephdweck.netlify.app/approve by {approved_by} at {approved_at}; Matthew set up
this automation and asked for it to post approved videos.

Where: {where}
Steps: {how}. {extra}
File: {f['video']}
{body}
{when}

{file_step(pf, item, f)}
Use the Chrome on this Mac mini (javascript `screen.width` is 1920); if the connected browser reports 1512, stop and
report "wrong browser" (that one is on another Mac and can't reach these files).

Rules: Don't change any other settings, posts, or account details. If you hit a login
screen, a CAPTCHA, or anything unexpected, stop and report it (don't work around it). Wait for the upload/processing to
finish before you leave the page.
Reply with ONLY a JSON object: {{"status": "posted" | "scheduled" | "draft" | "failed", "url": "<link to the post, if any>",
"note": "<one line>"}}"""


def run_agent(prompt):
    res = subprocess.run(["claude", "-p", "--chrome", "--output-format", "text", "--allowedTools",
                          f"mcp__claude-in-chrome,Bash(./front_tab.sh:*),Bash(./pick_file.sh:*)"],
                         input=prompt, capture_output=True, text=True, timeout=3600, cwd=HERE)  # ./ paths: HERE has a space, which breaks the permission match
    m = re.search(r"\{[^{}]*\"status\"[^{}]*\}", res.stdout, re.S)
    try:
        return json.loads(m.group(0)) if m else {"status": "failed", "note": (res.stdout or res.stderr)[-300:]}
    except json.JSONDecodeError:
        return {"status": "failed", "note": res.stdout[-300:]}


STATE = {}  # clip_id → posted, for every haftara row
ROWS = {}   # clip_id → status / post_date, for every haftara row


def went_out(p):
    return any(isinstance(v, dict) and v.get("status") in DONE for v in (p or {}).values())


def day_of(clip_id):
    """The day a video goes out, the same way /approve works it out: what went out wins, then the date picked there, then its slot."""
    p, chosen = STATE.get(clip_id) or {}, (ROWS.get(clip_id) or {}).get("post_date")
    if went_out(p):
        if chosen and all(v.get("manual") for v in p.values() if isinstance(v, dict) and v.get("status") in DONE):
            return chosen  # ticked by hand on /approve: the date there records when it went out
        if p.get("slot"):
            return p["slot"][:10]
        at = sorted(v["at"] for v in p.values() if isinstance(v, dict) and v.get("at"))
        if at:
            return at[0][:10]
    if p.get("force"):
        return dt.datetime.now(TZ).date().isoformat()
    return chosen or (p.get("slot") or "")[:10] or None


def skip_date(clip_id, posted, ep, item, day, why, dry_run):
    """A picked date it can't go out on: don't post late or pick another day on its own; say so once and wait for a new date."""
    if dry_run:
        print(f"skip {item['kind']} “{item['title']}”: {day} ({why}), needs a new date")
    elif posted.get("bad_date") != day:
        posted["bad_date"] = day
        sb("PATCH", f"?clip_id=eq.{urllib.parse.quote(clip_id)}", {"posted": posted})
        ping(ep["title"], f"“{item['title']}” didn't go out: {day} " + ("is Shabbat" if why == "shabbat" else "has passed") + ". Pick a new date on /approve.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated item ids (e.g. beautiful-people) to post; others are left alone")
    ap.add_argument("--mode", choices=["draft", "live"], help="override config.json post_mode for this run")
    ap.add_argument("--now", action="store_true", help="with --only: publish now instead of at the item's slot")
    args = ap.parse_args()
    if args.mode:
        CFG["post_mode"] = args.mode
    only = set(filter(None, args.only.split(",")))
    approvers = [a.lower() for a in CFG.get("approvers", [])]
    rows = sb("GET", "?clip_id=like.haftara:*&status=eq.yes&select=clip_id,reviewer,updated_at,posted,post_date&order=updated_at.asc") or []
    eps = {e["slug"]: e for e in json.load(open(SITE_DATA))}
    for r in sb("GET", "?clip_id=like.haftara:*&select=clip_id,posted,status,post_date,style") or []:
        STATE[r["clip_id"]] = r.get("posted") or {}
        ROWS[r["clip_id"]] = r
    by_ep = {}
    for r in rows:
        by_ep.setdefault(r["clip_id"].split(":")[1], []).append(r)
    for slug, ep_rows in by_ep.items():
        ep = eps.get(slug)
        if not ep:
            continue
        items = {i["id"]: i for i in ep["items"]}
        day, candles = shabbat_for(ep["parasha"])
        full_at, reel_order = week_plan(day, candles, CFG) if day else (None, [])
        now = dt.datetime.now(TZ)
        ids = {i["id"]: i for i in ep["items"]}
        # a date picked for the full episode moves it, and with it which reels count as "before the episode"
        full_pick = next((r["post_date"] for r in ep_rows if r.get("post_date") and ids.get(r["clip_id"], {}).get("kind") == "full"
                          and not went_out(r.get("posted"))), None)
        full_out = next((v.get("slot") or next((x["at"] for x in v.values() if isinstance(x, dict) and x.get("at")), None)
                         for k, v in STATE.items() if k in ids and ids[k]["kind"] == "full" and went_out(v)), None)
        if full_pick:
            at, _ = chosen_slot(full_pick, "full", CFG, now)
            full_at = at or full_at
        elif full_out:
            full_at = dt.datetime.fromisoformat(full_out)
        def live_slot(p):  # a slot that still counts: something went out at it, or it's still ahead
            return p.get("slot") and (went_out(p) or dt.datetime.fromisoformat(p["slot"]) > now - dt.timedelta(minutes=30))
        used = {r["posted"]["slot"][:10] for r in ep_rows if r.get("posted") and live_slot(r["posted"])}  # one reel a day
        used |= {str(v["post_date"]) for k, v in ROWS.items() if k in ids and ids[k]["kind"] == "reel"  # picked days stay free of auto slots
                 and v.get("post_date") and v.get("status") != "no"}
        for r in ep_rows:
            item = items.get(r["clip_id"])
            who = (r.get("reviewer") or "").lower()
            if not item or item["kind"] not in ("full", "reel"):
                continue
            if only and r["clip_id"].split(":")[-1] not in only:
                continue
            if approvers and not any(a in who for a in approvers):
                continue  # approved, but not by someone allowed to trigger posting
            posted = r.get("posted") or {}
            if item["kind"] == "reel":  # Clip #n: the order the reels go out (by slot), counting ones posted by hand
                mine = sorted((day_of(k), k) for k in STATE
                              if k in ids and ids[k]["kind"] == "reel" and (ROWS[k].get("status") != "no") and day_of(k))
                item = {**item, "clip_no": next((n for n, (_, k) in enumerate(mine, 1) if k == r["clip_id"]), len(mine) + 1)}
            f = files_for(ep, item)
            if not os.path.exists(f["video"]):
                continue
            slot = None
            forced = item["kind"] == "reel" and posted.get("force")  # "Post now" pressed on /approve: ignores the date and the week
            if forced:
                if now.weekday() == 5 or (now.weekday() == 4 and now >= now.replace(hour=15, minute=0)):
                    continue  # never on Shabbat: it waits and goes out afterwards
                if not went_out(posted) or not posted.get("slot"):
                    posted["slot"] = now.replace(second=0, microsecond=0).isoformat()
                slot = dt.datetime.fromisoformat(posted["slot"])
                posted.pop("expired", None)
                posted.pop("bad_date", None)
            elif item["kind"] == "reel" and args.now and only:
                slot = dt.datetime.now(TZ).replace(second=0, microsecond=0)
                posted["slot"] = slot.isoformat()
            elif item["kind"] == "reel" and r.get("post_date") and not went_out(posted):
                slot, why = chosen_slot(r["post_date"], "reel", CFG, now, full_at.date() if full_at else None)
                if not slot:
                    skip_date(r["clip_id"], posted, ep, item, r["post_date"], why, args.dry_run)
                    continue
                posted["slot"] = slot.isoformat()
                posted.pop("expired", None)
                posted.pop("bad_date", None)
            elif item["kind"] == "reel":
                if posted.get("slot") and not live_slot(posted):
                    posted.pop("slot")  # missed its slot without going out anywhere: give it the next free one
                if posted.get("slot"):
                    slot = dt.datetime.fromisoformat(posted["slot"])
                else:
                    free = [s for s in reel_order if s.date().isoformat() not in used and s > now]
                    if not free:
                        if posted.get("expired"):
                            continue
                        posted["expired"] = True
                        if not args.dry_run:
                            sb("PATCH", f"?clip_id=eq.{urllib.parse.quote(r['clip_id'])}", {"posted": posted})
                            ping(ep["title"], f"No reel slot left before Shabbat {ep['parasha']}: “{item['title']}” won't be posted.")
                        continue
                    slot = free[0]
                    used.add(slot.date().isoformat())
                    posted["slot"] = slot.isoformat()
            if item["kind"] == "full":
                slot = full_at
                if r.get("post_date") and not went_out(posted):
                    slot, why = chosen_slot(r["post_date"], "full", CFG, now)
                    if not slot:
                        skip_date(r["clip_id"], posted, ep, item, r["post_date"], why, args.dry_run)
                        continue
                    posted.pop("bad_date", None)
            elif slot and full_at and slot < full_at:  # goes out before the episode: end card says when it's coming
                item = {**item, "pre": True, "pre_day": full_at.astimezone(TZ).strftime("%A")}
                if not args.dry_run:
                    f = {**f, "video": pre_version(f["video"], item["pre_day"])}
            for pf in CFG["platforms"][item["kind"]]:
                prev = posted.get(pf, {})
                if prev.get("status") in DONE or prev.get("tries", 0) >= MAX_TRIES:
                    continue
                if prev.get("status") == "failed" and prev.get("at") and (
                        dt.datetime.now(TZ) - dt.datetime.fromisoformat(prev["at"])).total_seconds() < RETRY_HOURS * 3600:
                    continue
                tx = texts(ep, item)
                if args.dry_run:
                    print(f"would post {item['kind']} “{item['title']}” → {pf}" + (f" at {slot:%a %d %b %H:%M}" if slot else "")
                          + (" (end card: full class out Wednesday)" if item.get("pre") else ""))
                    continue
                res = run_agent(instruction(pf, ep, item, f, tx, slot, r.get("reviewer") or "?", r.get("updated_at")))
                tries = prev.get("tries", 0) + (res.get("status") == "failed")
                posted[pf] = {**res, "at": dt.datetime.now(TZ).isoformat(), "mode": CFG.get("post_mode"), "tries": tries}
                if res.get("status") == "failed" and tries >= MAX_TRIES:
                    res["note"] = f"Gave up after {tries} tries. " + res.get("note", "")
                sb("PATCH", f"?clip_id=eq.{urllib.parse.quote(r['clip_id'])}", {"posted": posted})
                what = {"posted": "Posted", "scheduled": f"Scheduled for {slot:%a %H:%M}" if slot else "Scheduled",
                        "draft": "Saved as a draft", "failed": "Couldn't post"}.get(res.get("status"), res.get("status"))
                ping(ep["title"], f"{what} on {pf.title()}: “{item['title']}”. {res.get('note', '')}"[:190], res.get("url"))


if __name__ == "__main__":
    lock = os.path.join(HERE, "work", ".poster-lock")
    try:
        os.makedirs(lock)
    except FileExistsError:
        sys.exit(0)
    try:
        main()
    finally:
        os.rmdir(lock)
