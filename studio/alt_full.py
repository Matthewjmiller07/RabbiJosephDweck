#!/usr/bin/env python3
"""Alternate full episode, the "Doors" cut: same class, opening and closing as the main episode, plus a chapter card in front of
every story he tells (doors.py), a ribbon along the bottom marking where each story sits, and a tag naming it as it starts.

    python3 alt_full.py <video> [--no-publish]

Stories come from work/<slug>/doors.json: [{"start": <seconds into the class where he begins the story>, "title", "ref", "line"}].
Output (in Final/<parasha> - <title>/): <stem>-full-doors-1080p.mp4 and <stem>-full-doors-review-720p.mp4. The main episode is untouched.
Publishing adds it to /approve as a second full-episode item beside the main one.
"""
import argparse, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand, doors, produce  # noqa: E402
from produce import DUCK, MUSIC, MUSIC_END, CARD_VOL, UNDER_VOL, STEREO, XF_END, env, duration, log, parse_name, run, silence, slugify  # noqa: E402

W, H = 1920, 1080
X = 0.6           # crossfade into and out of a story card
LEAD = 0.12       # speech trimmed this close to the cut
CHIP_AT, CHIP_FOR = 0.5, 6.5


def boundaries(words, stories, D):
    """For each story start: where the audio of the previous part ends / the story's audio begins (in the middle of the pause)."""
    out = []
    for s in stories:
        nxt = next(w for w in words if w["a"] >= s["start"] - 0.05)
        prev = [w for w in words if w["b"] <= nxt["a"] + 1e-6 and w is not nxt]
        pe = prev[-1]["b"] if prev else 0.0
        gap = max(0.0, nxt["a"] - pe)
        lead = min(LEAD, gap / 2)
        out.append((pe + lead, nxt["a"] - lead))  # (audio of the part before ends, story audio starts)
    return out


def build(src, parasha, title, work, out_dir):
    stem = slugify(parasha + " " + title)
    master = os.path.join(out_dir, f"{stem}-full-doors-1080p.mp4")
    review = os.path.join(out_dir, f"{stem}-full-doors-review-720p.mp4")
    if os.path.exists(master) and os.path.exists(review):
        return master, review
    words = json.load(open(os.path.join(work, "words.json")))
    stories = json.load(open(os.path.join(work, "doors.json")))
    D = duration(src)
    n = len(stories)
    bnd = boundaries(words, stories, D)
    cards, td, T, _, _ = produce.full_plan(src, work, parasha, title, W, H)
    ddir = os.path.join(work, "doors")
    os.makedirs(ddir, exist_ok=True)

    # story cards
    scards = []
    for i, s in enumerate(stories, 1):
        p = os.path.join(ddir, f"card-{i}.mp4")
        if not os.path.exists(p):
            log(f"rendering door card {i}/{n}: {s['title']}")
            c = doors.StoryCard(W, H, i, n, s["title"], s["ref"], s.get("line", ""))
            brand.render(c, p, W, H)
        scards.append((p, duration(p)))

    # parts of the class: (video a, video b, audio a, audio b)
    parts = []
    for k in range(n + 1):
        aa = 0.0 if k == 0 else bnd[k - 1][1]
        ab = D if k == n else bnd[k][0]
        va = 0.0 if k == 0 else aa - X
        vb = D if k == n else ab + X
        parts.append((max(0.0, va), min(D, vb), aa, ab))

    # timeline (video drives it): class starts at T, each card overlaps its neighbours by X
    pos_v, pos_a, card_at = [], [], []
    L = td + duration(cards["logo"][0]) - brand_xf()  # title + logo, crossfaded
    cur = L
    for k, (va, vb, aa, ab) in enumerate(parts):
        start = T if k == 0 else cur - X
        pos_v.append(start)
        pos_a.append(start if k == 0 else start + (aa - va))
        cur = start + (vb - va) if k == 0 else cur - X + (vb - va)
        if k < n:
            card_at.append(cur - X)
            cur = cur - X + scards[k][1]
    C = cur - XF_END
    total = C + duration(cards["closing"][0])
    log(f"doors cut: class at {T:.1f}s, {n} story cards, closing at {C / 60:.1f} min, total {total / 60:.1f} min")

    # normalised class audio (one pass over the whole class so every part sits at the same level)
    norm = os.path.join(work, "class-norm.flac")
    if not os.path.exists(norm):
        log("normalising class audio…")
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-af", f"loudnorm=I=-16:TP=-1.5:LRA=11,{STEREO}", "-c:a", "flac", norm])

    # ── overlays: ribbon + tag per story
    bounds = [(s["start"] / D, (stories[i + 1]["start"] / D if i + 1 < n else 1.0)) for i, s in enumerate(stories)]
    pngs = []
    for i, s in enumerate(stories):
        r, c = os.path.join(ddir, f"ribbon-{i + 1}.png"), os.path.join(ddir, f"chip-{i + 1}.png")
        doors.ribbon_png(W, H, bounds, i).save(r)
        doors.chip_png(i + 1, n, s["title"]).save(c)
        pngs.append((r, c))

    # ── inputs
    cmd = ["ffmpeg", "-v", "error", "-stats", "-y", "-i", cards["title"][0], "-i", cards["logo"][0]]
    for va, vb, _, _ in parts:
        cmd += ["-ss", f"{va:.3f}", "-t", f"{vb - va:.3f}", "-i", src]
    for p, _ in scards:
        cmd += ["-i", p]
    cmd += ["-i", cards["closing"][0], "-i", norm, "-i", MUSIC]
    base_ov = 2 + len(parts) + n + 1 + 2
    win = [(pos_v[i + 1] + X, (card_at[i + 1] if i + 1 < n else C)) for i in range(n)]  # each story fully on screen
    for (r, c), (a0, b0) in zip(pngs, win):
        cmd += ["-loop", "1", "-framerate", str(brand.FPS), "-t", f"{b0 - a0:.2f}", "-i", r]
        cmd += ["-loop", "1", "-framerate", str(brand.FPS), "-t", f"{CHIP_FOR:.2f}", "-i", c]
    i_part = lambda k: 2 + k
    i_card = lambda k: 2 + len(parts) + k
    i_close, i_norm, i_music = 2 + len(parts) + n, 3 + len(parts) + n, 4 + len(parts) + n

    # ── video graph
    norm_v = lambda lab_in, lab_out, extra="": f"[{lab_in}]fps={brand.FPS},{extra}setsar=1,format=yuv420p,settb=AVTB[{lab_out}];"
    fit = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,"
    fc = norm_v("0:v", "c0") + norm_v("1:v", "c1")
    fc += f"[c0][c1]xfade=transition=fade:duration={brand_xf()}:offset={td - brand_xf():.3f}[v0];"
    cur_lab, cur_len = "v0", L
    seq = []
    for k in range(len(parts)):
        seq.append(("part", k))
        if k < n:
            seq.append(("card", k))
    for j, (kind, k) in enumerate(seq):
        idx = i_part(k) if kind == "part" else i_card(k)
        lab = f"s{j}"
        fc += norm_v(f"{idx}:v", lab, fit if kind == "part" else "")
        dur = (parts[k][1] - parts[k][0]) if kind == "part" else scards[k][1]
        off = T if j == 0 else cur_len - X
        xd = brand_xf() if j == 0 else X
        out = f"x{j}"
        fc += f"[{cur_lab}][{lab}]xfade=transition=fade:duration={xd}:offset={off:.3f}[{out}];"
        cur_len = off + dur if j else off + dur
        cur_lab = out
    fc += norm_v(f"{i_close}:v", "cl")
    fc += f"[{cur_lab}][cl]xfade=transition=fade:duration={XF_END}:offset={C:.3f}[vv];"
    # overlays (ribbon for the whole story, tag for its first seconds)
    lab = "vv"
    for i in range(n):
        a, b = win[i]
        r_idx, c_idx = base_ov + 2 * i, base_ov + 2 * i + 1
        fc += (f"[{r_idx}:v]format=rgba,fade=t=in:st=0:d=0.8:alpha=1,fade=t=out:st={b - a - 0.8:.2f}:d=0.8:alpha=1,setpts=PTS+{a:.3f}/TB[rb{i}];"
               f"[{c_idx}:v]format=rgba,fade=t=in:st=0:d=0.6:alpha=1,fade=t=out:st={CHIP_FOR - 0.8:.2f}:d=0.8:alpha=1,setpts=PTS+{a + CHIP_AT:.3f}/TB[cp{i}];"
               f"[{lab}][rb{i}]overlay=eof_action=pass[o{i}a];[o{i}a][cp{i}]overlay=eof_action=pass[o{i}];")
        lab = f"o{i}"
    fc += f"[{lab}]split[v1][v2];[v2]scale=1280:720[v720];"

    # ── audio graph: speech parts + silences, music over opening / every card / closing, ducked under speech
    fc += f"[{i_norm}:a]asplit={len(parts)}" + "".join(f"[na{k}]" for k in range(len(parts))) + ";"
    pieces, t = [], 0.0
    for k, (va, vb, aa, ab) in enumerate(parts):
        gap = pos_a[k] - t
        if gap > 0.001:
            pieces.append(f"s{k}")
            fc += silence(gap, f"s{k}")
        fc += f"[na{k}]atrim={aa:.3f}:{ab:.3f},asetpts=PTS-STARTPTS[sp{k}];"
        pieces.append(f"sp{k}")
        t = pos_a[k] + (ab - aa)
    fc += "".join(f"[{p}]" for p in pieces) + f"concat=n={len(pieces)}:v=0:a=1,apad=whole_dur={total:.3f},asplit[sp][key];"
    M = MUSIC_END
    m1 = env([(0, 0.0), (0.6, CARD_VOL), (T - 0.4, CARD_VOL), (T + 0.8, UNDER_VOL), (T + 2.0, UNDER_VOL), (T + 4.5, 0.0)])
    fc += (f"[{i_music}:a]{STEREO},atrim=0:{T + 5:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{m1}',apad=whole_dur={total:.3f}[mu0];")
    mus = ["mu0"]
    for j in range(n):  # each door gets its own stretch of the track, swelling in with the doors and out as the class returns
        dur = scards[j][1]
        e = env([(0, 0.0), (0.7, CARD_VOL * 0.8), (dur - 1.5, CARD_VOL * 0.8), (dur - 0.3, 0.0), (dur, 0.0)])
        at = int(card_at[j] * 1000)
        o = 12 + 11 * j
        fc += (f"[{i_music}:a]{STEREO},atrim={o}:{o + dur:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{e}',adelay={at}:all=1[mc{j}];")
        mus.append(f"mc{j}")
    tail = min(M, total - C + 16)
    E = total - tail
    m2 = env([(0, 0.0), (3.0, UNDER_VOL), (C - E - 0.8, UNDER_VOL), (C - E + 1.2, CARD_VOL), (tail - 2.5, CARD_VOL), (tail, 0.0)])
    fc += (f"[{i_music}:a]{STEREO},atrim={M - tail:.3f}:{M:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{m2}',adelay={int(E * 1000)}:all=1[mu9];")
    mus.append("mu9")
    fc += "".join(f"[{m}]" for m in mus) + f"amix=inputs={len(mus)}:normalize=0:duration=longest[mus];"
    fc += (f"[mus][key]{DUCK}[duck];[sp][duck]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f},alimiter=limit=0.95,asplit[a][a2]")

    script = os.path.join(ddir, "filter.txt")
    open(script, "w").write(fc)
    log("encoding the doors cut (master 1080p + 720p review copy)…")
    cmd += ["-filter_complex_script", script,
            "-map", "[v1]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{total:.3f}", master,
            "-map", "[v720]", "-map", "[a2]", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "520k", "-maxrate", "900k", "-bufsize", "1800k",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-t", f"{total:.3f}", review]
    run(cmd)
    return master, review


def brand_xf():
    return produce.XF


def publish(slug, parasha, title, master, review, work):
    """Add the doors cut to /approve as a second full-episode item (the main episode and everything else stay as they are)."""
    base = f"reels/haftara/{slug}"
    ptr = produce.poster(review, 3.6, os.path.join(work, "poster-full-doors.jpg"))
    url, hls = produce.upload_video(review, f"{base}/full-doors-review-720p", work)
    item = {"id": f"haftara:{slug}:full-doors", "kind": "full", "title": f"{parasha}: {title} · Doors cut (alt)", "url": url, "hls": hls,
            "poster": produce.upload(ptr, f"{base}/full-doors-poster.jpg", "image/jpeg"),
            "duration": round(duration(review)), "master": os.path.basename(master)}
    data_path = os.path.join(produce.SITE, "src", "data", "approvals.json")
    data = json.load(open(data_path))
    ep = next(e for e in data if e["slug"] == slug)
    ep["items"] = [i for i in ep["items"] if i["id"] != item["id"]]
    k = next(j for j, i in enumerate(ep["items"]) if i["id"].endswith(":full"))
    ep["items"].insert(k + 1, item)
    json.dump(data, open(data_path, "w"), indent=1, ensure_ascii=False)
    rel = "src/data/approvals.json"
    run(["git", "-C", produce.SITE, "add", rel])
    if subprocess.run(["git", "-C", produce.SITE, "diff", "--cached", "--quiet", "--", rel]).returncode:
        run(["git", "-C", produce.SITE, "commit", "-m", f"Approval: {parasha}: {title} (alt full episode: Doors cut)", "--", rel])
        run(["git", "-C", produce.SITE, "push", "origin", "HEAD:main"])
    link = f"{produce.SITE_URL}/approve#{slug}"
    log("approval page (live in ~2 min):", link)
    return link


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--no-publish", action="store_true")
    a = ap.parse_args()
    src = os.path.abspath(a.video)
    parasha, title = parse_name(src)
    slug = slugify(f"{parasha} {title}")
    work = os.path.join(produce.WORK_ROOT, slug)
    out_dir = os.path.join(produce.OUT_ROOT, f"{parasha} - {title}")
    master, review = build(src, parasha, title, work, out_dir)
    if not a.no_publish:
        print(publish(slug, parasha, title, master, review, work))


if __name__ == "__main__":
    main()
