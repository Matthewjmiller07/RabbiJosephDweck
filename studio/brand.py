"""The Parasha with Rabbi Dweck · Haftara Series — brand cards, rendered frame by frame (numpy + Pillow → ffmpeg).

Cards: opening title, opening logo (seal), closing (16:9, full video); reel frame + reel end card (9:16).
Look: deep navy with a slow drifting light, fine grain, cream Marcellus type, gold rules, the Office of Rabbi Dweck seal.
"""
import math, os, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 30
NAVY_DEEP, NAVY, NAVY_LIGHT = (6, 19, 38), (15, 43, 79), (36, 80, 132)
GOLD, CREAM, WHITE = (204, 172, 110), (244, 236, 223), (255, 255, 255)
SERIES = "THE PARASHA WITH RABBI DWECK"
SUBSERIES = "HAFTARA SERIES"
LINKS = [("youtube", "YouTube", "Rabbi Joseph Dweck"),
         ("spotify", "Spotify", "The Parasha with Rabbi Dweck"),
         ("app", "The App", "RabbiJosephDweck.com/app")]
NEWS_URL = "rabbijosephdweck.netlify.app/newsletter"  # redirects to the sign-up form (public/_redirects)


# ───────── helpers ─────────
def font(name, size):
    return ImageFont.truetype(os.path.join(HERE, "fonts", name + ".ttf"), size)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):  # easeOutCubic on [0,1]
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_io(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def prog(t, start, dur):
    return clamp((t - start) / dur)


class Layer:
    """Pre-rendered RGBA sprite (float arrays) with blurred variants for focus-pull reveals."""

    BLURS = (14, 9, 5, 2.5, 1, 0)

    def __init__(self, img, blur=False):
        self.img = img
        self.w, self.h = img.size
        self.variants = [self._arr(img.filter(ImageFilter.GaussianBlur(r)) if r else img) for r in (self.BLURS if blur else (0,))]

    @staticmethod
    def _arr(img):
        a = np.asarray(img, dtype=np.float32)
        return a[..., :3], a[..., 3:4] / 255.0

    def pick(self, focus):
        n = len(self.variants)
        return self.variants[min(n - 1, int(round(clamp(focus) * (n - 1))))]


def comp(frame, layer, cx, cy, opacity=1.0, focus=1.0, shine=None):
    """Composite a Layer centred at (cx, cy). shine: 0..1 progress of a diagonal light sweep."""
    if opacity <= 0.003:
        return
    rgb, a = layer.pick(focus)
    H, W = frame.shape[:2]
    x0, y0 = int(round(cx - layer.w / 2)), int(round(cy - layer.h / 2))
    x1, y1 = x0 + layer.w, y0 + layer.h
    sx0, sy0, sx1, sy1 = max(0, -x0), max(0, -y0), layer.w - max(0, x1 - W), layer.h - max(0, y1 - H)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    rgb, a = rgb[sy0:sy1, sx0:sx1], a[sy0:sy1, sx0:sx1] * opacity
    if shine is not None and 0 < shine < 1:
        yy, xx = np.mgrid[sy0:sy1, sx0:sx1].astype(np.float32)
        c = -0.35 * layer.w + shine * 1.7 * (layer.w + 0.4 * layer.h)
        band = np.exp(-(((xx + 0.4 * yy) - c) / (0.09 * layer.w + 20)) ** 2)[..., None]
        rgb = rgb + (255 - rgb) * band * 0.75
    region = frame[max(0, y0):max(0, y0) + (sy1 - sy0), max(0, x0):max(0, x0) + (sx1 - sx0)]
    region *= (1 - a)
    region += rgb * a


def text_img(text, fnt, color, tracking=0.0, pad=24):
    """Text sprite with letter tracking (em fraction) and padding so blur doesn't clip."""
    d = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    sp = tracking * fnt.size
    widths = [d.textlength(ch, font=fnt) for ch in text]
    tw = int(sum(widths) + sp * max(0, len(text) - 1))
    asc, desc = fnt.getmetrics()
    img = Image.new("RGBA", (tw + 2 * pad, asc + desc + 2 * pad), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    x = pad
    if tracking:
        for ch, w in zip(text, widths):
            dr.text((x, pad), ch, font=fnt, fill=color + (255,))
            x += w + sp
    else:
        dr.text((x, pad), text, font=fnt, fill=color + (255,))
    return img


def fit_font(text, name, size, maxw, tracking=0.0):
    while size > 20:
        f = font(name, size)
        if text_img(text, f, WHITE, tracking, pad=0).width <= maxw:
            return f
        size -= 2
    return font(name, size)


def rule_img(w, color=GOLD, h=2):
    """Gold hairline that fades out at both ends."""
    x = np.linspace(-1, 1, w)
    alpha = (np.clip(1 - np.abs(x) ** 3, 0, 1) * 255).astype(np.uint8)
    arr = np.zeros((h + 8, w, 4), np.uint8)
    arr[4:4 + h, :, :3] = color
    arr[4:4 + h, :, 3] = alpha
    return Image.fromarray(arr, "RGBA")


def seal_img(size, color=CREAM):
    """The Office of Rabbi Dweck seal, recoloured (the source is maroon on transparent)."""
    src = Image.open(os.path.join(HERE, "brand", "seal.png")).convert("RGBA")
    a = src.split()[3].resize((size, size), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 80, 2))
    img = Image.new("RGBA", (size, size), color + (0,))
    img.putalpha(a)
    return img


def glow_img(base, radius, color=GOLD, strength=1.0):
    pad = radius * 3
    a = base.split()[3]
    big = Image.new("L", (base.width + 2 * pad, base.height + 2 * pad), 0)
    big.paste(a, (pad, pad))
    big = big.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * 2.2 * strength)))
    img = Image.new("RGBA", big.size, color + (0,))
    img.putalpha(big)
    return img


def icon_img(kind, size):
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind == "youtube":
        d.rounded_rectangle([0, s * 0.16, s, s * 0.84], radius=s * 0.2, fill=(255, 0, 0, 255))
        d.polygon([(s * 0.40, s * 0.33), (s * 0.40, s * 0.67), (s * 0.69, s * 0.5)], fill=(255, 255, 255, 255))
    elif kind == "spotify":
        d.ellipse([0, 0, s, s], fill=(30, 215, 96, 255))
        for i, (y, w, th) in enumerate([(0.33, 0.62, 0.075), (0.5, 0.52, 0.062), (0.65, 0.42, 0.05)]):
            box = [s * (0.5 - w / 2), s * y, s * (0.5 + w / 2), s * (y + 0.32)]
            d.arc(box, 200, 340, fill=(0, 0, 0, 255), width=int(s * th))
    elif kind == "newsletter":  # gold tile, navy envelope
        d.rounded_rectangle([0, 0, s, s], radius=s * 0.22, fill=GOLD + (255,))
        x0, y0, x1, y1 = s * 0.19, s * 0.28, s * 0.81, s * 0.72
        d.rounded_rectangle([x0, y0, x1, y1], radius=s * 0.04, outline=NAVY_DEEP + (255,), width=int(s * 0.05))
        d.line([(x0 + s * 0.03, y0 + s * 0.04), (s * 0.5, s * 0.54), (x1 - s * 0.03, y0 + s * 0.04)], fill=NAVY_DEEP + (255,), width=int(s * 0.05), joint="curve")
    else:  # app: cream tile with the maroon seal
        d.rounded_rectangle([0, 0, s, s], radius=s * 0.22, fill=CREAM + (255,))
        seal = Image.open(os.path.join(HERE, "brand", "seal.png")).convert("RGBA").resize((int(s * 0.8), int(s * 0.8)), Image.LANCZOS)
        img.alpha_composite(seal, (int(s * 0.1), int(s * 0.1)))
    return img.resize((size, size), Image.LANCZOS)


def qr_tile(size):
    """QR code for the newsletter sign-up, navy on a cream tile."""
    import segno
    q = [list(row) for row in segno.make("https://" + NEWS_URL, error="m", micro=False).matrix]
    n = len(q)
    cell = int(size * 0.84 / n)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.06), fill=CREAM + (255,))
    o = (size - n * cell) // 2
    for y, row in enumerate(q):
        for x, v in enumerate(row):
            if v:
                d.rectangle([o + x * cell, o + y * cell, o + (x + 1) * cell - 1, o + (y + 1) * cell - 1], fill=NAVY_DEEP + (255,))
    return img


def newsletter_banner(w, h):
    """Wide newsletter tile for the 16:9 closing card, gold-edged so it leads, with the QR code at its right end."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=28, fill=GOLD + (34,), outline=GOLD + (255,), width=3)
    img.alpha_composite(icon_img("newsletter", 120), (48, (h - 120) // 2))
    d.text((208, h / 2 - 78), "Get the weekly newsletter", font=font("Marcellus", 58), fill=WHITE + (255,))
    d.text((210, h / 2 + 6), "The class, the Parasha Reader and questions for your Shabbat table", font=font("Lato-400", 29), fill=CREAM + (230,))
    d.text((210, h / 2 + 48), "Scan, or use the link in the description", font=font("Lato-700", 27), fill=GOLD + (255,))
    qr = qr_tile(h - 28)
    img.alpha_composite(qr, (w - qr.width - 16, 14))
    return img


# ───────── background ─────────
class Backdrop:
    """Navy radial gradient + slow drifting light + vignette + animated grain."""

    def __init__(self, W, H, seed=7):
        self.W, self.H = W, H
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        self.xx, self.yy = xx / W, yy / H
        r = np.sqrt(((self.xx - 0.5) / 0.75) ** 2 + ((self.yy - 0.42) / 0.75 * (H / W if W > H else 1)) ** 2)
        r = np.clip(r, 0, 1)[..., None]
        c0, c1, c2 = (np.array(c, np.float32) for c in (NAVY_LIGHT, NAVY, NAVY_DEEP))
        self.base = np.where(r < 0.55, c0 + (c1 - c0) * (r / 0.55), c1 + (c2 - c1) * ((r - 0.55) / 0.45))
        rng = np.random.default_rng(seed)
        self.grain = [rng.normal(0, 3.2, (H // 2, W // 2, 1)).astype(np.float32).repeat(2, 0).repeat(2, 1)[:H, :W] for _ in range(6)]
        # light is computed at 1/4 resolution, then upscaled
        self.sx, self.sy = np.meshgrid(np.linspace(0, 1, W // 4), np.linspace(0, 1, H // 4))

    def frame(self, t, light=1.0):
        f = self.base.copy()
        if light:
            cx = 0.5 + 0.28 * math.sin(t * 0.21 + 0.6)
            cy = 0.38 + 0.12 * math.cos(t * 0.17)
            g = np.exp(-(((self.sx - cx) / 0.38) ** 2 + ((self.sy - cy) / 0.45) ** 2)).astype(np.float32)
            g = np.asarray(Image.fromarray((g * 255).astype(np.uint8)).resize((self.W, self.H), Image.BILINEAR), np.float32)[..., None] / 255
            f += g * np.array([30, 42, 58], np.float32) * light
        f += self.grain[int(t * FPS) % len(self.grain)]
        return f


def to_u8(f):
    return np.clip(f, 0, 255).astype(np.uint8)


# ───────── cards ─────────
class TitleCard:
    """Opening title: series kicker, gold rule drawing out, parasha + title focus-pulling in, light sweep."""
    dur = 5.5

    def __init__(self, W, H, parasha, title):
        self.bg = Backdrop(W, H)
        self.W, self.H = W, H
        self.kicker = Layer(text_img(SERIES, font("Lato-700", 26), CREAM, 0.32))
        self.series = Layer(text_img(SUBSERIES, font("Lato-700", 24), GOLD, 0.45))
        self.rule = rule_img(560)
        self.parasha = Layer(text_img(parasha, font("Marcellus", 60), CREAM, 0.04), blur=True)
        self.title = Layer(text_img(title, fit_font(title, "Marcellus", 138, W - 260), WHITE, 0.01), blur=True)
        self.site = Layer(text_img("RabbiJosephDweck.com", font("Lato-400", 26), CREAM, 0.18))

    def frame(self, t):
        f = self.bg.frame(t)
        W, H = self.W, self.H
        cy = H * 0.5
        comp(f, self.kicker, W / 2, cy - 250 + 14 * (1 - ease(prog(t, 0.2, 1.0))), 0.85 * ease(prog(t, 0.2, 1.0)))
        k = ease_io(prog(t, 0.6, 1.1))
        if k > 0:
            w = max(2, int(self.rule.width * k))
            comp(f, Layer(self.rule.resize((w, self.rule.height))), W / 2, cy - 200, 1.0)
        comp(f, self.series, W / 2, cy - 152, 0.95 * ease(prog(t, 1.0, 0.9)))
        p = prog(t, 1.2, 1.3)
        comp(f, self.parasha, W / 2, cy - 62 + 18 * (1 - ease(p)), ease(p), focus=ease(p))
        p = prog(t, 1.6, 1.5)
        comp(f, self.title, W / 2, cy + 70 + 26 * (1 - ease(p)), ease(p), focus=ease(p), shine=prog(t, 3.2, 1.3))
        comp(f, self.site, W / 2, H - 120, 0.6 * ease(prog(t, 2.4, 1.0)))
        return to_u8(f)


class LogoCard:
    """The seal: soft gold bloom, scale-in, light sweep."""
    dur = 4.2

    def __init__(self, W, H):
        self.bg = Backdrop(W, H, seed=11)
        self.W, self.H = W, H
        size = int(min(W, H) * 0.54)
        seal = seal_img(size)
        self.seal_img = seal
        self.glow = Layer(glow_img(seal, 26, GOLD, 0.9))

    def frame(self, t):
        f = self.bg.frame(t + 5.5)
        p = ease(prog(t, 0.15, 1.6))
        s = 0.93 + 0.07 * p + 0.012 * t  # settles, then keeps a slow push-in
        size = int(self.seal_img.width * s)
        seal = Layer(self.seal_img.resize((size, size), Image.LANCZOS))
        comp(f, self.glow, self.W / 2, self.H / 2, 0.55 * ease(prog(t, 0.7, 1.4)) * (0.85 + 0.15 * math.sin(t * 2.2)))
        comp(f, seal, self.W / 2, self.H / 2, p, shine=prog(t, 1.7, 1.4))
        return to_u8(f)


def link_tile(kind, label, sub, w, h, icon=104, horizontal=False):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=28, fill=(255, 255, 255, 18), outline=(255, 255, 255, 52), width=2)
    ic = icon_img(kind, icon)
    fl, fs = font("Lato-700", 40 if horizontal else 42), font("Lato-400", 30 if horizontal else 28)
    if horizontal:
        img.alpha_composite(ic, (28, (h - icon) // 2))
        x, k = 28 + icon + 28, min(1, h / 134)
        fl, fs = font("Lato-700", round(40 * k)), min((fit_font(s, "Lato-400", round(30 * k), w - x - 20) for s in [sub] + [l[2] for l in LINKS]), key=lambda f: f.size)
        d.text((x, h / 2 - 46 * k), label, font=fl, fill=WHITE + (255,))
        d.text((x, h / 2 + 6 * k), sub, font=fs, fill=CREAM + (200,))
    else:
        img.alpha_composite(ic, ((w - icon) // 2, 48))
        for txt, f_, y, col in ((label, fl, 48 + icon + 34, WHITE + (255,)), (sub, fs, 48 + icon + 94, CREAM + (200,))):
            tw = d.textlength(txt, font=f_)
            d.text(((w - tw) / 2, y), txt, font=f_, fill=col)
    return img


class ClosingCard:
    """16:9 closing card: seal, series, the newsletter (with a QR code), and YouTube, Spotify, the app."""
    dur = 14.0

    def __init__(self, W, H):
        self.bg = Backdrop(W, H, seed=3)
        self.W, self.H = W, H
        self.seal = Layer(seal_img(150))
        self.glow = Layer(glow_img(seal_img(150), 16, GOLD, 0.7))
        self.kicker = Layer(text_img(SERIES + "  ·  " + SUBSERIES, font("Lato-700", 24), GOLD, 0.32))
        self.head = Layer(text_img("Keep learning", font("Marcellus", 88), WHITE, 0.01), blur=True)
        self.rule = Layer(rule_img(420))
        self.news = Layer(newsletter_banner(1530, 250))
        self.tiles = [Layer(link_tile(k, a, b, 490, 150, icon=88, horizontal=True)) for k, a, b in LINKS]
        self.site = Layer(text_img("RabbiJosephDweck.com", font("Lato-400", 26), CREAM, 0.18))

    def frame(self, t):
        f = self.bg.frame(t + 20)
        W, H = self.W, self.H
        comp(f, self.glow, W / 2, 150, 0.5 * ease(prog(t, 0.4, 1.2)))
        comp(f, self.seal, W / 2, 150, ease(prog(t, 0.2, 1.0)), shine=prog(t, 1.6, 1.4))
        comp(f, self.kicker, W / 2, 278, ease(prog(t, 0.5, 0.9)))
        p = ease(prog(t, 0.7, 1.2))
        comp(f, self.head, W / 2, 360 + 16 * (1 - p), p, focus=p)
        comp(f, self.rule, W / 2, 432, ease(prog(t, 1.0, 1.0)))
        p = ease(prog(t, 1.2, 0.9))
        comp(f, self.news, W / 2, 595 + 40 * (1 - p), p)
        for i, tile in enumerate(self.tiles):
            p = ease(prog(t, 1.6 + 0.22 * i, 0.9))
            comp(f, tile, W / 2 + (i - 1) * 520, 835 + 40 * (1 - p), p)
        comp(f, self.site, W / 2, H - 70, 0.6 * ease(prog(t, 2.2, 1.0)))
        out = ease_io(prog(t, self.dur - 1.4, 1.4))  # fade to black at the very end
        return to_u8(f * (1 - out))


class ReelEndCard:
    """9:16 end card: send viewers to the full class on YouTube, Spotify, or the app. Everything sits inside the safe area."""
    dur = 6.5

    def __init__(self, W=1080, H=1920, cta="Watch the full class", coming=None, parasha=None):
        """parasha: its name, large, on the card. coming=("line one", "line two"): pre-release version for reels that go out before
        the full episode. A large "coming soon" headline replaces the title, and the tiles become follow links instead of "watch now"."""
        self.bg = Backdrop(W, H, seed=5)
        self.W, self.H = W, H
        w = 2 * (SAFE_R - W // 2)  # centred, and clear of the buttons down the right-hand side
        self.seal = Layer(seal_img(120))
        self.glow = Layer(glow_img(seal_img(120), 14, GOLD, 0.7))
        big = lambda s, size, col=WHITE: Layer(text_img(s, fit_font(s, "Marcellus", size, w - 10), col, 0.01), blur=True)
        if coming:
            self.head = [(Layer(text_img("COMING SOON", font("Lato-700", 34), GOLD, 0.45)), 462), (big(coming[0], 78), 545), (big(coming[1], 78), 635)]
        elif parasha:
            self.head = [(big(parasha.upper(), 124, GOLD), 490), (big("The Parasha with Rabbi Dweck", 50), 590),
                         (Layer(text_img(SUBSERIES, font("Lato-700", 24), GOLD, 0.45)), 650)]
        else:
            self.head = [(big("The Parasha with", 64), 480), (big("Rabbi Dweck", 84), 565), (Layer(text_img(SUBSERIES, font("Lato-700", 26), GOLD, 0.45)), 645)]
        self.rule = Layer(rule_img(420))
        self.cta = Layer(text_img(cta, fit_font(cta, "Lato-700", 40, w, 0.04), CREAM, 0.04))
        self.tiles = [Layer(link_tile(k, a, b, w, REEL_TILE_H, icon=72, horizontal=True)) for k, a, b in
                      LINKS + [("newsletter", "Weekly newsletter", NEWS_URL)]]

    def frame(self, t):
        f, W = self.bg.frame(t + 9), self.W
        comp(f, self.glow, W / 2, 360, 0.5 * ease(prog(t, 0.3, 1.0)))
        comp(f, self.seal, W / 2, 360, ease(prog(t, 0.1, 0.8)), shine=prog(t, 1.2, 1.2))
        for i, (layer, y) in enumerate(self.head):
            p = ease(prog(t, 0.3 + 0.15 * i, 0.9))
            comp(f, layer, W / 2, y + 14 * (1 - p), p, focus=p)
        comp(f, self.rule, W / 2, 700, ease(prog(t, 0.8, 0.8)))
        comp(f, self.cta, W / 2, 755, ease(prog(t, 1.0, 0.8)))
        for i, tile in enumerate(self.tiles):
            p = ease(prog(t, 1.2 + 0.2 * i, 0.8))
            comp(f, tile, W / 2 + 60 * (1 - p), REEL_TILE_Y + i * REEL_TILE_STEP, p)
        return to_u8(f * (1 - ease_io(prog(t, self.dur - 0.9, 0.9))))


def render(card, out, W, H, dur=None):
    """Pipe a card's frames to ffmpeg."""
    dur = dur or card.dur
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", out],
                         stdin=subprocess.PIPE)
    for i in range(int(round(dur * FPS))):
        p.stdin.write(card.frame(i / FPS).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg failed rendering " + out)


# ───────── reel frame (static chrome around his picture) ─────────
REEL_W, REEL_H = 1080, 1920
# Safe area: the strictest published margins across Instagram, Facebook, YouTube Shorts and TikTok (288 top, 672 bottom, 192 on the
# right). Text and his face stay inside it. The right margin matters from about SIDE_Y down, where the apps stack their buttons.
SAFE_T, SAFE_B, SAFE_L, SAFE_R, SIDE_Y = 288, 1248, 65, 888, 760
# His picture: a band across the reel, cut from WIN_SRC source pixels of width, starting at the top of the source.
WIN_Y, WIN_H, WIN_SRC = 612, 446, 1920
WIN_SRC_H = round(WIN_H * WIN_SRC / REEL_W)
CAP_Y, CAP_SIZE, CAP_W = 1169, 64, 2 * (SAFE_R - REEL_W // 2) - 8  # captions: large, on the navy below his picture, well clear of his face
REEL_TILE_Y, REEL_TILE_STEP, REEL_TILE_H = 848, 114, 102  # links on the reel end card


def short_parasha(name):
    """"Haftarat Shemot 2026" → "Shemot"."""
    import re
    return re.sub(r"^(Haftarat|Haftara|Parashat|Parasha)\s+|\s*\d{4}\s*$", "", name).strip()


def reel_header(hook, parasha=None, credit=None):
    """[(sprite, y)] for the top of a reel, from SAFE_T down to about y=590: series line, the parasha's name (large, gold), the hook."""
    out = [(text_img("RABBI DWECK  ·  " + SUBSERIES, font("Lato-700", 24), WHITE, 0.26), 306)]
    if parasha:
        out.append((text_img(parasha.upper(), fit_font(parasha.upper(), "Marcellus", 118, REEL_W - 200, 0.06), GOLD, 0.06), 384))
    size, lh, y = (52, 60, 476) if credit else (60, 70, 488)
    size = min(fit_font(ln, "Marcellus", size, REEL_W - 170).size for ln in hook[:2])  # both lines the same size
    for i, ln in enumerate(hook[:2]):
        out.append((text_img(ln, font("Marcellus", size), WHITE, 0.01), y + i * lh))
    if credit:
        out.append((text_img("— " + credit.upper(), font("Lato-700", 25), WHITE, 0.18), y + 2 * lh - 12))
    return out


def draw_caption(img, words, active, cy, size, color=CREAM, maxw=REEL_W - 190):
    """Caption block centred on cy, wrapped to maxw, the spoken word in gold."""
    d, f = ImageDraw.Draw(img), font("Marcellus", size)
    lines, cur = [], []
    for i, w in enumerate(words):
        if cur and d.textlength(" ".join(x for _, x in cur) + " " + w, font=f) > maxw:
            lines.append(cur); cur = []
        cur.append((i, w))
    lines.append(cur)
    if len(lines) > 2 and size > 40:  # never more than two lines
        return draw_caption(img, words, active, cy, size - 3, color, maxw)
    if len(lines) == 2:  # even the two lines out, so no word is left alone on the second
        ws, width = lines[0] + lines[1], lambda ln: d.textlength(" ".join(w for _, w in ln), font=f)
        k = min(range(1, len(ws)), key=lambda k: max(width(ws[:k]), width(ws[k:])))
        lines = [ws[:k], ws[k:]]
    sp, lh = d.textlength(" ", font=f), round(size * 1.24)
    y = cy - len(lines) * lh / 2
    for ln in lines:
        x = (img.width - sum(d.textlength(w, font=f) for _, w in ln) - sp * (len(ln) - 1)) / 2
        for i, w in ln:
            d.text((x, y), w, font=f, fill=(GOLD if i == active else color) + (255,))
            x += d.textlength(w, font=f) + sp
        y += lh


class ReelChrome:
    """Classic look: parasha, and hook on navy, his picture (which stays clear), then large captions under it. All inside the safe area.
    Rabbi Dweck, December 2026: no small captions close to his face, and no AI-extended picture of him."""

    def __init__(self, hook_lines, credit=None, parasha=None):
        self.base = Backdrop(REEL_W, REEL_H, seed=21).frame(0.0, light=0.6)
        self.cap = (CAP_Y, CAP_SIZE, CREAM, CAP_W)
        comp(self.base, Layer(seal_img(230)), REEL_W / 2, 1500, 0.28)  # quiet, in the part the apps cover
        for img, y in reel_header(hook_lines, parasha, credit):
            comp(self.base, Layer(img), REEL_W / 2, y)
        for y in (WIN_Y - 1, WIN_Y + WIN_H):
            comp(self.base, Layer(rule_img(REEL_W, GOLD, 2)), REEL_W / 2, y + 1, 0.9)

    def frame(self, words=None, active=-1):
        """RGBA chrome with a transparent window; captions = list of words, active word in gold."""
        img = Image.fromarray(to_u8(self.base.copy())).convert("RGBA")
        if words:
            draw_caption(img, words, active, *self.cap)
        a = np.asarray(img).copy()
        a[WIN_Y:WIN_Y + WIN_H, :, 3] = 0
        return Image.fromarray(a, "RGBA")
