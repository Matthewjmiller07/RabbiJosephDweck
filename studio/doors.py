"""The Parasha with Rabbi Dweck · Haftara Series: "Doors" cut of a full episode.

Same class, same opening and closing cards, plus a chapter card in front of every story he tells: a doorway in the
series gold that swings open on warm light, the story's name and where it comes from, and a row of five doors showing
how far along we are. While a story plays, a thin ribbon along the bottom marks where it sits in the class, and a small
tag names it for the first few seconds. Cards are rendered with brand.py's frame-by-frame engine.
"""
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import brand
from brand import (CREAM, GOLD, NAVY_DEEP, Backdrop, Layer, clamp, comp, ease, ease_io, font, fit_font, glow_img, prog,
                   rule_img, text_img, to_u8)

SS = 3  # supersampling for the line art


def arch_mask(w, h, inset=0):
    """Doorway: rectangle with a semicircular head, as an 'L' mask (w × h), drawn supersampled."""
    m = Image.new("L", (w * SS, h * SS), 0)
    d = ImageDraw.Draw(m)
    i = inset * SS
    r = (w * SS) / 2 - i
    d.rectangle([i, r + i, w * SS - i, h * SS - i], fill=255)
    d.ellipse([i, i, w * SS - i, 2 * r + i], fill=255)
    return m.resize((w, h), Image.LANCZOS)


def door_art(w, h):
    """(frame outline, light-filled doorway, left panel, right panel) as RGBA images, each w × h (panels w/2 × h)."""
    mask = arch_mask(w, h)
    mask = ImageChops.multiply(mask, Image.new("L", (w, h), 255))
    ring = ImageChops.subtract(mask, arch_mask(w, h, 5))
    outline = Image.new("RGBA", (w, h), GOLD + (0,))
    outline.putalpha(ring)
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    glow = np.clip(1.0 - 0.9 * np.sqrt(xx ** 2 * 0.9 + (yy - 0.66) ** 2 * 1.5), 0.0, 1.0)
    light = np.zeros((h, w, 4), np.uint8)
    light[..., 0], light[..., 1], light[..., 2] = (255 * (0.82 + 0.18 * glow)), (232 * (0.78 + 0.22 * glow)), (178 * (0.7 + 0.3 * glow))
    light[..., 3] = (np.asarray(mask, np.float32) * (0.78 + 0.22 * glow)).astype(np.uint8)
    light = Image.fromarray(light, "RGBA")
    # panels: deep navy with a gold inset moulding and a small handle
    body = Image.new("RGBA", (w, h), (11, 29, 54, 255))
    ink = ImageDraw.Draw(body)
    inner = ImageChops.subtract(arch_mask(w, h, 20).filter(ImageFilter.MaxFilter(3)), arch_mask(w, h, 22))
    mould = Image.new("RGBA", (w, h), GOLD + (0,))
    mould.putalpha(inner.point(lambda v: int(v * 0.55)))
    body.alpha_composite(mould)
    ink.line([(w // 2, 14), (w // 2, h)], fill=GOLD + (150,), width=2)
    for side in (-1, 1):
        cx, cy = w // 2 + side * 20, int(h * 0.58)
        ink.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=GOLD + (230,))
    body.putalpha(ImageChops.multiply(body.split()[3], mask))
    return outline, light, body.crop((0, 0, w // 2, h)), body.crop((w // 2, 0, w, h))


def door_glyph(kind, w=24, h=38):
    """Tiny doorway for the five-doors row: 'now' (solid gold), 'past' (solid cream), 'next' (outline)."""
    m = arch_mask(w, h)
    img = Image.new("RGBA", (w + 12, h + 12), (0, 0, 0, 0))
    col, alpha = {"now": (GOLD, 255), "past": (CREAM, 120), "next": (CREAM, 55)}[kind]
    tile = Image.new("RGBA", (w, h), col + (0,))
    tile.putalpha(m.point(lambda v: int(v * alpha / 255)))
    img.alpha_composite(tile, (6, 6))
    return img


def wrap2(text, name, size, maxw):
    """Title on one line if it fits, else two balanced lines. Returns (lines, font)."""
    f = fit_font(text, name, size, maxw)
    if text_img(text, f, CREAM, pad=0).width <= maxw:
        return [text], f
    words = text.split()
    best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
    lines = [" ".join(words[:best]), " ".join(words[best:])]
    f = min((fit_font(l, name, size, maxw) for l in lines), key=lambda x: x.size)
    return lines, f


class StoryCard:
    """Chapter card: a gold doorway swings open on warm light; the story's name and source; five doors, this one lit."""
    dur = 4.6

    def __init__(self, W, H, idx, total, title, ref, line=""):
        self.W, self.H = W, H
        self.bg = Backdrop(W, H, seed=20 + idx)
        self.bgt = 7 * idx  # each card's light drifts from a different place
        dw, dh = 330, 560
        self.mask = arch_mask(dw, dh)
        self.dw, self.dh = dw, dh
        outline, light, lp, rp = door_art(dw, dh)
        self.outline, self.light = Layer(outline), Layer(light)
        self.lp, self.rp = lp, rp
        self.glow = Layer(glow_img(outline, 18, GOLD, 0.8))
        self.cx, self.yb = int(W * 0.275), int(H * 0.5 + dh / 2)
        xl = int(W * 0.5)
        self.xl = xl
        maxw = int(W * 0.40)
        lines, tf = wrap2(title, "Marcellus", 100, maxw)
        self.kick = Layer(text_img(f"DOOR {idx} OF {total}", font("Lato-700", 26), GOLD, 0.34))
        self.ref = Layer(text_img(ref.upper(), font("Lato-700", 22), CREAM, 0.26))
        self.lines = [Layer(text_img(l, tf, brand.WHITE, 0.01), blur=True) for l in lines]
        self.tf = tf
        self.line = Layer(text_img(line, font("Lato-400", 30), CREAM, 0.02)) if line else None
        self.rule = Layer(rule_img(460))
        self.row = [Layer(door_glyph("now" if i + 1 == idx else "past" if i + 1 < idx else "next")) for i in range(total)]
        self.floor_w = dw

    def _left(self, layer, x, y, op, focus=1.0, pad=24):
        comp(self._f, layer, x + layer.w / 2 - pad, y, op, focus=focus)

    def frame(self, t):
        f = self.bg.frame(t + self.bgt)
        self._f = f
        W, H, cx, yb, dw, dh = self.W, self.H, self.cx, self.yb, self.dw, self.dh
        cy = yb - dh / 2
        appear = ease(prog(t, 0.15, 1.0))
        p = ease_io(prog(t, 0.8, 1.7))  # how far the doors have swung
        # spill of light on the floor, growing as the doors open
        spill = Image.new("L", (W // 4, H // 4), 0)
        k = p
        if k > 0:
            top = dw / 4 * (1 - 0.15 * k)
            pts = [(cx / 4 - top, yb / 4), (cx / 4 + top, yb / 4), (cx / 4 + top + 60 * k, yb / 4 + 70 * k),
                   (cx / 4 - top - 60 * k, yb / 4 + 70 * k)]
            ImageDraw.Draw(spill).polygon(pts, fill=int(255 * 0.6 * k))
            spill = spill.filter(ImageFilter.GaussianBlur(9)).resize((W, H), Image.BILINEAR)
            a = np.asarray(spill, np.float32)[..., None] / 255
            f += a * np.array([70, 54, 22], np.float32)
        comp(f, self.light, cx, cy, p * (0.92 + 0.08 * np.sin(t * 2.4)))
        pw = self.lp.width
        w_now = max(2, int(pw * (1 - 0.93 * p)))
        for panel, side in ((self.lp, -1), (self.rp, 1)):
            img = panel.resize((w_now, dh), Image.BILINEAR)
            box = (0, 0, w_now, dh) if side < 0 else (dw - w_now, 0, dw, dh)  # keep the leaves inside the doorway's arch
            img.putalpha(ImageChops.multiply(img.split()[3], self.mask.crop(box)))
            x_edge = cx + side * dw / 2  # hinged at the outer edge
            comp(f, Layer(img), x_edge - side * w_now / 2, cy, appear * (1 - clamp((p - 0.55) / 0.4)))
        comp(f, self.glow, cx, cy, 0.55 * appear)
        comp(f, self.outline, cx, cy, appear, shine=prog(t, 2.6, 1.3))
        # text
        y0 = H * 0.5 - 40 - (len(self.lines) - 1) * 52
        e = ease(prog(t, 0.5, 0.9))
        self._left(self.kick, self.xl, y0 - 130 + 12 * (1 - e), 0.95 * e)
        k2 = ease_io(prog(t, 0.7, 1.0))
        if k2 > 0:
            w = max(2, int(self.rule.w * k2))
            comp(f, Layer(self.rule.img.resize((w, self.rule.h))), self.xl + w / 2 - 6, y0 - 92, 1.0)
        for i, ln in enumerate(self.lines):
            q = ease(prog(t, 1.0 + 0.28 * i, 1.3))
            self._left(ln, self.xl, y0 + i * 112 + 22 * (1 - q), q, focus=q)
        yy = y0 + (len(self.lines) - 1) * 112 + 96
        e = ease(prog(t, 1.9, 0.9))
        self._left(self.ref, self.xl, yy, 0.9 * e)
        if self.line:
            self._left(self.line, self.xl, yy + 58, 0.82 * ease(prog(t, 2.2, 0.9)))
        rx = self.xl - 6
        for i, g in enumerate(self.row):
            comp(f, g, rx + 25 + i * 54, H * 0.5 + 250, ease(prog(t, 1.5 + 0.1 * i, 0.7)))
        return to_u8(f)



# ───────── overlays while a story plays ─────────
def ribbon_png(W, H, bounds, active, labels_font=None, total=None):
    """Thin class timeline along the bottom: story spans on a hairline, the current one in gold. bounds: [(a, b)] as fractions."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, x1, y = 170, W - 170, H - 46
    d.rounded_rectangle([x0 - 24, y - 40, x1 + 24, y + 22], radius=16, fill=NAVY_DEEP + (110,))
    d.line([(x0, y), (x1, y)], fill=CREAM + (70,), width=2)
    f = font("Lato-700", 17)
    for i, (a, b) in enumerate(bounds):
        xa, xb = x0 + (x1 - x0) * a, x0 + (x1 - x0) * b
        on = i == active
        d.line([(xa + 3, y), (xb - 3, y)], fill=(GOLD + (255,)) if on else (CREAM + (120,)), width=7 if on else 3)
        c = (xa + xb) / 2
        label = str(i + 1)
        tw = d.textlength(label, font=f)
        d.text((c - tw / 2, y - 31), label, font=f, fill=(GOLD + (255,)) if on else (CREAM + (150,)))
    return img


def chip_png(num, total, title, H_W=(1920, 1080)):
    """Tag naming the story for its first seconds: 'DOOR 2 · Abraham, Sarah & Ishmael', lower left."""
    W, H = H_W
    a, b = font("Lato-700", 20), font("Marcellus", 36)
    ka = text_img(f"DOOR {num} OF {total}", a, GOLD, 0.3, pad=0)
    tb = text_img(title, b, brand.WHITE, 0.01, pad=0)
    pw, ph = max(ka.width, tb.width) + 70, ka.height + tb.height + 44
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x, y = 64, H - 150 - ph
    chip = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    ImageDraw.Draw(chip).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=18, fill=NAVY_DEEP + (205,), outline=GOLD + (170,), width=2)
    ImageDraw.Draw(chip).line([(22, 20), (22, ph - 20)], fill=GOLD + (255,), width=4)
    chip.alpha_composite(ka, (42, 16))
    chip.alpha_composite(tb, (42, 22 + ka.height))
    img.alpha_composite(chip, (x, y))
    return img
