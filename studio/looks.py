#!/usr/bin/env python3
"""Short snippets of possible reel layouts, to pick from on /approve ("Reel look"; listed in src/data/looks.json).

Made after Rabbi Dweck's note of 30 December 2026: in the classic look he is "a horizontal sliver in the middle of the screen
and everything else is just this big blue". Each layout shows his real picture (no AI extension), larger.

    python3 looks.py <clip.mp4> <words.json> <out_dir>

clip.mp4: a few seconds of the class, 16:9, him centred. words.json: [{"t", "a", "b"}] on the clip's timeline.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402
from brand import CREAM, GOLD, REEL_H, REEL_W, WHITE, Backdrop, Layer, comp, draw_caption, font, fit_font, rule_img, text_img, to_u8  # noqa: E402
from produce import caption_states  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

PARASHA = "Shemot"
HOOK = ["To be free is to be", "all that we are"]
CREDIT = "Isaiah Berlin"

# pic: (top, height) of his picture across the full width. cap: centre of the captions. over: captions sit on the picture.
# header: y of the series line, the parasha's name, the first hook line; the parasha's size.
LOOKS = {
    "square": {"pic": (640, 1080), "cap": 535, "size": 62, "over": False, "header": (112, 196, 300, 104)},
    "tall": {"pic": (560, 1360), "cap": 478, "size": 58, "over": False, "header": (100, 178, 272, 96)},
    "full": {"pic": (300, 1620), "cap": 1420, "size": 70, "over": True, "header": (56, 118, 196, 72)},
}


def chrome(look, words=None, active=-1):
    y0, h = look["pic"]
    base = Backdrop(REEL_W, REEL_H, seed=21).frame(0.0, light=0.6)
    series_y, par_y, hook_y, par_size = look["header"]
    header = [(text_img("RABBI DWECK  ·  " + brand.SUBSERIES, font("Lato-700", 22), WHITE, 0.26), series_y),
              (text_img(PARASHA.upper(), fit_font(PARASHA.upper(), "Marcellus", par_size, REEL_W - 200, 0.06), GOLD, 0.06), par_y)]
    hooks = [" ".join(HOOK)] if look["over"] else HOOK  # the full-screen header is short: the hook on one line
    size = min(fit_font(ln, "Marcellus", 52, REEL_W - 120).size for ln in hooks)
    header += [(text_img(ln, font("Marcellus", size), WHITE, 0.01), hook_y + i * 62) for i, ln in enumerate(hooks)]
    header.append((text_img("— " + CREDIT.upper(), font("Lato-700", 22), WHITE, 0.18), hook_y + len(hooks) * 62 - 10))
    for img, y in header:
        comp(base, Layer(img), REEL_W / 2, y)
    for y in [y0 - 1] + ([y0 + h] if y0 + h < REEL_H else []):
        comp(base, Layer(rule_img(REEL_W, GOLD, 2)), REEL_W / 2, y + 1, 0.9)
    img = Image.fromarray(to_u8(base)).convert("RGBA")
    a = img.split()[3]
    a.paste(0, (0, y0, REEL_W, min(REEL_H, y0 + h)))
    img.putalpha(a)
    if words:
        if look["over"]:  # a soft dark band so large captions read over his shirt
            def alpha(i):  # smooth bell, 0 at both edges
                x = max(0.0, 1 - abs(i - 280) / 280)
                return int(165 * x * x * (3 - 2 * x))
            band = Image.new("L", (1, 560))
            band.putdata([alpha(i) for i in range(560)])
            dark = Image.new("RGBA", (REEL_W, 560), brand.NAVY_DEEP + (0,))
            dark.putalpha(band.resize((REEL_W, 560)))
            img.alpha_composite(dark, (0, look["cap"] - 280))
        draw_caption(img, words, active, look["cap"], look["size"], CREAM if not look["over"] else WHITE)
    return img


def render(key, clip, words, dur, out):
    look = LOOKS[key]
    y0, h = look["pic"]
    with tempfile.TemporaryDirectory() as d:
        seq, t = [], 0.0

        def add(t0, t1, img):
            p = os.path.join(d, f"c{len(seq):04d}.png")
            img.save(p, compress_level=1)
            seq.append((p, t1 - t0))
        for t0, t1, g, wi in caption_states(words, dur):
            t0, t1 = max(t0, t), min(t1, dur)
            if t1 - t0 < 0.02:
                continue
            if t0 > t + 0.01:
                add(t, t0, chrome(look))
            add(t0, t1, chrome(look, g, wi))
            t = t1
        if t < dur:
            add(t, dur, chrome(look))
        lst = os.path.join(d, "chrome.txt")
        with open(lst, "w") as f:
            f.write("".join(f"file '{p}'\nduration {dd:.3f}\n" for p, dd in seq) + f"file '{seq[-1][0]}'\n")
        fc = (f"[0:v]scale=-2:{h}:flags=lanczos,crop={REEL_W}:{h},unsharp=5:5:0.4,fps={brand.FPS},setsar=1,"
              f"pad={REEL_W}:{max(REEL_H, y0 + h)}:0:{y0}[v0];[1:v]fps={brand.FPS},format=rgba[ch];"
              f"[v0][ch]overlay=0:0:shortest=1,scale=540:960:flags=lanczos,format=yuv420p[v]")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-t", f"{dur:.3f}", "-i", clip, "-f", "concat", "-safe", "0", "-i", lst,
                        "-filter_complex", fc, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
                        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-t", f"{dur:.3f}", out], check=True)


def main():
    clip, words, out_dir = sys.argv[1], json.load(open(sys.argv[2])), sys.argv[3]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", clip],
                               capture_output=True, text=True, check=True).stdout)
    os.makedirs(out_dir, exist_ok=True)
    for key in LOOKS:
        out = os.path.join(out_dir, key + ".mp4")
        render(key, clip, words, dur, out)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1.0", "-i", out, "-frames:v", "1", "-q:v", "4", out[:-4] + ".jpg"], check=True)
        print(out)


if __name__ == "__main__":
    main()
