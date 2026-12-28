#!/usr/bin/env python3
"""Check that nothing drawn on an episode's reels can end up under the apps' own buttons and titles: every overlay state (header, every
caption, both end cards) is drawn and its ink measured against brand.SAFE_* (the strictest margins across Instagram, Facebook, Shorts, TikTok).

    python3 safezone.py <video>
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import brand, prerelease, produce, versions  # noqa: E402
from PIL import Image  # noqa: E402
from produce import caption_states, clean_words, pick_span  # noqa: E402


def ink(draw):
    """Bounding boxes (above SIDE_Y, below SIDE_Y) of the pixels `draw` puts on an empty layer."""
    im = Image.new("RGBA", (brand.REEL_W, brand.REEL_H), (0, 0, 0, 0))
    draw(im)
    a = np.asarray(im)[..., 3] > 40
    out = []
    for y0, y1 in ((0, brand.SIDE_Y), (brand.SIDE_Y, brand.REEL_H)):
        ys, xs = np.where(a[y0:y1])
        if len(ys):
            out.append((int(xs.min()), int(ys.min()) + y0, int(xs.max()), int(ys.max()) + y0))
    return out


def bad(box):
    x0, y0, x1, y1 = box
    right = brand.SAFE_R if y1 >= brand.SIDE_Y else brand.REEL_W - brand.SAFE_L
    return x0 < brand.SAFE_L or x1 > right or y0 < brand.SAFE_T or y1 > brand.SAFE_B


def main():
    src = os.path.abspath(sys.argv[1])
    parasha, title = produce.parse_name(src)
    name = brand.short_parasha(parasha)
    work = os.path.join(produce.WORK_ROOT, produce.slugify(f"{parasha} {title}"))
    words, fails, n = json.load(open(os.path.join(work, "words.json"))), 0, 0

    def check(label, draw):
        nonlocal fails, n
        n += 1
        for b in ink(draw):
            if bad(b):
                fails += 1
                print("OUTSIDE", label, b)
    for p in json.load(open(os.path.join(work, "picks.json"))):
        def header(im):
            for layer, y in brand.reel_header(p["hook"], name, p.get("credit")):
                im.alpha_composite(layer, ((brand.REEL_W - layer.width) // 2, int(y - layer.height / 2)))
        check(p["id"] + " header", header)
        cap = brand.ReelChrome(p["hook"], p.get("credit"), name).cap
        ws = clean_words(pick_span(words, p)[2], p.get("fixes", []))
        for g in {tuple(s[2]) for s in caption_states(ws, 1e9)}:
            def expanded(im, g=g):
                t = Image.new("RGBA", (brand.REEL_W, 260), (0, 0, 0, 0))
                brand.draw_caption(t, g, -1, 130, 54, brand.WHITE, 2 * (brand.SAFE_R - brand.REEL_W // 2))
                im.alpha_composite(t, (0, versions.ECAP_Y - 130))
            check(f"{p['id']} expanded caption {' '.join(g)!r}", expanded)
            check(f"{p['id']} classic caption {' '.join(g)!r}", lambda im, g=g: brand.draw_caption(im, g, -1, *cap))
    for label, card in (("end card", brand.ReelEndCard(parasha=name)),
                        ("pre-release end card", brand.ReelEndCard(cta=prerelease.CTA, coming=("The full Parasha class", "is out this Wednesday")))):
        layers = [(card.seal, 360)] + card.head + [(card.cta, 755)] + [(t, 873 + i * 151) for i, t in enumerate(card.tiles)]
        check(label, lambda im: [im.alpha_composite(l.img, ((brand.REEL_W - l.w) // 2, int(y - l.h / 2))) for l, y in layers])
    print(f"{n} overlay states checked, {fails} outside the safe area")
    sys.exit(bool(fails))


if __name__ == "__main__":
    main()
