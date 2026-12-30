#!/usr/bin/env python3
"""One click: a raw Haftara recording from Rabbi Dweck → finished full episode + reels, posted to the approval page.

  python3 produce.py "<video.mp4>" [--no-publish] [--skip-full] [--skip-reels] [--only id,id]
  python3 produce.py <slug> --add-pre   (add the pre-Wednesday reel versions to an episode already on /approve)

Steps (each is cached in work/<slug>/ so a re-run only redoes what changed):
  1. transcribe: Sofer.ai (Torah-tuned, word timings; ~$0.70 a class), local whisper if Sofer is unavailable
  2. pick reel clips: work/<slug>/picks.json — written by `claude -p` with Rabbi Dweck's reel criteria if it doesn't exist
     (edit it by hand to change hooks / cuts, then re-run)
  2a. Parasha Reader: Stage 1 of the parasha-reader skill (English 2-page PDF + English editor Google Doc), via headless Claude
  2b. YouTube thumbnail: the series template filled with the parasha + title, made on Higgsfield (GPT Image 2.5, Flare,
      high, 2688×1520) through headless Claude and its Higgsfield connector (~2.75 credits)
  2c. YouTube description: opening in his voice + chapter timestamps (shifted for the opening cards) + series links
  3. full episode, 16:9: opening title card → opening logo card → the class → closing card,
     with "A Touching Story" ducked under the opening (ending just after the class starts) and rising into the closing card
  4. reels, 9:16: hook band on top, captions under it, his face in a clear 1080×1080 window, ducked music, end card
  5. publish: upload to Supabase Storage (dweck-reels/reels/haftara/<slug>/), add the episode to the site's
     approval page (src/data/approvals.json), commit + push that file → Netlify deploys /approve
"""
import argparse, base64, glob, json, os, re, shutil, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402
from notify import ping  # noqa: E402

# Assets/ and Final/ live outside the repo (config.json "data_root"), next to the old studio folder
DATA_ROOT = json.load(open(os.path.join(HERE, "config.json"))).get("data_root") or os.path.join(HERE, "..")
ASSETS = os.path.join(DATA_ROOT, "Assets")
MUSIC = os.path.join(ASSETS, "A Touching Story.wav")
OUT_ROOT = os.path.join(DATA_ROOT, "Final")
WORK_ROOT = os.path.join(HERE, "work")
SITE = "/Applications/apps/RabbiJosephDweck"
SITE_URL = "https://rabbijosephdweck.netlify.app"
WHISPER_MODEL = os.path.expanduser("~/.cache/hyperframes/whisper/models/ggml-small.en.bin")
WHISPER_PROMPT = ("Torah, Hashem, HaKadosh Baruch Hu, Rambam, Chazal, Hakhamim, mitzvah, Shabbat, Haftarah, Isaiah, Jeremiah, "
                  "Yeshayahu, Navi, pasuk, Am Yisrael")
SB = "https://qukziojymwlvmrzapgyo.supabase.co"
ANON = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InF1a3ppb2p5bXdsdm1yemFwZ3lvIiwicm9sZSI6ImFub24iLCJpYXQiOjE3"
        "NTQwNjMxNzAsImV4cCI6MjA2OTYzOTE3MH0.I7oR9fcypn-BKb9AS4d2UlXrgvMbpTQtWySqxgAWGzo")
FIX = [(r"\bHaggadosh\b|\bHagadosh\b|\bHakadosh\b", "HaKadosh"), (r"\b[Hh]aqamim\b|\b[CcHh]+achamim\b", "Hakhamim"), (r"\bBaruch\b", "Barukh"), (r"\bDevarim\b", "Debarim"),
       (r"\bIshaiah\b", "Isaiah"), (r"\bPasuch\b|\bPasukh\b", "pasuk"), (r"\bTebah\b", "teivah"), (r"\b[Hh]aftarran\b|\b[Hh]aftarah\b", "Haftara"),
       (r"\bGod\b", "G-d"), (r"\bAvraham\b", "Abraham"), (r"\bAvinu\b", "Abinu"), (r"\bRabbeinu\b", "Rabbenu")]
MUSIC_END = 104.5  # "A Touching Story" decays to silence after ~104s: treat this as its musical end, fade ourselves
CARD_VOL, UNDER_VOL = 0.85, 0.16  # music level over cards / under speech (plus sidechain ducking)
XF = 0.8         # crossfades between cards
XF_END = 1.0     # class → closing card
NAVY_HEX = "0x0f2b4f"


def log(*a):
    print("·", *a, flush=True)


def run(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def duration(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                capture_output=True, text=True, check=True).stdout)


def parse_name(path):
    """'Haftarat Noah 2026 - Beautiful People.mp4' or 'Jews are Blind _ Haftarat Bereshit 2026.mp4' → (parasha, title)."""
    base = os.path.splitext(os.path.basename(path))[0]
    # " - " between parts; also "Lekh Lekha 2026-Beyond Your Limits" (no spaces after the year)
    parts = [p.strip() for p in re.split(r"\s+[-_–|]\s+|(?<=\b\d{4})\s*[-_–|]\s*", base) if p.strip()]
    par = next((p for p in parts if re.search(r"haftar", p, re.I)), parts[0])
    rest = [p for p in parts if p != par]
    return par, (rest[0] if rest else par)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ───────── 1 · transcript (Sofer.ai — built for Torah audio — with whisper as a fallback) ─────────
SECRETS = json.load(open(os.path.join(HERE, "secrets.json"))) if os.path.exists(os.path.join(HERE, "secrets.json")) else {}
SOFER = "https://api.sofer.ai"


def sofer(method, path, body=None):
    key = os.environ.get("SOFER_API_KEY") or SECRETS.get("sofer_api_key")
    # Sofer's edge rejects Python's default user-agent
    req = urllib.request.Request(SOFER + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "rjd-studio/1.0"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def sofer_transcribe(src, work, title):
    """Word-timed transcript from Sofer.ai (≈$1.20 per hour of audio). Hebrew comes back as transliteration."""
    raw = os.path.join(work, "sofer.json")
    if not os.path.exists(raw):
        mp3 = os.path.join(work, "audio-sofer.mp3")
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "48k", mp3])
        log("transcribing with Sofer.ai…")
        tid = sofer("POST", "/v1/transcriptions/", {"audio_file": base64.b64encode(open(mp3, "rb").read()).decode(), "info": {
            "model": "v1", "title": title, "primary_language": "en", "hebrew_word_format": ["en"], "num_speakers": 1}})
        for _ in range(720):  # up to 4 hours
            st = sofer("GET", f"/v1/transcriptions/{tid}/status")["status"]
            if st in ("COMPLETED", "FAILED", "CANCELLED", "INSUFFICIENT_FUNDS"):
                break
            time.sleep(20)
        if st != "COMPLETED":
            raise RuntimeError(f"Sofer.ai transcription {st}")
        json.dump(sofer("GET", f"/v1/transcriptions/{tid}?filter_hebrew_word_format=en"), open(raw, "w"))
        os.remove(mp3)
    d = json.load(open(raw))
    words = [{"t": re.sub(r"</?i>", "", w["word"]).strip(), "a": w["start"], "b": w["end"]} for w in d["timestamps"]]
    return [w for w in words if w["t"]], re.sub(r"</?i>", "", d["text"])


def whisper_transcribe(src, work):
    log("transcribing with whisper (~1/3 real time)…")
    wav, base = os.path.join(work, "audio.wav"), os.path.join(work, "whisper")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ar", "16000", "-ac", "1", wav])
    run(["whisper-cli", "-m", WHISPER_MODEL, "-f", wav, "-ml", "1", "-sow", "-oj", "-of", base, "-t", str(os.cpu_count() or 4),
         "--prompt", WHISPER_PROMPT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.remove(wav)
    words = []
    for s in json.load(open(base + ".json"))["transcription"]:
        t = s["text"].strip()
        if not t or t[0] in "[(":
            continue
        a, b = s["offsets"]["from"] / 1000, s["offsets"]["to"] / 1000
        if words and t[0] in ",.?!;:'\"":
            words[-1]["t"] += t; words[-1]["b"] = b
            continue
        words.append({"t": t, "a": a, "b": b})
    return words, " ".join(w["t"] for w in words)


def srt_time(t):
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def transcribe(src, work, title=""):
    """words.json (word timings for cuts and captions) + transcript.srt / transcript.txt (for the Parasha Reader)."""
    out = os.path.join(work, "words.json")
    if os.path.exists(out):
        return json.load(open(out))
    try:
        words, text = sofer_transcribe(src, work, title)
    except Exception as e:  # no key, no credit, network: fall back to local whisper
        log(f"Sofer.ai unavailable ({e}); using whisper")
        words, text = whisper_transcribe(src, work)
    json.dump(words, open(out, "w"))
    open(os.path.join(work, "transcript.txt"), "w").write(text)
    cues, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 14 or (w["t"][-1:] in ".?!" and len(cur) >= 5):
            cues.append(cur); cur = []
    if cur:
        cues.append(cur)
    with open(os.path.join(work, "transcript.srt"), "w") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(c[0]['a'])} --> {srt_time(c[-1]['b'])}\n{' '.join(w['t'] for w in c)}\n\n")
    return words


def sentences(words):
    out, cur = [], []
    for w in words:
        cur.append(w)
        if w["t"].rstrip("\"'")[-1:] in ".?!" or len(cur) >= 40:
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


# ───────── 2 · picks ─────────
PICK_PROMPT = """You are choosing short vertical reels (Instagram/TikTok/Shorts) from a Haftara class by Rabbi Joseph Dweck.

Rabbi Dweck's own bar for a reel (he rejected earlier clips that missed it):
- The point is stated in the FIRST sentence. No warm-up.
- Succinct: nothing to cut. Clear on one listen.
- Stands alone: zero dependency on the rest of the class (no "as we said", no unexplained references).
- 30 to 50 seconds of speech. Ends on a finished thought.
- Avoid: recitations of verses without explanation, thank-yous, classroom admin, sarcasm or politically charged lines that could be risky out of context.

Pick the {n} best passages (they post one a day until the Shabbat this haftara is read). For each, give exact start/end times taken from the transcript timestamps
(start = the timestamp of the first sentence you keep, end = the end timestamp of the last sentence you keep),
and a 2-line hook for the top of the reel: his idea in his words, at most 26 characters per line.
Spell the hook the house way: "G-d" (never "God"), Sephardic transliteration (Abraham Abinu, Moshe Rabbenu, ב = b,
ח = h, כ = kh, צ = ts: kohi, mahazik, Hakhamim, mitsvot, Haftara with no final h).
If the hook or the passage is a quote from someone else (a writer, thinker, rabbi), add "credit": the person's name as he
attributes it (e.g. "Elisabeth Kübler-Ross"); it is shown under the hook. Leave it out otherwise.

Reply with ONLY a JSON array, no prose:
[{"id": "short-kebab-id", "start": 123.4, "end": 160.2, "hook": ["line one", "line two"], "credit": "optional", "why": "one sentence"}]

Transcript (each line: [start-end seconds] sentence):
"""


def reel_count(parasha):
    """One reel per day left before the Shabbat this haftara is read (Sun–Fri), at least 3 so there's a choice."""
    try:
        from calendar_util import shabbat_for, reel_slots
        day, candles = shabbat_for(parasha)
        return max(3, min(6, len(reel_slots(day, candles)) + 1)) if day else 5
    except Exception:
        return 5


def auto_picks(words, work, n=5):
    path = os.path.join(work, "picks.json")
    if os.path.exists(path):
        return json.load(open(path))
    if not shutil.which("claude"):
        log("no picks.json and no `claude` CLI: skipping reels")
        return []
    log("choosing reel clips with Claude (Rabbi Dweck's criteria)…")
    lines = [f"[{s[0]['a']:.1f}-{s[-1]['b']:.1f}] " + " ".join(w["t"] for w in s) for s in sentences(words)]
    res = subprocess.run(["claude", "-p", "--output-format", "text"], input=PICK_PROMPT.replace("{n}", str(n)) + "\n".join(lines),
                         capture_output=True, text=True, timeout=900)
    m = re.search(r"\[\s*\{.*\}\s*\]", res.stdout, re.S)
    if not m:
        log("couldn't read clip picks from Claude:", res.stdout[:300], res.stderr[:300])
        return []
    picks = json.loads(m.group(0))
    json.dump(picks, open(path, "w"), indent=1, ensure_ascii=False)
    return picks


def snap(words, start, end, exact=False):
    """Cut on sentence boundaries near the requested times: back up to the start of the sentence that `start` falls in,
    run on to the end of the sentence that `end` falls in (each within a couple of seconds)."""
    ends = lambda w: w["t"].rstrip("\"'”")[-1:] in ".?!"
    i = next(k for k, w in enumerate(words) if w["a"] >= start - 0.35)
    while not exact and i > 0 and not ends(words[i - 1]) and start - words[i - 1]["a"] < 1.5:
        i -= 1
    j = max(k for k, w in enumerate(words) if w["b"] <= end + 0.6)
    back = next((k for k in range(j, i, -1) if ends(words[k]) and words[k]["b"] >= end - 3.0), None)
    if back is not None:
        j = back
    else:
        while j + 1 < len(words) and not ends(words[j]) and words[j + 1]["b"] - end < 2.0:
            j += 1
    inside = words[i:j + 1]
    # pad the cut, but never into a neighbouring word (a reel ended on "…walk you through. I am," with a fixed 0.55s)
    a = inside[0]["a"] - min(0.12, max(0.0, inside[0]["a"] - words[i - 1]["b"] - 0.05) if i > 0 else 0.12)
    b = inside[-1]["b"] + min(0.55, max(0.05, words[j + 1]["a"] - inside[-1]["b"] - 0.08) if j + 1 < len(words) else 0.55)
    return a, b, inside


def pick_span(words, pick):
    """(start, end, words) of a pick in source time. A pick with "segments": [[start, end], …] is several passages joined
    into one reel (e.g. a setup and its conclusion with a digression cut out); each passage is snapped on its own.
    "exact": true starts on the word at `start`, even mid-sentence (e.g. to drop "He says," before a quote)."""
    if not pick.get("segments"):
        return snap(words, pick["start"], pick["end"], pick.get("exact", False))
    segs = [snap(words, s, e) for s, e in pick["segments"]]
    return segs[0][0], segs[-1][1], [w for _, _, ins in segs for w in ins]


def splice_source(src, words, pick, work):
    """Join a multi-segment pick's passages into one temporary 1080p source (hard cuts, 40 ms audio fades at each join).
    Returns (path, words on its timeline, duration)."""
    segs = [snap(words, s, e) for s, e in pick["segments"]]
    out = os.path.join(work, f"splice-{pick['id']}.mp4")
    cmd, fc, ws, off = ["ffmpeg", "-v", "error", "-y"], "", [], 0.0
    for k, (a, b, inside) in enumerate(segs):
        cmd += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src]
        fc += (f"[{k}:v]setpts=PTS-STARTPTS,fps={brand.FPS},setsar=1[v{k}];"
               f"[{k}:a]asetpts=PTS-STARTPTS,aresample=48000,afade=t=in:d=0.04,afade=t=out:st={b - a - 0.04:.3f}:d=0.04[a{k}];")
        ws += [{**w, "a": w["a"] - a + off, "b": w["b"] - a + off} for w in inside]
        off += b - a
    fc += "".join(f"[v{k}][a{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[v][a]"
    run(cmd + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
               "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", out.replace(".mp4", ".mov")])
    return out.replace(".mp4", ".mov"), ws, off


def clean_words(ws, fixes):
    out = []
    for w in ws:
        t = w["t"]
        for pat, rep in FIX:
            t = re.sub(pat, rep, t)
        for piece in re.split(r'["“”]+', t):  # quotes glue words together in whisper output
            if piece.strip():
                out.append({**w, "t": piece.strip()})
    for src, dst in fixes:  # per-clip spelling fixes, e.g. garbled Hebrew: ["Me ye lechlanu.", "Mi yelech lanu?"]
        s, d = src.split(), dst.split()
        i = 0
        while i <= len(out) - len(s):
            if [w["t"] for w in out[i:i + len(s)]] == s:
                rep = [{**out[i + min(k, len(s) - 1)], "t": t} for k, t in enumerate(d)]
                out[i:i + len(s)] = rep
                i += len(d)
            else:
                i += 1
    return out


# ───────── audio graph helpers ─────────
def env(points):
    """Piecewise-linear volume envelope [(t, v), …] → ffmpeg expression in t."""
    expr = f"{points[-1][1]}"
    for (t0, v0), (t1, v1) in reversed(list(zip(points, points[1:]))):
        expr = f"if(lt(t,{t1:.3f}),{v0}+({v1}-{v0})*(t-{t0:.3f})/{max(0.001, t1 - t0):.3f},{expr})"
    return f"if(lt(t,{points[0][0]:.3f}),{points[0][1]},{expr})"


DUCK = "sidechaincompress=threshold=0.02:ratio=8:attack=20:release=450:makeup=1"


# ───────── 3 · full episode ─────────
def silence(sec, label):
    return f"anullsrc=r=48000:cl=stereo,atrim=0:{sec:.3f},aformat=sample_fmts=fltp:channel_layouts=stereo[{label}];"


STEREO = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def full_audio(src, work, T, C, total):
    """Episode soundtrack: the class (loudness-normalised) from T, "A Touching Story" under the opening cards (ducking as he
    starts, gone a few seconds in) and again from ~16s before the end, rising over the closing card. Leading silence is real
    samples (not a timestamp offset) so the opening music survives the mix."""
    out = os.path.join(work, "full-audio.m4a")
    if os.path.exists(out):
        return out
    M = MUSIC_END
    tail = min(M, total - C + 16)
    E = total - tail
    m1 = env([(0, 0.0), (0.6, CARD_VOL), (T - 0.4, CARD_VOL), (T + 0.8, UNDER_VOL), (T + 2.0, UNDER_VOL), (T + 4.5, 0.0)])
    m2 = env([(0, 0.0), (3.0, UNDER_VOL), (C - E - 0.8, UNDER_VOL), (C - E + 1.2, CARD_VOL), (tail - 2.5, CARD_VOL), (tail, 0.0)])
    fc = (
        silence(T, "s0") + silence(E, "s1") +
        f"[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,{STEREO}[spn];"
        f"[s0][spn]concat=n=2:v=0:a=1,apad=whole_dur={total:.3f},asplit[sp][key];"
        f"[1:a]{STEREO},atrim=0:{T + 5:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{m1}',apad=whole_dur={total:.3f}[mu1];"
        f"[1:a]{STEREO},atrim={M - tail:.3f}:{M:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{m2}'[t2];"
        f"[s1][t2]concat=n=2:v=0:a=1,apad=whole_dur={total:.3f}[mu2];"
        f"[mu1][mu2]amix=inputs=2:normalize=0:duration=longest[mus];"
        f"[mus][key]{DUCK}[duck];"
        f"[sp][duck]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f},alimiter=limit=0.95[a]"
    )
    log("mixing episode soundtrack…")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-i", MUSIC, "-filter_complex", fc, "-map", "[a]", "-c:a", "aac", "-b:a", "192k", out])
    return out


def full_plan(src, work, parasha, title, W=1920, H=1080):
    cards = {}
    for name, make in (("title", lambda: brand.TitleCard(W, H, parasha, title)), ("logo", lambda: brand.LogoCard(W, H)),
                       ("closing", lambda: brand.ClosingCard(W, H))):
        path = os.path.join(work, f"card-{name}.mp4")
        if not os.path.exists(path):
            log(f"rendering {name} card…")
            brand.render(make(), path, W, H)
        cards[name] = (path, duration(path))
    td, ld, cd = cards["title"][1], cards["logo"][1], cards["closing"][1]
    T = td + ld - 2 * XF                 # class starts
    C = T + duration(src) - XF_END       # closing card starts
    return cards, td, T, C, C + cd


def build_full(src, work, out_dir, parasha, title):
    stem = slugify(parasha + " " + title)
    master = os.path.join(out_dir, f"{stem}-full-1080p.mp4")
    review = os.path.join(out_dir, f"{stem}-full-review-720p.mp4")
    if os.path.exists(master) and os.path.exists(review):
        return master, review
    W, H = 1920, 1080
    cards, td, T, C, total = full_plan(src, work, parasha, title, W, H)
    log(f"full episode: class at {T:.1f}s, closing at {C / 60:.1f} min, total {total / 60:.1f} min")
    audio = full_audio(src, work, T, C, total)
    fc = (
        f"[2:v]fps={brand.FPS},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,settb=AVTB[talk];"
        f"[0:v]fps={brand.FPS},setsar=1,format=yuv420p,settb=AVTB[c0];[1:v]fps={brand.FPS},setsar=1,format=yuv420p,settb=AVTB[c1];"
        f"[3:v]fps={brand.FPS},setsar=1,format=yuv420p,settb=AVTB[c3];"
        f"[c0][c1]xfade=transition=fade:duration={XF}:offset={td - XF:.3f}[a];"
        f"[a][talk]xfade=transition=fade:duration={XF}:offset={T:.3f}[b];"
        f"[b][c3]xfade=transition=fade:duration={XF_END}:offset={C:.3f},split[v1][v2];"
        f"[v2]scale=1280:720[v720]"
    )
    log("encoding full episode (master 1080p + 720p review copy)…")
    run(["ffmpeg", "-v", "error", "-stats", "-y", "-i", cards["title"][0], "-i", cards["logo"][0], "-i", src, "-i", cards["closing"][0],
         "-i", audio, "-filter_complex", fc,
         "-map", "[v1]", "-map", "4:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
         "-c:a", "copy", "-movflags", "+faststart", "-t", f"{total:.3f}", master,
         "-map", "[v720]", "-map", "4:a", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "520k", "-maxrate", "900k", "-bufsize", "1800k",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-t", f"{total:.3f}", review])
    return master, review


# ───────── 4 · reels ─────────
def caption_states(ws, dur):
    """[(t0, t1, words-in-group, active-index)] — phrases of up to 6 words (and 34 letters, so two large lines hold them), the spoken word in gold."""
    groups, cur = [], []
    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        gap = (nxt["a"] - w["b"]) if nxt else 9
        if len(cur) >= 6 or (nxt and len(" ".join(x["t"] for x in cur + [nxt])) > 34) or gap > 0.5 or (w["t"][-1:] in ".?!" and len(cur) >= 3) or nxt is None:
            groups.append(cur); cur = []
    states = []
    for gi, g in enumerate(groups):
        nxt_start = groups[gi + 1][0]["a"] if gi + 1 < len(groups) else dur
        hold = min(nxt_start, g[-1]["b"] + 1.2)
        for wi, w in enumerate(g):
            t0 = w["a"] if wi else max(0.0, w["a"] - 0.08)
            t1 = g[wi + 1]["a"] if wi + 1 < len(g) else hold
            states.append((t0, t1, [x["t"] for x in g], wi))
    return states


def build_reel(src, work, out_dir, slug, pick, words, endcard, only_nomusic=False, parasha=None):
    """Every reel is made twice: with the music (the main file) and without any (`-nomusic`, speech only)."""
    rid = pick["id"]
    out = os.path.join(out_dir, f"{slug}-reel-{rid}.mp4")
    out_nm = os.path.join(out_dir, f"{slug}-reel-{rid}-nomusic.mp4")
    a0, b0, _ = pick_span(words, pick)
    if pick.get("segments"):  # render from the joined passages; report the source span
        src, inside, b = splice_source(src, words, pick, work)
        a = 0.0
    else:
        a, b, inside = pick_span(words, pick)
    crop_x = int(pick["crop_x"]) if "crop_x" in pick else face_x(src, a, b, work)
    log(f"reel {rid}: face window at x={crop_x}")
    ws = clean_words([{**w, "a": w["a"] - a, "b": w["b"] - a} for w in inside], pick.get("fixes", []))
    sd = b - a
    total = sd - 0.5 + brand.ReelEndCard.dur
    d = os.path.join(work, "reel-" + rid)
    os.makedirs(d, exist_ok=True)
    chrome = brand.ReelChrome(pick["hook"], pick.get("credit"), parasha)
    # chrome frames per caption state, concatenated (blank captions in the gaps)
    seq, t, n = [], 0.0, 0
    def add(t0, t1, img):
        nonlocal n
        p = os.path.abspath(os.path.join(d, f"c{n:04d}.png")); n += 1
        img.save(p, compress_level=1)
        seq.append((p, t1 - t0))
    blank = chrome.frame()
    for t0, t1, g, wi in caption_states(ws, sd):
        t0, t1 = max(t0, t), min(t1, sd)
        if t1 - t0 < 0.02:
            continue
        if t0 > t + 0.01:
            add(t, t0, blank)
        add(t0, t1, chrome.frame(g, wi))
        t = t1
    if t < sd:
        add(t, sd, blank)
    lst = os.path.join(d, "chrome.txt")
    with open(lst, "w") as f:
        for p, dd in seq:
            f.write(f"file '{p}'\nduration {dd:.3f}\n")
        f.write(f"file '{seq[-1][0]}'\n")
    M = MUSIC_END
    mlen = min(M, total)
    mv = env([(0, 0.0), (1.0, UNDER_VOL), (sd - 0.8, UNDER_VOL), (sd + 0.4, CARD_VOL), (mlen - 1.3, CARD_VOL), (mlen, 0.0)])
    fc = (
        f"[0:v]crop={brand.WIN_SRC}:{brand.WIN_SRC_H}:{max(0, min(1920 - brand.WIN_SRC, crop_x + 540 - brand.WIN_SRC // 2))}:0,scale={brand.REEL_W}:{brand.WIN_H}:flags=lanczos,fps={brand.FPS},setsar=1[sq];"
        f"color=c={NAVY_HEX}:s=1080x1920:r={brand.FPS}:d={sd:.3f}[base];"
        f"[base][sq]overlay=0:{brand.WIN_Y}:shortest=1[v0];"
        f"[1:v]fps={brand.FPS},format=rgba[ch];[v0][ch]overlay=0:0:shortest=1,format=yuv420p,setsar=1,settb=AVTB[v1];"
        f"[2:v]fps={brand.FPS},setsar=1,format=yuv420p,settb=AVTB[end];"
        f"[v1][end]xfade=transition=fade:duration=0.5:offset={sd - 0.5:.3f}[v];"
    )
    speech = (
        f"[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,afade=t=in:d=0.04,afade=t=out:st={sd - 0.35:.3f}:d=0.35,"
        f"apad=whole_dur={total:.3f}"
    )
    mixed = (
        speech + ",asplit[sp][key];"
        f"[3:a]aresample=48000,atrim={M - mlen:.3f}:{M:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{mv}',"
        f"adelay={int((total - mlen) * 1000)}:all=1,apad=whole_dur={total:.3f}[mus];"
        f"[mus][key]{DUCK}[duck];[sp][duck]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f},alimiter=limit=0.95[a]"
    )
    plain = speech + ",alimiter=limit=0.95[a]"  # same voice, no music anywhere (also none on the end card)
    for dest, afc in ((out, mixed), (out_nm, plain)):
        if dest == out and only_nomusic:
            continue
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{sd:.3f}", "-i", src,
             "-f", "concat", "-safe", "0", "-i", lst, "-i", endcard, "-i", MUSIC, "-filter_complex", fc + afc,
             "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{total:.3f}", dest])
        log(f"reel {rid}: {sd:.1f}s speech → {os.path.basename(dest)}")
    return {"id": rid, "nomusic_file": out_nm, "hook": pick["hook"], "start": round(a0, 2), "end": round(b0, 2), "file": out,
            "text": " ".join(w["t"] for w in ws), "why": pick.get("why", ""), "credit": pick.get("credit")}


def face_x(src, a, b, work):
    """Left edge of the 1080×1080 face window in the 1920×1080 source, centred on his face in this clip.
    Samples 7 frames across [a, b], finds the face with macOS Vision (bin/facex, built from facex.swift) and takes the
    median centre. RJD_CROP_X overrides; 525 (the old fixed framing) is the fallback if no face is found."""
    if os.environ.get("RJD_CROP_X"):
        return int(os.environ["RJD_CROP_X"])
    exe = os.path.join(HERE, "bin", "facex")
    if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(os.path.join(HERE, "facex.swift")):
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        if subprocess.run(["swiftc", "-O", os.path.join(HERE, "facex.swift"), "-o", exe]).returncode:
            log("facex: swiftc failed, using the fixed crop")
            return 525
    d = os.path.join(work, "facex")
    os.makedirs(d, exist_ok=True)
    frames = []
    for i in range(7):
        t = a + (b - a) * (i + 0.5) / 7
        f = os.path.join(d, f"{t:.2f}.png")
        if not os.path.exists(f):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", f])
        frames.append(f)
    xs = sorted(int(x) for x in subprocess.run([exe, *frames], capture_output=True, text=True).stdout.split() if int(x) >= 0)
    if not xs:
        log("facex: no face found, using the fixed crop")
        return 525
    return max(0, min(1920 - 1080, xs[len(xs) // 2] - 540))


# ───────── 4b · YouTube thumbnail (Higgsfield, via headless Claude + the Higgsfield connector) ─────────
THUMB_REF_URL = ("https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd2ol7oe51mr4n9.cloudfront.net%2F"
                 "user_2x5QKBnYbb3vwk5zTEVGRBRf3Pb%2F21cda89f-d0e9-4c69-9796-a17db7599870.jpg&w=1280&q=85")
THUMB_REF_MEDIA = "7c78c5d4-fe41-481a-a3fb-bddac58fc3f6"  # that photo, already imported into Higgsfield
THUMB_SIZE = (2688, 1520)
THUMB_TEMPLATE = (
    "Clean, modern series-brand YouTube thumbnail, 16:9, designed as a reusable template. Solid deep navy background with a "
    "subtle parchment texture and a faint oversized Hebrew-letter watermark pattern. The man from the reference photo (keep his "
    "exact face, beard, navy suit, white shirt, red-and-blue tie) cut out on the right, chest-up, smiling, with a thin warm-gold "
    "outline glow. Left side: a crimson rounded tag reading 'HAFTARA SERIES', below it in gold small caps '{parasha}', below that "
    "a very large bold white headline {headline}. Bottom-left small text 'The Parasha with Rabbi Dweck'. "
    "Flat graphic design, crisp typography, generous spacing, very legible at small sizes.")
HIGGS_TOOLS = ",".join("mcp__claude_ai_Higgsfield__" + t for t in ("media_import_url", "generate_image", "jobs_wait"))


def headline_lines(title):
    """Split the title into two balanced uppercase lines: 'Jews are Blind' → ('JEWS ARE', 'BLIND')."""
    w = title.upper().split()
    if len(w) < 2:
        return w[0] if w else "", ""
    best = min(range(1, len(w)), key=lambda k: abs(len(" ".join(w[:k])) - len(" ".join(w[k:]))))
    return " ".join(w[:best]), " ".join(w[best:])


def build_thumbnail(work, out_dir, parasha, title):
    out = os.path.join(out_dir, f"{slugify(parasha + ' ' + title)}-thumbnail.jpg")
    if os.path.exists(out):
        return out
    if not shutil.which("claude"):
        log("no `claude` CLI: skipping thumbnail")
        return None
    par = re.sub(r"\s*\d{4}\s*$", "", parasha).upper()  # 'Haftarat Noah 2026' → 'HAFTARAT NOAH'
    l1, l2 = headline_lines(title)
    headline = f"on two lines '{l1} / {l2}'" if l2 else f"on one line '{l1}'"
    prompt = THUMB_TEMPLATE.format(parasha=par, headline=headline)
    ask = f"""Use the Higgsfield tools to make one image, then reply with ONLY a JSON object, no prose.

1. Call generate_image with params exactly:
   model "gpt_image_2_5", variant "flare", quality "high", resolution "2k", aspect_ratio "16:9", count 1, use_unlim false,
   medias [{{"value": "{THUMB_REF_MEDIA}", "role": "image_references"}}],
   prompt: {json.dumps(prompt)}
   If that media id is rejected, call media_import_url with url {json.dumps(THUMB_REF_URL)} (type image) and use the media_id it returns.
2. Call jobs_wait with the job id until its status is completed or failed (keep calling; each call waits up to 15s).
3. Reply with {{"result_url": "<the completed image URL>", "job_id": "<id>"}} or {{"error": "<what went wrong>"}}."""
    log(f"making YouTube thumbnail with Higgsfield ({par} · {l1} / {l2})…")
    res = subprocess.run(["claude", "-p", "--output-format", "text", "--allowedTools", HIGGS_TOOLS], input=ask,
                         capture_output=True, text=True, timeout=1200)
    m = re.search(r"\{[^{}]*\}", res.stdout)
    info = json.loads(m.group(0)) if m else {}
    url = info.get("result_url", "")
    if not url.startswith("https://"):
        log("thumbnail failed:", info.get("error") or res.stdout[-400:] or res.stderr[-400:])
        return None
    png = os.path.join(work, "thumbnail.png")
    run(["curl", "-sS", "--fail", "-o", png, url])
    from PIL import Image
    im = Image.open(png)
    if im.size != THUMB_SIZE:
        log(f"note: thumbnail came back {im.size[0]}×{im.size[1]}, expected {THUMB_SIZE[0]}×{THUMB_SIZE[1]}")
    im.convert("RGB").save(out, quality=92)
    json.dump({"prompt": prompt, **info}, open(os.path.join(work, "thumbnail.json"), "w"), indent=1)
    return out


# ───────── 4c · Parasha Reader (the parasha-reader skill, Stage 1, through headless Claude) ─────────
READER_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Skill,mcp__claude_ai_Google_Drive"


def build_reader(work, out_dir, parasha, title):
    """English handout (LaTeX → 2-page PDF) + the English editor Google Doc. Translations (Stage 2) wait for approval."""
    res_path = os.path.join(work, "reader.json")
    if os.path.exists(res_path):
        return json.load(open(res_path))
    if not shutil.which("claude"):
        log("no `claude` CLI: skipping the Parasha Reader")
        return None
    rdir = os.path.join(out_dir, "Parasha Reader")
    os.makedirs(rdir, exist_ok=True)
    srt = os.path.join(work, "transcript.srt")
    ask = f"""Use the parasha-reader skill. Run Stage 1 only for {parasha}: {title} (Haftara Series, Text & Gloss layout):
the English LaTeX from the transcript, compiled to the two-page PDF with all the skill's checks, and the English editor
Google Doc it creates automatically. Do NOT start Stage 2 (translations); that waits for approval.

Transcript (Sofer.ai, with timings): {srt}
Work in, and save every file to: {rdir}

When you're done, reply with ONLY a JSON object, no prose:
{{"pdf": "<absolute path of the English PDF>", "tex": "<absolute path of the .tex>", "google_doc": "<URL of the English editor doc>",
 "title": "<the handout title>", "pages": <page count>, "notes": "<anything a reviewer should check, or empty>"}}
If something fails, reply {{"error": "<what went wrong>"}}."""
    log("writing the Parasha Reader (English, Stage 1) with Claude…")
    res = subprocess.run(["claude", "-p", "--output-format", "text", "--allowedTools", READER_TOOLS, "--add-dir", rdir, "--add-dir", work],
                         input=ask, capture_output=True, text=True, timeout=3600, cwd=rdir)
    m = re.search(r"\{.*\}", res.stdout, re.S)
    try:
        info = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        info = {}
    if not info.get("pdf") or not os.path.exists(info["pdf"]):
        log("Parasha Reader failed:", info.get("error") or res.stdout[-500:] or res.stderr[-500:])
        return None
    json.dump(info, open(res_path, "w"), indent=1)
    return info


# ───────── 4d · YouTube description with chapter timestamps (headless Claude) ─────────
DESC_PROMPT = """Write the YouTube description for an episode of "The Parasha with Rabbi Dweck" (Haftara Series): {name}.

Voice: write in Rabbi Dweck's own voice, addressed to the viewer ("we", "us", "our"), the way he speaks. Never narrate him
from outside ("Rabbi Dweck explains...", "In this shiur..."). Content attributions are fine ("Isaiah says", "the Hakhamim say").
Don't invent anything that isn't in the transcript.

Plain English for YouTube viewers (Rabbi Dweck's note: "The transliterated bits need to be translated"): write every Hebrew term
and verse in English ("the Necessary Existent", "the Holy One, blessed be He" or "G-d", "Abraham, who loved Me", "those who
hope in G-d will renew their strength"), never "matzui rishon", "Hakadosh Baruch Hu", "ohavi", "kovei Adonai...". Chapter
titles are English only ("Service or Idolatry", not "Avodah or Avodah Zarah"). Keep in transliteration only the parasha name
spelled exactly "{par}", "Haftara", "Parasha", and people's names in house form (Abraham Abinu, Moshe Rabbenu, the Rambam).
House spelling: G-d, Abraham, Haftara (never "haftarah"), English book names (Isaiah, Genesis).

1. summary: 2 to 3 sentences that open on the idea itself (a claim or question), not a plot summary.
2. chapters: 6 to 10 chapters covering the whole class in order. Each has the start time in seconds, taken from the
   transcript timestamp of the sentence where that section begins, and a short specific title (2 to 6 words, no numbering).
   The first chapter starts at 0. Chapters must be at least 60 seconds apart.

Reply with ONLY JSON: {{"summary": "...", "chapters": [{{"t": 0, "title": "..."}}, ...]}}

Transcript (each line: [start-end seconds] sentence):
"""


def untranslated(d, work):
    """Words the parasha-reader skill's lint flags in YouTube mode (not English, or off-house spelling)."""
    lint = sorted(glob.glob(os.path.expanduser("~/.claude/skills/**/parasha-reader/scripts/translit_check.py"), recursive=True))
    if not lint:
        return []
    f = os.path.join(work, "description-lint.txt")
    open(f, "w").write(fix_text(d.get("summary", "") + "\n" + "\n".join(c["title"] for c in d.get("chapters", []))))
    out = subprocess.run(["python3", lint[-1], "--youtube", f], capture_output=True, text=True).stdout
    return sorted({m for m in re.findall(r":\d+: (\S+) →", out)})


def fix_text(t):
    for pat, rep in FIX:
        t = re.sub(pat, rep, t)
    return t


def mmss(t):
    t = int(round(t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def build_description(src, words, work, parasha, title):
    """Opening, chapters (shifted by the opening cards so they match the finished video) and the series links."""
    path = os.path.join(work, "description.json")
    if os.path.exists(path):
        return json.load(open(path))
    if not shutil.which("claude"):
        return None
    log("writing the YouTube description and chapters with Claude…")
    lines = [f"[{s[0]['a']:.0f}-{s[-1]['b']:.0f}] " + " ".join(w["t"] for w in s) for s in sentences(words)]
    par = re.sub(r"\s*\d{4}$", "", parasha)
    res = subprocess.run(["claude", "-p", "--output-format", "text"],
                         input=DESC_PROMPT.format(name=f"{parasha}: {title}", par=par.replace("Haftarat ", "")) + "\n".join(lines),
                         capture_output=True, text=True, timeout=900)
    m = re.search(r"\{.*\}", res.stdout, re.S)
    try:
        d = json.loads(m.group(0))
    except Exception:
        log("description failed:", res.stdout[-300:])
        return None
    hits = untranslated(d, work)
    if hits:  # one revision pass: Rabbi Dweck wants no untranslated Hebrew in the description
        log("description: translating", ", ".join(hits))
        res = subprocess.run(["claude", "-p", "--output-format", "text"], capture_output=True, text=True, timeout=600, input=(
            "Revise this YouTube description JSON. These words are transliterated Hebrew or off-house spellings: "
            + ", ".join(hits) + ". Translate each into plain English (chapter titles too), keeping the meaning, voice, "
            "chapter times and everything else. Keep only these untranslated: the parasha name, Haftara, Parasha, people's "
            "names. Reply with ONLY the JSON.\n" + json.dumps(d, ensure_ascii=False)))
        m = re.search(r"\{.*\}", res.stdout, re.S)
        try:
            d = json.loads(m.group(0))
        except Exception:
            log("description revision failed; keeping the first draft")
        left = untranslated(d, work)
        if left:
            log("description: still check", ", ".join(left))
    _, _, T, C, total = full_plan(src, work, parasha, title)
    chapters, last = [], -999
    for c in sorted(d.get("chapters", []), key=lambda c: c["t"]):
        t = 0 if not chapters else min(float(c["t"]) + T, C - 15)
        if chapters and t - last < 15:
            continue
        chapters.append((t, c["title"].strip()))
        last = t
    house = lambda t: re.sub(r"\bLech[ -]Lecha\b", "Lekh Lekha", fix_text(t))
    d["summary"] = house(d["summary"])
    chapters = [(t, house(n)) for t, n in chapters]
    tag = re.sub(r"[^A-Za-z]", "", par.replace("Haftarat", ""))
    text = (d["summary"].strip() + "\n\nChapters\n" + "\n".join(f"{mmss(t)} {name}" for t, name in chapters) +
            f"\n\nThe Parasha with Rabbi Dweck · Haftara Series · {par}\n"
            "Listen on Spotify: “The Parasha with Rabbi Dweck”\n"
            f"The app: RabbiJosephDweck.com/app\nThe weekly newsletter: https://{brand.NEWS_URL}\nMore from Rabbi Dweck: RabbiJosephDweck.com\n\n"
            f"#Torah #Haftara #Parasha #{tag} #Judaism #RabbiDweck")
    out = {"title": f"{title} | {parasha}", "description": text, "chapters": [{"t": round(t, 1), "title": n} for t, n in chapters]}
    json.dump(out, open(path, "w"), indent=1, ensure_ascii=False)
    return out


# ───────── 5 · publish ─────────
def upload(path, key, ctype):
    url = f"{SB}/storage/v1/object/dweck-reels/{key}"
    run(["curl", "-sS", "--fail-with-body", "-X", "POST", url, "-H", f"apikey: {ANON}", "-H", f"Authorization: Bearer {ANON}",
         "-H", "x-upsert: true", "-H", f"Content-Type: {ctype}", "--data-binary", "@" + path, "-o", "/dev/null"])
    return f"{SB}/storage/v1/object/public/dweck-reels/{key}?v={int(os.path.getmtime(path))}"  # new version → new URL (CDN cache)


def upload_video(path, key_base, work):
    """Supabase caps single uploads at 50MB on this project: small videos go up as one MP4, long ones as HLS
    (fMP4 segments ~2 min each) that the approval page plays with hls.js. Returns (url, is_hls)."""
    if os.path.getsize(path) < 45e6:
        return upload(path, key_base + ".mp4", "video/mp4"), False
    d = os.path.join(work, "hls-" + os.path.basename(key_base))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-c", "copy", "-f", "hls", "-hls_time", "120", "-hls_playlist_type", "vod",
         "-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "init.mp4", "-hls_segment_filename", os.path.join(d, "seg%03d.m4s"),
         os.path.join(d, "index.m3u8")])
    for f in sorted(os.listdir(d)):
        if f != "index.m3u8":
            upload(os.path.join(d, f), f"{key_base}/{f}", "video/mp4")
    return upload(os.path.join(d, "index.m3u8"), f"{key_base}/index.m3u8", "application/vnd.apple.mpegurl"), True


def poster(video, at, out):
    run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", video, "-frames:v", "1", "-q:v", "3", "-vf", "scale='min(1280,iw)':-2", out])
    return out


def pre_urls(reel, key):
    """The version that goes out before the Wednesday episode (end card: the full class is coming Wednesday), so
    both versions can be watched and downloaded from the approval page."""
    from prerelease import pre_version
    return {"pre_url": upload(pre_version(reel), key, "video/mp4")}


def nomusic_urls(r, base):
    """The speech-only version of a reel, with both endings (full class / coming Wednesday)."""
    nm = r.get("nomusic_file")
    if not nm or not os.path.exists(nm):
        return {}
    return {"nomusic_url": upload(nm, f"{base}/reel-{r['id']}-nomusic.mp4", "video/mp4"),
            "nomusic_pre_url": pre_urls(nm, f"{base}/reel-{r['id']}-nomusic-pre.mp4")["pre_url"]}


def add_pre(slug):
    """Add the pre-Wednesday version to every reel of an episode already on the approval page."""
    data_path = os.path.join(SITE, "src", "data", "approvals.json")
    data = json.load(open(data_path))
    ep = next(e for e in data if e["slug"] == slug)
    final = os.path.join(OUT_ROOT, f"{ep['parasha']} - {ep['title']}")
    for i in ep["items"]:
        if i["kind"] == "reel":
            rid = i["id"].split(":")[-1]
            log("pre version:", rid)
            i.update(pre_urls(os.path.join(final, f"{slug}-reel-{rid}.mp4"), f"reels/haftara/{slug}/reel-{rid}-pre.mp4"))
    json.dump(data, open(data_path, "w"), indent=1, ensure_ascii=False)
    rel = "src/data/approvals.json"
    run(["git", "-C", SITE, "add", rel])
    if subprocess.run(["git", "-C", SITE, "diff", "--cached", "--quiet", "--", rel]).returncode:
        run(["git", "-C", SITE, "commit", "-m", f"Approval: {ep['parasha']}: {ep['title']} (pre-Wednesday reel versions)", "--", rel])
        run(["git", "-C", SITE, "push", "origin", "HEAD:main"])


def publish(slug, parasha, title, full, reels, work, thumb=None, reader=None, desc=None):
    log("uploading to the approval page…")
    base = f"reels/haftara/{slug}"
    ep = {"slug": slug, "parasha": parasha, "title": title, "items": []}
    if full:
        master, review = full
        ptr = poster(review, 3.6, os.path.join(work, "poster-full.jpg"))
        url, hls = upload_video(review, f"{base}/full-review-720p", work)
        ep["items"].append({"id": f"haftara:{slug}:full", "kind": "full", "title": f"{parasha}: {title}", "url": url, "hls": hls,
                            "poster": upload(ptr, f"{base}/full-poster.jpg", "image/jpeg"),
                            "duration": round(duration(review)), "master": os.path.basename(master)})
    if desc:
        ep["items"].append({"id": f"haftara:{slug}:description", "kind": "description", "title": desc["title"],
                            "text": desc["description"], "chapters": desc["chapters"]})
    if reader:
        ep["items"].append({"id": f"haftara:{slug}:reader", "kind": "reader", "title": reader.get("title") or f"{parasha}: {title}",
                            "url": upload(reader["pdf"], f"{base}/parasha-reader-en.pdf", "application/pdf"),
                            "google_doc": reader.get("google_doc", ""), "pages": reader.get("pages"), "note": reader.get("notes", "")})
    if thumb:
        short = re.sub(r"\s*\d{4}\s*$", "", parasha)
        ep["items"].append({"id": f"haftara:{slug}:thumbnail", "kind": "thumb", "title": f"{short}: {title}",
                            "url": upload(thumb, f"{base}/thumbnail.jpg", "image/jpeg"), "size": "2688×1520",
                            "note": "Series template, made with GPT Image 2.5 (Flare, high) on Higgsfield."})
    for r in reels:
        ptr = poster(r["file"], 1.0, os.path.join(work, f"poster-{r['id']}.jpg"))
        ep["items"].append({"id": f"haftara:{slug}:{r['id']}", "kind": "reel", "title": " ".join(r["hook"]), "hook": r["hook"],
                            "url": upload(r["file"], f"{base}/reel-{r['id']}.mp4", "video/mp4"),
                            "poster": upload(ptr, f"{base}/reel-{r['id']}.jpg", "image/jpeg"),
                            "duration": round(duration(r["file"])), "start": r["start"], "end": r["end"], "text": r["text"],
                            "why": r["why"], **({"credit": r["credit"]} if r.get("credit") else {}),
                            **pre_urls(r["file"], f"{base}/reel-{r['id']}-pre.mp4"),
                            **nomusic_urls(r, base)})
    data_path = os.path.join(SITE, "src", "data", "approvals.json")
    data = json.load(open(data_path)) if os.path.exists(data_path) else []
    prev = next((e for e in data if e["slug"] == slug), None)
    if prev:  # keep what this run didn't rebuild (e.g. the full episode when only the reels were redone)
        have = {i["id"] for i in ep["items"]}
        ep["items"] += [i for i in prev["items"] if i["id"] not in have]
        order = ["full", "description", "reader", "thumb", "reel"]
        ep["items"].sort(key=lambda i: order.index(i["kind"]) if i["kind"] in order else len(order))
    data = [e for e in data if e["slug"] != slug]
    data.insert(0, ep)
    json.dump(data, open(data_path, "w"), indent=1, ensure_ascii=False)
    rel = "src/data/approvals.json"
    run(["git", "-C", SITE, "add", rel])
    if subprocess.run(["git", "-C", SITE, "diff", "--cached", "--quiet", "--", rel]).returncode:
        run(["git", "-C", SITE, "commit", "-m", f"Approval: {parasha}: {title} (full episode + {len(reels)} reels)", "--", rel])
        run(["git", "-C", SITE, "push", "origin", "HEAD:main"])
    link = f"{SITE_URL}/approve#{slug}"
    log("approval page (live in ~2 min):", link)
    return link


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--skip-full", action="store_true")
    ap.add_argument("--skip-reels", action="store_true")
    ap.add_argument("--skip-thumb", action="store_true")
    ap.add_argument("--skip-reader", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated reel ids to (re)build")
    ap.add_argument("--add-pre", action="store_true", help="VIDEO is an episode slug: add pre-Wednesday reel versions to /approve")
    args = ap.parse_args()
    if args.add_pre:
        return add_pre(args.video)
    src = os.path.abspath(args.video)
    parasha, title = parse_name(src)
    slug = slugify(f"{parasha} {title}")
    work = os.path.join(WORK_ROOT, slug)
    out_dir = os.path.join(OUT_ROOT, f"{parasha} - {title}")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    log(f"{parasha} · {title}")
    name = f"{parasha}: {title}"
    try:
        words = transcribe(src, work, name)
        ping(name, f"Transcript ready ({len(words):,} words).")
        reader = None if args.skip_reader else build_reader(work, out_dir, parasha, title)
        if reader:
            ping(name, f"Parasha Reader (English) ready: {reader.get('pages', '?')} pages. Editor doc made.", reader.get("google_doc"))
        thumb = None if args.skip_thumb else build_thumbnail(work, out_dir, parasha, title)
        if thumb:
            ping(name, "YouTube thumbnail ready.")
        reels = []
        if not args.skip_reels:
            picks = auto_picks(words, work, reel_count(parasha))
            endcard = os.path.join(work, "card-reel-end-safe.mp4")
            if picks and not os.path.exists(endcard):
                log("rendering reel end card…")
                brand.render(brand.ReelEndCard(parasha=brand.short_parasha(parasha)), endcard, brand.REEL_W, brand.REEL_H)
            only = set(filter(None, args.only.split(",")))
            for p in picks:
                f = os.path.join(out_dir, f"{slug}-reel-{p['id']}.mp4")
                nm = f[:-4] + "-nomusic.mp4"
                if (only and p["id"] not in only or not only) and os.path.exists(f) and not os.path.exists(nm):
                    reels.append(build_reel(src, work, out_dir, slug, p, words, endcard, only_nomusic=True, parasha=brand.short_parasha(parasha)))
                    continue
                if (only and p["id"] not in only or not only) and os.path.exists(f):
                    a, b, inside = pick_span(words, p)
                    reels.append({"id": p["id"], "hook": p["hook"], "start": round(a, 2), "end": round(b, 2), "file": f, "nomusic_file": nm,
                                  "text": " ".join(w["t"] for w in clean_words(inside, p.get("fixes", []))), "why": p.get("why", ""),
                                  "credit": p.get("credit")})
                    continue
                reels.append(build_reel(src, work, out_dir, slug, p, words, endcard, parasha=brand.short_parasha(parasha)))
            if reels:
                ping(name, f"{len(reels)} reels rendered: " + "; ".join(" ".join(r["hook"]) for r in reels)[:150])
        full = None if args.skip_full else build_full(src, work, out_dir, parasha, title)
        if full:
            ping(name, "Full episode rendered (1080p master + review copy).")
        desc = None if args.skip_full else build_description(src, words, work, parasha, title)
        if desc:
            ping(name, f"YouTube description ready ({len(desc['chapters'])} chapters).")
        log("finished files in", out_dir)
        if not args.no_publish:
            link = publish(slug, parasha, title, full, reels, work, thumb, reader, desc)
            ping(name, "On the approval page now (live in ~2 min).", link)
            print(link)
    except Exception as e:
        ping(name, f"Stopped with an error: {str(e)[:150]}")
        raise


if __name__ == "__main__":
    main()
