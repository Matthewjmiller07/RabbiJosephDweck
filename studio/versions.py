#!/usr/bin/env python3
"""Alternative versions of an episode's videos, offered next to the standard ones on /approve (one card, a version switcher).

  Reels, "cinema" look: his 4:3 picture (smaller than the standard square) between the hook and the captions, over a soft,
  darkened copy of the same shot. No navy box, no music. Same end cards as the standard look.

  Full episode, "epic" cut: a cold open with his strongest lines, then the usual opening, the class with source panels, art,
  chapter titles and a closer second framing, and the closing card. What goes where is in work/<slug>/epic.json (times in class seconds).

    python3 versions.py reels <video> [id,id]
    python3 versions.py epic <video>
    python3 versions.py stills <video>     (just the panels, to check them)
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand, produce  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402
from produce import (CARD_VOL, DUCK, MUSIC, MUSIC_END, STEREO, UNDER_VOL, XF, XF_END, caption_states, clean_words, duration,  # noqa: E402
                     env, face_x, log, pick_span, run, silence, splice_source)

FPS = brand.FPS
HEB = os.path.join(HERE, "fonts", "FrankRuehlCLM-Medium.ttf")


def shadowed(img, blur=10, strength=2.0):
    """Text layer with a soft dark halo, so it reads over video."""
    a = img.split()[3].filter(ImageFilter.GaussianBlur(blur)).point(lambda v: min(215, int(v * strength)))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.putalpha(a)
    out.alpha_composite(img)
    return out


# ───────── reels · cinema look ─────────
RW, RH = brand.REEL_W, brand.REEL_H
CW_Y, CW_H = 470, 810       # his picture: 1080×810 (4:3)
CCAP_Y = 1396               # centre of the captions; everything stays above the bottom 400px (platform UI)


class CinemaChrome:
    def __init__(self, hook, credit=None):
        im = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
        def put(layer, y):
            im.alpha_composite(layer, ((RW - layer.width) // 2, int(y - layer.height / 2)))
        put(brand.seal_img(84), 82)
        put(brand.text_img(brand.SERIES + "  ·  " + brand.SUBSERIES, brand.font("Lato-700", 21), brand.GOLD, 0.26), 158)
        size = 76 if max(map(len, hook)) <= 22 else 68
        for i, ln in enumerate(hook[:2]):
            put(brand.text_img(ln, brand.fit_font(ln, "Marcellus", size, RW - 110), brand.WHITE, 0.01), 252 + i * 92)
        if credit:
            put(brand.text_img("— " + credit.upper(), brand.font("Lato-700", 24), brand.GOLD, 0.2), 424)
        self.base = shadowed(im)
        for y in (CW_Y - 2, CW_Y + CW_H):
            self.base.alpha_composite(brand.rule_img(RW, brand.GOLD, 2), (0, y - 4))
        self.font = brand.font("Marcellus", 58)

    def frame(self, words=None, active=-1):
        if not words:
            return self.base.copy()
        t = Image.new("RGBA", (RW, 260), (0, 0, 0, 0))
        d, f = ImageDraw.Draw(t), self.font
        lines, cur = [], []
        for i, w in enumerate(words):
            if cur and d.textlength(" ".join(x for _, x in cur) + " " + w, font=f) > RW - 130:
                lines.append(cur); cur = []
            cur.append((i, w))
        lines.append(cur)
        sp, y = d.textlength(" ", font=f), 130 - len(lines) * 38
        for ln in lines:
            x = (RW - sum(d.textlength(w, font=f) for _, w in ln) - sp * (len(ln) - 1)) / 2
            for i, w in ln:
                d.text((x, y), w, font=f, fill=(brand.GOLD if i == active else brand.WHITE) + (255,))
                x += d.textlength(w, font=f) + sp
            y += 76
        im = self.base.copy()
        im.alpha_composite(shadowed(t), (0, CCAP_Y - 130))
        return im


def cinema_reel(src, work, out_dir, slug, pick, words, endcard):
    rid = pick["id"]
    out = os.path.join(out_dir, f"{slug}-reel-{rid}-cinema-nomusic.mp4")
    if os.path.exists(out):
        return out
    if pick.get("segments"):
        src, inside, b = splice_source(src, words, pick, work)
        a = 0.0
    else:
        a, b, inside = pick_span(words, pick)
    cx = int(pick["crop_x"]) if "crop_x" in pick else face_x(src, a, b, work)  # left edge of a 1080 window centred on him
    x43 = max(0, min(480, cx - 180))
    ws = clean_words([{**w, "a": w["a"] - a, "b": w["b"] - a} for w in inside], pick.get("fixes", []))
    sd = b - a
    total = sd - 0.5 + brand.ReelEndCard.dur
    d = os.path.join(work, "cinema-" + rid)
    os.makedirs(d, exist_ok=True)
    chrome, seq, t = CinemaChrome(pick["hook"], pick.get("credit")), [], 0.0

    def add(t0, t1, img):
        p = os.path.join(d, f"c{len(seq):04d}.png")
        img.save(p, compress_level=1)
        seq.append((p, t1 - t0))
    for t0, t1, g, wi in caption_states(ws, sd):
        t0, t1 = max(t0, t), min(t1, sd)
        if t1 - t0 < 0.02:
            continue
        if t0 > t + 0.01:
            add(t, t0, chrome.frame())
        add(t0, t1, chrome.frame(g, wi))
        t = t1
    if t < sd:
        add(t, sd, chrome.frame())
    lst = os.path.join(d, "chrome.txt")
    with open(lst, "w") as f:
        f.write("".join(f"file '{p}'\nduration {dd:.3f}\n" for p, dd in seq) + f"file '{seq[-1][0]}'\n")
    fc = (f"[0:v]fps={FPS},setsar=1,split[a][b];"
          f"[a]crop=608:1080:{max(0, min(1312, cx + 236))}:0,scale=136:240,gblur=sigma=16,scale={RW}:{RH}:flags=bicubic,"
          f"eq=brightness=-0.30:saturation=0.9:contrast=0.7,colorbalance=rs=-0.06:bs=0.10:rm=-0.05:bm=0.08[bg];"
          f"[b]crop=1440:1080:{x43}:0,scale=1080:810:flags=lanczos,eq=contrast=1.04:saturation=1.04[fg];"
          f"[bg][fg]overlay=0:{CW_Y}[v0];[1:v]fps={FPS},format=rgba[ch];[v0][ch]overlay=0:0:shortest=1,format=yuv420p,setsar=1,settb=AVTB[v1];"
          f"[2:v]fps={FPS},setsar=1,format=yuv420p,settb=AVTB[end];[v1][end]xfade=transition=fade:duration=0.5:offset={sd - 0.5:.3f}[v];"
          f"[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,afade=t=in:d=0.04,afade=t=out:st={sd - 0.35:.3f}:d=0.35,"
          f"apad=whole_dur={total:.3f},alimiter=limit=0.95[au]")
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{sd:.3f}", "-i", src, "-f", "concat", "-safe", "0", "-i", lst, "-i", endcard,
         "-filter_complex", fc, "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{total:.3f}", out + ".tmp.mp4"])
    os.replace(out + ".tmp.mp4", out)
    for p, _ in seq:
        os.remove(p)
    log(f"cinema reel {rid}: {sd:.1f}s speech")
    return out


# ───────── full episode · epic cut ─────────
W, H = 1920, 1080


def wrap(d, text, f, maxw, **kw):
    """Wrap to as few lines as fit, then even them out (no single word left on the last line)."""
    lines = _wrap(d, text, f, maxw, **kw)
    n, w = len(lines), maxw
    while n > 1 and w > maxw * 0.5:
        w -= 12
        t = _wrap(d, text, f, w, **kw)
        if len(t) > n or max(d.textlength(x, font=f, **kw) for x in t) > maxw:
            break
        lines = t
    return lines


def _wrap(d, text, f, maxw, **kw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and d.textlength(t, font=f, **kw) > maxw:
            lines.append(cur); cur = w
        else:
            cur = t
    return lines + [cur]


def panel(spec):
    """Source card: a gold-ruled navy card for the left of the frame (his face stays clear), as a cropped sprite.
    spec: {ref, he?, en?, note?, image?}. Returns the image; it's drawn at x=70, vertically centred a little high."""
    cw, pad = spec.get("w", 600), 34
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    blocks = []  # (text or image, font, fill, line height, direction)
    if spec.get("image"):
        ph = Image.open(os.path.join(produce.ASSETS, spec["image"])).convert("RGB")
        ih = spec.get("h", 560)
        ph = ph.resize((round(ph.width * ih / ph.height), ih), Image.LANCZOS)
        cw = max(ph.width + 2 * 24, 480)
        blocks.append((ph, None, None, ih + 22, None))
    if spec.get("ref"):
        blocks.append((spec["ref"].upper(), brand.font("Lato-700", 21), brand.GOLD, 46, "ltr"))
    if spec.get("he"):
        f = ImageFont.truetype(HEB, spec.get("size", 58))
        for block in spec["he"].split("\n"):
            for ln in wrap(probe, block, f, cw - 2 * pad, direction="rtl", language="he"):
                blocks.append((ln, f, brand.WHITE, int(f.size * 1.42), "rtl"))
        blocks.append((None, None, None, 16, None))
    if spec.get("en"):
        f = brand.font("Marcellus", 34)
        for block in spec["en"].split("\n"):
            blocks += [(ln, f, brand.CREAM, 45, "ltr") for ln in wrap(probe, block, f, cw - 2 * pad)]
    if spec.get("note"):
        blocks.append((None, None, None, 10, None))
        f = brand.font("Lato-400", 20)
        blocks += [(ln, f, (190, 190, 185), 29, "ltr") for ln in wrap(probe, spec["note"], f, cw - 2 * pad)]
    top = 24 if spec.get("image") else pad
    ch = top + sum(b[3] for b in blocks) + 28
    m = 40  # room for the shadow
    im = Image.new("RGBA", (cw + 2 * m, ch + 2 * m), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([m + 6, m + 12, m + cw + 6, m + ch + 12], 18, fill=(0, 0, 0, 120))
    im = im.filter(ImageFilter.GaussianBlur(14))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([m, m, m + cw, m + ch], 18, fill=brand.NAVY + (242,), outline=brand.GOLD + (255,), width=3)
    y, cx = m + top, m + cw / 2
    for what, f, fill, lh, direction in blocks:
        if isinstance(what, Image.Image):
            im.paste(what, (int(cx - what.width / 2), y))
        elif what:
            kw = {"direction": "rtl", "language": "he"} if direction == "rtl" else {}
            d.text((cx, y), what, font=f, fill=fill + (255,), anchor="ma", **kw)
        y += lh
    return im


def chapter_tag(n, title):
    """Lower-left chapter title: gold rule, number, name."""
    f, fn = brand.font("Marcellus", 50), brand.font("Lato-700", 20)
    d = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    w = int(d.textlength(title, font=f)) + 110
    im = Image.new("RGBA", (w, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, 149], 14, fill=brand.NAVY_DEEP + (205,))
    d.rectangle([0, 18, 4, 131], fill=brand.GOLD + (255,))
    d.text((40, 28), f"PART {n}", font=fn, fill=brand.GOLD + (255,))
    d.text((40, 62), title, font=f, fill=brand.WHITE + (255,))
    return im


def cold_line(text, band=False):
    """One line of the cold open, large, low in the letterboxed frame. band: darken the picture behind it."""
    im = Image.new("RGBA", (W, 260), (0, 0, 0, 0))
    d, f = ImageDraw.Draw(im), brand.font("Marcellus", 64)
    lines = wrap(d, text, f, W - 420)
    y = 130 - len(lines) * 42
    for ln in lines:
        d.text((W / 2, y), ln, font=f, fill=brand.WHITE + (255,), anchor="ma")
        y += 84
    out = shadowed(im, 14, 2.4)
    if band:
        g = Image.new("RGBA", (W, 280), brand.NAVY_DEEP + (0,))
        g.putalpha(Image.linear_gradient("L").resize((W, 280)).point(lambda v: min(225, int(v * 1.5))))
        g.alpha_composite(out)
        return g
    return out


def epic_plan(src, work, parasha, title):
    cfg = json.load(open(os.path.join(work, "epic.json")))
    cards, td, T0, _, _ = produce.full_plan(src, work, parasha, title, W, H)
    cold = sum(b - a for a, b, _ in cfg["cold"])
    P = cold + cfg.get("cold_tail", 0.6)     # title card starts here (after a breath of black)
    T = P + T0                               # class starts
    C = T + duration(src) - XF_END
    return cfg, cards, td, cold, P, T, C, C + cards["closing"][1]


def epic_sprites(cfg, work):
    d = os.path.join(work, "epic")
    os.makedirs(d, exist_ok=True)
    out = []  # (png, x, y, class start, class end)
    for i, p in enumerate(cfg["panels"]):
        im = panel(p)
        f = os.path.join(d, f"panel-{i:02d}.png")
        im.save(f)
        out.append((f, p.get("x", 60) - 40, max(20, int((H - im.height) / 2 - 40)), *p["t"]))
    for i, c in enumerate(cfg["chapters"], 1):
        f = os.path.join(d, f"chapter-{i:02d}.png")
        chapter_tag(i, c["title"]).save(f)
        at = c.get("tag_at", c["t"] + 0.6)
        out.append((f, 80, 850, at, at + 5.0))
    for i, q in enumerate(cfg.get("lines", [])):
        f = os.path.join(d, f"line-{i:02d}.png")
        cold_line(q["text"], band=True).save(f)
        out.append((f, 0, 800, *q["t"]))
    return sorted(out, key=lambda s: s[3])


def build_epic(src, work, out_dir, parasha, title):
    stem = produce.slugify(parasha + " " + title)
    master, review = (os.path.join(out_dir, f"{stem}-full-epic-{k}.mp4") for k in ("1080p", "review-720p"))
    if os.path.exists(master) and os.path.exists(review):
        return master, review
    cfg, cards, td, cold, P, T, C, total = epic_plan(src, work, parasha, title)
    D = duration(src)
    log(f"epic cut: cold open {cold:.1f}s, class at {T:.1f}s, total {total / 60:.1f} min")
    norm = os.path.join(work, "class-norm.flac")
    if not os.path.exists(norm):
        log("normalising class audio…")
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-af", f"loudnorm=I=-16:TP=-1.5:LRA=11,{STEREO}", "-c:a", "flac", norm + ".tmp.flac"])
        os.replace(norm + ".tmp.flac", norm)

    # ── soundtrack: cold open + class, "A Touching Story" low under the cold open, up for the cards, out as the class starts
    audio = os.path.join(work, "epic-audio.m4a")
    k = len(cfg["cold"])
    fc, cold_in = "", []  # each line is its own (seeked) input: splitting one stream made ffmpeg drop the closing music
    for i, (a, b, _) in enumerate(cfg["cold"]):
        cold_in += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", norm]
        fc += f"[{i + 2}:a]asetpts=PTS-STARTPTS,afade=t=in:d=0.04,afade=t=out:st={b - a - 0.08:.3f}:d=0.08[c{i}];"
    fc += silence(T - cold, "gap") + "[0:a]asetpts=PTS-STARTPTS[cl];"
    fc += "".join(f"[c{i}]" for i in range(k)) + f"[gap][cl]concat=n={k + 2}:v=0:a=1,apad=whole_dur={total:.3f},asplit[sp][key];"
    m1 = env([(0, 0.0), (1.5, 0.30), (cold - 0.2, 0.30), (P + 0.4, CARD_VOL), (T - 0.4, CARD_VOL), (T + 0.8, UNDER_VOL), (T + 2.0, UNDER_VOL), (T + 4.5, 0.0)])
    M = MUSIC_END
    tail = min(M, total - C + 16)
    E = total - tail
    m2 = env([(0, 0.0), (3.0, UNDER_VOL), (C - E - 0.8, UNDER_VOL), (C - E + 1.2, CARD_VOL), (tail - 2.5, CARD_VOL), (tail, 0.0)])
    fc += (f"[1:a]{STEREO},atrim=0:{T + 5:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{m1}',apad=whole_dur={total:.3f}[mu1];"
           f"[1:a]{STEREO},atrim={M - tail:.3f}:{M:.3f},asetpts=PTS-STARTPTS,volume=eval=frame:volume='{m2}'[t2];" + silence(E, "s1") +
           f"[s1][t2]concat=n=2:v=0:a=1,apad=whole_dur={total:.3f}[mu2];[mu1][mu2]amix=inputs=2:normalize=0:duration=longest[mus];"
           f"[mus][key]{DUCK}[duck];[sp][duck]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f},alimiter=limit=0.95[a]")
    log("mixing the epic soundtrack…")
    run(["ffmpeg", "-v", "error", "-y", "-i", norm, "-i", MUSIC, *cold_in, "-filter_complex", fc, "-map", "[a]", "-c:a", "aac", "-b:a", "192k", audio])

    # ── picture
    Z = cfg.get("zoom", 1.14)
    zw, zh = int(W * Z / 2) * 2, int(H * Z / 2) * 2
    zoom = f"scale={zw}:{zh},crop={W}:{H}:{(zw - W) // 2}:{int((zh - H) * 0.3)},setsar=1"
    grade = "eq=contrast=1.05:saturation=1.05"
    base = f"fps={FPS},scale={W}:{H},setsar=1"
    cmd = ["ffmpeg", "-v", "error", "-stats", "-y"]
    for a, b, _ in cfg["cold"]:
        cmd += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src]
    cmd += ["-i", cards["title"][0], "-i", cards["logo"][0], "-i", src, "-i", cards["closing"][0], "-i", audio]
    n_in = k + 5
    fc, at = "", 0.0
    for i, (a, b, text) in enumerate(cfg["cold"]):
        f = os.path.join(work, "epic", f"cold-{i}.png")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        cold_line(text, band=True).save(f)
        L = b - a
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L:.3f}", "-i", f]
        fc += (f"[{i}:v]{base},{zoom if i % 2 else 'null'},eq=contrast=1.12:saturation=0.75:brightness=-0.05,pad={W}:{H + 120}:0:120:black,crop={W}:{H}:0:0,"  # down, so the bars don't clip his hair
               f"drawbox=0:0:{W}:130:black:fill,drawbox=0:{H - 130}:{W}:130:black:fill[cv{i}];"
               f"[{n_in + i}:v]format=rgba,fade=t=in:st=0.15:d=0.4:alpha=1[ct{i}];[cv{i}][ct{i}]overlay=0:670:shortest=1,format=yuv420p,setpts=PTS-STARTPTS[cc{i}];")
    fc += "".join(f"[cc{i}]" for i in range(k)) + (f"concat=n={k}:v=1:a=0,fade=t=in:st=0:d=0.8,fade=t=out:st={cold - 0.5:.3f}:d=0.5,"
           f"tpad=stop_mode=add:stop_duration={P - cold + XF:.3f}:color=black,settb=AVTB[co];")
    std = f"fps={FPS},setsar=1,format=yuv420p,settb=AVTB"
    fc += f"[{k}:v]{std}[c0];[{k + 1}:v]{std}[c1];[{k + 3}:v]{std}[c3];"
    punch = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in cfg["closer"])
    fc += (f"[{k + 2}:v]{base},{grade},split[wide][z0];[z0]{zoom}[close];"
           f"[wide][close]overlay=0:0:enable='{punch}',format=yuv420p,settb=AVTB[talk];")
    fc += (f"[co][c0]xfade=transition=fade:duration={XF}:offset={P:.3f}[x0];[x0][c1]xfade=transition=fade:duration={XF}:offset={P + td - XF:.3f}[x1];"
           f"[x1][talk]xfade=transition=fade:duration={XF}:offset={T:.3f}[x2];[x2][c3]xfade=transition=fade:duration={XF_END}:offset={C:.3f}[l0];")
    lab, idx = "l0", n_in + k
    for j, (png, x, y, a, b) in enumerate(epic_sprites(cfg, work)):
        L = b - a
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L:.2f}", "-i", png]
        fc += (f"[{idx + j}:v]format=rgba,fade=t=in:st=0:d=0.6:alpha=1,fade=t=out:st={L - 0.6:.2f}:d=0.6:alpha=1,setpts=PTS+{a + T:.3f}/TB[p{j}];"
               f"[{lab}][p{j}]overlay={x}:{y}:eof_action=pass[l{j + 1}];")
        lab = f"l{j + 1}"
    fc += f"[{lab}]split[v1][v2];[v2]scale=1280:720[v720]"
    script = os.path.join(work, "epic", "filter.txt")
    open(script, "w").write(fc)
    log("encoding the epic cut (1080p master + 720p review copy)…")
    tm, tr = master + ".tmp.mp4", review + ".tmp.mp4"
    run(cmd + ["-filter_complex_script", script,
               "-map", "[v1]", "-map", f"{k + 4}:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "copy",
               "-movflags", "+faststart", "-t", f"{total:.3f}", tm,
               "-map", "[v720]", "-map", f"{k + 4}:a", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "520k", "-maxrate", "900k", "-bufsize", "1800k",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-t", f"{total:.3f}", tr])
    os.replace(tm, master); os.replace(tr, review)
    return master, review


def main():
    what, src = sys.argv[1], os.path.abspath(sys.argv[2])
    parasha, title = produce.parse_name(src)
    slug = produce.slugify(f"{parasha} {title}")
    work, out_dir = os.path.join(produce.WORK_ROOT, slug), os.path.join(produce.OUT_ROOT, f"{parasha} - {title}")
    if what == "stills":
        for s in epic_sprites(json.load(open(os.path.join(work, "epic.json"))), work):
            print(s)
    elif what == "epic":
        print(build_epic(src, work, out_dir, parasha, title))
    elif what == "reels":
        only = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
        words, endcard = json.load(open(os.path.join(work, "words.json"))), os.path.join(work, "card-reel-end.mp4")
        if not os.path.exists(endcard):
            brand.render(brand.ReelEndCard(), endcard, RW, RH)
        for p in json.load(open(os.path.join(work, "picks.json"))):
            if only and p["id"] not in only:
                continue
            if not os.path.exists(os.path.join(out_dir, f"{slug}-reel-{p['id']}-nomusic.mp4")):
                produce.build_reel(src, work, out_dir, slug, p, words, endcard, only_nomusic=True)
            cinema_reel(src, work, out_dir, slug, p, words, endcard)


if __name__ == "__main__":
    main()
