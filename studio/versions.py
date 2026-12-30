#!/usr/bin/env python3
"""Alternative versions of an episode's videos, offered next to the standard ones on /approve (one card, a version switcher).

  Reels, "expanded" look (RETIRED: Rabbi Dweck turned it down on 2026-12-29; `reels` now only makes the classic look): his real 4:3 picture, with the room continued above and below it by Descript's Expand the Frame (run in the
  Descript app; see README), the parasha's name large at the top and captions over his shirt. Everything is inside brand.SAFE_*. No music.

  Full episode, "epic" cut: a cold open with his strongest lines, the 30s newsletter film (newsletter.py), then the usual opening, the class with source panels, art,
  chapter titles and a closer second framing, and the closing card. What goes where is in work/<slug>/epic.json (times in class seconds).

    python3 versions.py reels <video> [id,id]
    python3 versions.py epic <video>
    python3 versions.py stills <video>     (just the panels, to check them)
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand, newsletter, produce  # noqa: E402
import numpy as np  # noqa: E402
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


# ───────── reels · expanded look ─────────
RW, RH = brand.REEL_W, brand.REEL_H
EX_Y, EX_H = 600, 810       # his picture: 1080×810 (4:3); Descript's Expand the Frame paints the room above and below it
ECAP_Y = 1172               # centre of the captions, over his shirt, ending above brand.SAFE_B


def ramp(y0, y1, a0, a1):
    """Warm dark layer whose opacity runs from a0 (at y0 and beyond) to a1 (at y1 and beyond)."""
    y = np.clip((np.arange(RH) - y0) / (y1 - y0), 0, 1)
    a = (a0 + (a1 - a0) * (3 * y ** 2 - 2 * y ** 3)).astype(np.uint8)
    im = Image.new("RGBA", (RW, RH), (16, 14, 12, 0))
    im.putalpha(Image.fromarray(np.repeat(a[:, None], RW, 1)))
    return im


class ExpandedChrome:
    def __init__(self, hook, credit=None, parasha=None):
        im = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
        for layer, y in brand.reel_header(hook, parasha, credit):
            im.alpha_composite(layer, ((RW - layer.width) // 2, int(y - layer.height / 2)))
        self.base = ramp(400, 650, 118, 0)
        band = np.minimum(np.asarray(ramp(1040, 1140, 0, 125))[..., 3], np.asarray(ramp(1215, 1400, 125, 0))[..., 3])  # only behind the captions
        dark = Image.new("RGBA", (RW, RH), (16, 14, 12, 0))
        dark.putalpha(Image.fromarray(band))
        self.base.alpha_composite(dark)
        self.base.alpha_composite(shadowed(im, 12, 2.4))

    def frame(self, words=None, active=-1):
        im = self.base.copy()
        if words:
            t = Image.new("RGBA", (RW, 260), (0, 0, 0, 0))
            brand.draw_caption(t, words, active, 130, 54, brand.WHITE, 2 * (brand.SAFE_R - RW // 2))
            im.alpha_composite(shadowed(t, 12, 2.4), (0, ECAP_Y - 130))
        return im


def expand_clip(src, work, pick, words):
    """The clean 4:3 clip that goes into Descript: work/<slug>/expand/<id>-43.mp4. Returns (path, words on its timeline, duration)."""
    if pick.get("segments"):
        s, inside, b = splice_source(src, words, pick, work)
        a = 0.0
    else:
        s, (a, b, inside) = src, pick_span(words, pick)
    out = os.path.join(work, "expand", f"{pick['id']}-43.mp4")
    if not os.path.exists(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        cx = int(pick["crop_x"]) if "crop_x" in pick else face_x(s, a, b, work)  # left edge of a 1080 window centred on him
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", s, "-vf",
             f"crop=1440:1080:{max(0, min(480, cx - 180))}:0,fps={FPS},setsar=1", "-c:v", "libx264", "-crf", "14", "-preset", "fast",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out])
    return out, [{**w, "a": w["a"] - a, "b": w["b"] - a} for w in inside], b - a


def align_plate(clip, plate, ratio=1.0):
    """Descript re-renders him a touch larger and shifted. Find where the real clip sits in its picture: (width, height, x, y).
    ratio: the plate's speed (2.0 = it was expanded at double speed)."""
    def gray(f, t, w, h):
        b = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", f, "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                            "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(b, np.uint8).reshape(h, w)
    n = duration(clip)
    pairs = [(Image.fromarray(gray(clip, n * k, 1440, 1080)), gray(plate, n * k / ratio, RW, RH).astype(float)) for k in (0.2, 0.5, 0.8)]
    yy, xx = np.arange(170, 520, 3), np.arange(180, 900, 3)

    def cost(s, x, y):
        w, h = round(RW * s), round(EX_H * s)
        return sum(np.abs(small(i, w, h)[np.ix_(yy - y + EX_Y, xx - x)] - e[np.ix_(yy + EX_Y, xx)]).mean() for i, (_, e) in enumerate(pairs)), w, h, x, y
    memo = {}

    def small(i, w, h):
        if (i, w) not in memo:
            memo[i, w] = np.asarray(pairs[i][0].resize((w, h), Image.LANCZOS)).astype(float)
        return memo[i, w]
    best = min(cost(s, x, y) for s in np.arange(0.98, 1.05, 0.005) for x in range(-28, 29, 4) for y in range(EX_Y - 32, EX_Y + 33, 4))
    s0 = best[1] / RW
    best = min(cost(s, x, y) for s in np.arange(s0 - 0.005, s0 + 0.0051, 0.001) for x in range(best[3] - 5, best[3] + 6) for y in range(best[4] - 5, best[4] + 6))
    log(f"plate match: error {best[0] / 3:.1f}, {best[1]}x{best[2]} at {best[3]},{best[4]}")
    return best[1:]


def patch_plate(plate, patches, ratio=1.0):
    """Descript draws hands badly. Cover those moments of the plate: [[start, end, from], …] in reel seconds, where `from` is either a time
    in the same plate with his hands down, or the path of another plate (its first frame lands on `start`; only its lower part is used).
    `from` equal to `start` keeps the same moment but without frame blending, which smears a fast hand."""
    cmd, fc, lab = ["ffmpeg", "-v", "error", "-y", "-i", plate], f"[0:v]setpts=PTS*{ratio},{'minterpolate=fps=30:mi_mode=blend' if ratio > 1 else 'fps=30'},scale={RW}:{RH},format=yuv420p[b0];", "b0"
    for i, (a, b, frm) in enumerate(patches):
        L, other = b - a, isinstance(frm, str)
        cmd += ["-i", os.path.join(os.path.dirname(plate), frm)] if other else ["-ss", f"{frm / ratio:.3f}", "-t", f"{L / ratio + 0.1:.3f}", "-i", plate]
        slow = "" if other or ratio == 1 else f"setpts=PTS*{ratio}," + ("" if frm == a else "minterpolate=fps=30:mi_mode=blend,")
        fc += (f"[{i + 1}:v]{slow}fps=30,trim=0:{L:.3f},scale={RW}:{RH},crop={RW}:{RH - 1000}:0:1000,format=yuva420p,"
               f"fade=t=in:st=0:d=0.3:alpha=1,fade=t=out:st={L - 0.3:.3f}:d=0.3:alpha=1,setpts=PTS+{a:.3f}/TB[p{i}];"
               f"[{lab}][p{i}]overlay=0:1000:eof_action=pass[b{i + 1}];")
        lab = f"b{i + 1}"
    out = plate[:-4] + "-patched.mp4"
    run(cmd + ["-filter_complex", fc.rstrip(";"), "-map", f"[{lab}]", "-an", "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", out])
    return out


def expanded_reel(src, work, out_dir, slug, pick, words, endcard, parasha):
    """His real picture, untouched, over the Descript-expanded room (work/<slug>/expand/<id>-expanded.mp4, 9:16, same timeline),
    with a soft seam between the two."""
    rid = pick["id"]
    out = os.path.join(out_dir, f"{slug}-reel-{rid}-expanded-nomusic.mp4")
    if os.path.exists(out):
        return out
    clip, inside, sd = expand_clip(src, work, pick, words)
    plate = os.path.join(work, "expand", f"{rid}-expanded.mp4")
    if not os.path.exists(plate):
        log(f"expanded reel {rid}: no Descript plate yet ({plate}), skipped")
        return None
    ws = clean_words(inside, pick.get("fixes", []))
    total = sd - 0.5 + brand.ReelEndCard.dur
    d = os.path.join(work, "expanded-" + rid)
    os.makedirs(d, exist_ok=True)
    chrome, seq, t = ExpandedChrome(pick["hook"], pick.get("credit"), parasha), [], 0.0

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
    slow = round(sd / duration(plate))  # 2 = expanded at double speed to save credits: only the room and the shirt's hem come from it
    fw, fh, fx, fy = align_plate(clip, plate, slow)
    if pick.get("patch"):
        plate, slow = patch_plate(plate, pick["patch"], slow), 1
    feather = Image.new("L", (fw, fh), 255)
    for i in range(48):
        for yy in (i, fh - 1 - i):
            feather.paste(round(255 * i / 48), (0, yy, fw, yy + 1))
    if fx > 0 or fx + fw < RW:  # his picture stops short of a side: soften that edge too
        for i in range(48):
            for xx in ([i] if fx > 0 else []) + ([fw - 1 - i] if fx + fw < RW else []):
                feather.paste(Image.eval(feather.crop((xx, 0, xx + 1, fh)), lambda v, i=i: v * i // 48), (xx, 0))
    mask = os.path.join(d, "mask.png")
    feather.save(mask)
    # "raise": [[start, end], …]: moments when a fingertip pokes into the bottom of the real picture; the plate covers its last 100px
    lift, lab = "", "v0"
    for i, (a, b) in enumerate(pick.get("raise", [])):
        lift += (f"[3:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,fps={FPS},crop={RW}:200:0:1310,format=yuva420p,"
                 f"geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='255*min(1,Y/36)',fade=t=in:st=0:d=0.25:alpha=1,"
                 f"fade=t=out:st={b - a - 0.25:.3f}:d=0.25:alpha=1,setpts=PTS+{a:.3f}/TB[r{i}];[{lab}][r{i}]overlay=0:1310:eof_action=pass[w{i}];")
        lab = f"w{i}"
    fc = (f"[3:v]setpts=PTS*{slow},{'minterpolate=fps=30:mi_mode=blend' if slow > 1 else 'fps=30'},scale={RW}:{RH}:flags=lanczos,setsar=1,tpad=stop_mode=clone:stop_duration=1[bg];"
          f"[0:v]fps={FPS},scale={fw}:{fh}:flags=lanczos,setsar=1,format=yuva420p[f0];[4:v]format=gray,fps={FPS}[m];[f0][m]alphamerge[fg];"
          f"[bg][fg]overlay={fx}:{fy}:shortest=1[v0];{lift}[1:v]fps={FPS},format=rgba[ch];[{lab}][ch]overlay=0:0:shortest=1,format=yuv420p,setsar=1,settb=AVTB[v1];"
          f"[2:v]fps={FPS},setsar=1,format=yuv420p,settb=AVTB[end];[v1][end]xfade=transition=fade:duration=0.5:offset={sd - 0.5:.3f}[v];"
          f"[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,afade=t=in:d=0.04,afade=t=out:st={sd - 0.35:.3f}:d=0.35,"
          f"apad=whole_dur={total:.3f},alimiter=limit=0.95[au]")
    run(["ffmpeg", "-v", "error", "-y", "-i", clip, "-f", "concat", "-safe", "0", "-i", lst, "-i", endcard, "-i", plate,
         "-loop", "1", "-i", mask, "-filter_complex", fc, "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{total:.3f}", out + ".tmp.mp4"])
    os.replace(out + ".tmp.mp4", out)
    for p, _ in seq:
        os.remove(p)
    log(f"expanded reel {rid}: {sd:.1f}s speech")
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


def bar_line(text):
    """One line of the cold open: large, in the black bar under the picture, so it's nowhere near his face."""
    line = brand.text_img(text, brand.fit_font(text, "Marcellus", 74, W - 140), brand.WHITE)
    im = Image.new("RGBA", (W, 130), (0, 0, 0, 0))
    im.paste(line, ((W - line.width) // 2, (130 - line.height) // 2))
    return im


def cold_line(text, band=False):
    """A line of his, large, low in the frame. band: darken the picture behind it."""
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
    P = cold + cfg.get("cold_tail", 0.6)     # the newsletter film starts here (after a breath of black)
    film = os.path.join(HERE, "work", "card-newsletter.mp4")  # the same for every episode; delete it to re-render
    if not os.path.exists(film):
        log("rendering the newsletter film…")
        brand.render(newsletter.NewsletterFilm(W, H), film + ".tmp.mp4", W, H)
        os.replace(film + ".tmp.mp4", film)
    cards["news"] = (film, duration(film))
    T = P + cards["news"][1] - XF + T0       # class starts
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
    zoom = f"scale={zw}:{zh},crop={W}:{H}:{(zw - W) // 2}:0,setsar=1"  # from the top edge: never cut off his head
    grade = "eq=contrast=1.05:saturation=1.05"
    base = f"fps={FPS},scale={W}:{H},setsar=1"
    cmd = ["ffmpeg", "-v", "error", "-stats", "-y"]
    for a, b, _ in cfg["cold"]:
        cmd += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src]
    cmd += ["-i", cards["title"][0], "-i", cards["logo"][0], "-i", src, "-i", cards["closing"][0], "-i", audio, "-i", cards["news"][0]]
    n_in = k + 6
    fc, at = "", 0.0
    for i, (a, b, text) in enumerate(cfg["cold"]):
        f = os.path.join(work, "epic", f"cold-{i}.png")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        bar_line(text).save(f)
        L = b - a
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L:.3f}", "-i", f]
        fc += (f"[{i}:v]{base},{zoom if i % 2 else 'null'},eq=contrast=1.12:saturation=0.75:brightness=-0.05,pad={W}:{H + 120}:0:120:black,crop={W}:{H}:0:0,"  # down, so the bars don't clip his hair
               f"drawbox=0:0:{W}:130:black:fill,drawbox=0:{H - 130}:{W}:130:black:fill[cv{i}];"
               f"[{n_in + i}:v]format=rgba,fade=t=in:st=0.15:d=0.4:alpha=1[ct{i}];[cv{i}][ct{i}]overlay=0:{H - 130}:shortest=1,format=yuv420p,setpts=PTS-STARTPTS[cc{i}];")
    fc += "".join(f"[cc{i}]" for i in range(k)) + (f"concat=n={k}:v=1:a=0,fade=t=in:st=0:d=0.8,fade=t=out:st={cold - 0.5:.3f}:d=0.5,"
           f"tpad=stop_mode=add:stop_duration={P - cold + XF:.3f}:color=black,settb=AVTB[co];")
    std = f"fps={FPS},setsar=1,format=yuv420p,settb=AVTB"
    fc += f"[{k}:v]{std}[c0];[{k + 1}:v]{std}[c1];[{k + 3}:v]{std}[c3];[{k + 5}:v]{std}[cn];"
    N = P + cards["news"][1] - XF            # title card starts
    punch = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in cfg["closer"])
    fc += (f"[{k + 2}:v]{base},{grade},split[wide][z0];[z0]{zoom}[close];"
           f"[wide][close]overlay=0:0:enable='{punch}',format=yuv420p,settb=AVTB[talk];")
    fc += (f"[co][cn]xfade=transition=fade:duration={XF}:offset={P:.3f}[xn];[xn][c0]xfade=transition=fade:duration={XF}:offset={N:.3f}[x0];[x0][c1]xfade=transition=fade:duration={XF}:offset={N + td - XF:.3f}[x1];"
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
        words, endcard = json.load(open(os.path.join(work, "words.json"))), os.path.join(work, "card-reel-end-safe.mp4")
        if not os.path.exists(endcard):
            brand.render(brand.ReelEndCard(parasha=brand.short_parasha(parasha)), endcard, RW, RH)
        for p in json.load(open(os.path.join(work, "picks.json"))):
            if only and p["id"] not in only:
                continue
            if p.get("rejected"):
                continue
            if not os.path.exists(os.path.join(out_dir, f"{slug}-reel-{p['id']}-nomusic.mp4")):
                produce.build_reel(src, work, out_dir, slug, p, words, endcard, only_nomusic=True, parasha=brand.short_parasha(parasha))


if __name__ == "__main__":
    main()
