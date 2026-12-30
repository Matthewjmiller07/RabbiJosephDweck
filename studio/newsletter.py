"""The weekly-newsletter film (30s, 16:9) that runs near the start of the full episode: a promise, the real newsletter gliding past in
perspective while its sections are named, then a sign-up screen with a QR code. Same navy/gold look as the other cards.

    python3 newsletter.py page <newsletter.html>   refresh brand/newsletter-page.jpg from a newer issue (then check STOPS)
    python3 newsletter.py stills <dir>             a few frames, to check
"""
import math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import brand  # noqa: E402
from brand import CREAM, GOLD, WHITE, Backdrop, Layer, comp, ease, ease_io, fit_font, font, prog, rule_img, seal_img, glow_img, text_img, to_u8  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

PAGE = os.path.join(HERE, "brand", "newsletter-page.jpg")  # the newsletter at 600 css px, 2×
# (y on the page in css px, headline lines, line under it). The names are the newsletter's own.
STOPS = [(215, ["This week’s shi’ur"], "The full class, to watch or listen"),
         (835, ["The Parasha Reader"], "Print it for your Shabbat table"),
         (1235, ["The parasha", "in English"], "Read aloud by Rabbi Dweck"),
         (2500, ["What’s on his mind"], "A quote, a book and an idea"),
         (3150, ["Questions", "for the table"], "To talk about together")]
INTRO, STEP = 5.0, 3.4
CTA = INTRO + STEP * len(STOPS)  # 22s


def perspective(src, dst):
    """PIL coefficients that map the output quad `dst` back to `src` (four corners each)."""
    a, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        a += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    return np.linalg.solve(np.array(a, float), np.array(b, float))


class NewsletterFilm:
    dur = 30.0

    def __init__(self, W=1920, H=1080):
        self.W, self.H, self.bg = W, H, Backdrop(W, H, seed=17)
        page = Image.open(PAGE).convert("RGB")
        self.k = 860 / 600
        self.page = page.resize((860, round(page.height * 860 / page.width)), Image.LANCZOS)
        self.vh = 1300
        fade = np.clip(np.minimum(np.arange(self.vh), np.arange(self.vh)[::-1]) / 150, 0, 1)
        self.mask = Image.fromarray(np.repeat((fade * 255).astype(np.uint8)[:, None], 860, 1))
        big = lambda s, size, col=WHITE: Layer(text_img(s, fit_font(s, "Marcellus", size, 1500), col, 0.01), blur=True)
        self.intro = [(Layer(text_img("FROM RABBI JOSEPH DWECK", font("Lato-700", 28), GOLD, 0.4)), 350, 0.3),
                      (big("Bring the parasha", 138), 490, 0.7), (big("to your Shabbat table", 138, CREAM), 650, 1.5)]
        self.rule, self.rule_l = Layer(rule_img(560)), rule_img(420)
        self.kick = Layer(text_img("EVERY WEEK, IN YOUR INBOX", font("Lato-700", 25), GOLD, 0.3, pad=30))
        self.stops = [([Layer(text_img(ln, fit_font(ln, "Marcellus", 96, 790), WHITE, 0.01, pad=30), blur=True) for ln in lines],
                       Layer(text_img(sub, font("Lato-400", 38), CREAM, 0.01, pad=30))) for _, lines, sub in STOPS]
        self.seal, self.glow = Layer(seal_img(150)), Layer(glow_img(seal_img(150), 16, GOLD, 0.7))
        self.cta = [(big("The Weekly", 124), 400, 0.3), (big("Newsletter", 124), 530, 0.5),
                    (Layer(text_img("Weekly Torah learning from Rabbi Joseph Dweck", font("Lato-400", 34), CREAM, 0.01)), 655, 1.1),
                    (Layer(text_img("Subscribe: link in the description", font("Lato-700", 40), GOLD, 0.02)), 745, 1.5)]
        self.qr = Layer(brand.qr_tile(430))
        self.scan = Layer(text_img("SCAN TO SUBSCRIBE", font("Lato-700", 26), GOLD, 0.3))
        self.url = Layer(text_img(brand.NEWS_URL, font("Lato-400", 26), CREAM, 0.04))
        rng = np.random.default_rng(4)
        self.dust = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(12, 46), rng.uniform(0, 6.28), int(rng.choice([5, 7, 10, 16]))) for _ in range(70)]
        self.mote = {}
        for r in (5, 7, 10, 16):
            m = Image.new("RGBA", (r * 6, r * 6), GOLD + (0,))
            yy, xx = np.mgrid[0:r * 6, 0:r * 6]
            m.putalpha(Image.fromarray((np.exp(-(((xx - 3 * r) ** 2 + (yy - 3 * r) ** 2) / r ** 2)) * 230).astype(np.uint8)))
            self.mote[r] = Layer(m)

    def scroll(self, t):
        """Top of the visible page, in page pixels: glides from one section to the next, and never quite stops."""
        ys = [s[0] * self.k for s in STOPS]
        y = ys[0]
        for i in range(1, len(ys)):
            y += (ys[i] - ys[i - 1]) * ease_io(prog(t, INTRO + STEP * i - 0.55, 1.1))
        return y + 9 * (t - INTRO) - 300

    def draw_page(self, f, t):
        inn, out = ease(prog(t, INTRO - 0.7, 1.6)), ease_io(prog(t, CTA - 0.5, 0.9))
        op = inn * (1 - out)
        if op < 0.01:
            return
        y = self.scroll(t)
        view = Image.new("RGB", (860, self.vh), (250, 247, 240))
        view.paste(self.page, (0, -int(y)))
        # sub-pixel scrolling goes into the source quad
        fy, sway, lift = y - int(y), 14 * math.sin(t * 0.35), 260 * (1 - inn) - 200 * out
        x0, x1, h0, h1 = 1050 + sway, 1770 + sway * 0.4, 585, 700   # left edge further away than the right
        cy = self.H / 2 + lift
        quad = [(x0, cy - h0), (x1, cy - h1), (x1, cy + h1), (x0, cy + h0)]
        c = perspective([(0, fy), (860, fy), (860, self.vh + fy), (0, self.vh + fy)], quad)
        size = (self.W, self.H)
        rgb = np.asarray(view.transform(size, Image.PERSPECTIVE, c, Image.BICUBIC), np.float32)
        a = self.mask.transform(size, Image.PERSPECTIVE, c, Image.BILINEAR)
        halo = np.asarray(a.resize((240, 135)).filter(ImageFilter.GaussianBlur(9)).resize(size, Image.BILINEAR), np.float32)[..., None] / 255
        f += halo * np.array(GOLD, np.float32) * 0.30 * op
        a = np.asarray(a, np.float32)[..., None] / 255 * op
        f *= 1 - a
        f += rgb * 0.95 * a

    def left(self, f, layer, x, y, op, focus=1.0, shine=None):
        comp(f, layer, x - 30 + layer.w / 2, y, op, focus, shine)

    def frame(self, t):
        W, H = self.W, self.H
        f = self.bg.frame(t + 3, light=1.2)
        for x, y, v, ph, r in self.dust:
            comp(f, self.mote[r], (x + 30 * math.sin(t * 0.4 + ph)) % W, (y - v * t) % (H + 60) - 30, (0.16 if r > 9 else 0.4) * (0.6 + 0.4 * math.sin(t * 1.3 + ph)))
        # 1 · the promise
        out = ease_io(prog(t, INTRO - 0.9, 0.8))
        if out < 1:
            for i, (layer, y, at) in enumerate(self.intro):
                p = ease(prog(t, at, 1.3))
                comp(f, layer, W / 2, y + 24 * (1 - p) - 30 * out, p * (1 - out), focus=p, shine=prog(t, at + 1.2, 1.5) if i else None)
            comp(f, self.rule, W / 2, 765, ease(prog(t, 2.2, 1.0)) * (1 - out))
        # 2 · the newsletter itself
        self.draw_page(f, t)
        if INTRO - 0.5 < t < CTA + 0.3:
            op = ease(prog(t, INTRO - 0.1, 0.8)) * (1 - ease_io(prog(t, CTA - 0.5, 0.6)))
            self.left(f, self.kick, 150, 330, op)
            w = max(2, int(420 * ease_io(prog(t, INTRO + 0.1, 1.0))))
            comp(f, Layer(self.rule_l.resize((w, self.rule_l.height))), 150 + w / 2, 382, op)
            for i, (lines, sub) in enumerate(self.stops):
                a = INTRO + STEP * i
                p, q = ease(prog(t, a + 0.1, 0.9)), ease_io(prog(t, a + STEP - 0.4, 0.45))
                if t < a or q >= 1:
                    continue
                for j, ln in enumerate(lines):
                    self.left(f, ln, 150, 490 + 108 * j + 22 * (1 - p) - 18 * q, p * (1 - q), p, prog(t, a + 1.0, 1.3))
                s = ease(prog(t, a + 0.45, 0.8))
                self.left(f, sub, 150, 490 + 108 * len(lines) - 8 + 16 * (1 - s) - 18 * q, 0.92 * s * (1 - q))
        # 3 · subscribe
        u = t - CTA
        if u > 0:
            lx = 690
            comp(f, self.glow, lx, 235, 0.6 * ease(prog(u, 0.3, 1.0)))
            comp(f, self.seal, lx, 235, ease(prog(u, 0.1, 0.9)), shine=prog(u, 1.3, 1.4))
            for i, (layer, y, at) in enumerate(self.cta):
                p = ease(prog(u, at, 1.0))
                comp(f, layer, lx, y + 20 * (1 - p), p, focus=p, shine=prog(u, 2.2, 1.4) if i < 2 else None)
            p = ease(prog(u, 0.5, 1.0))
            comp(f, self.qr, 1430, 480 + 40 * (1 - p), p)
            comp(f, self.scan, 1430, 755, ease(prog(u, 1.0, 0.8)))
            comp(f, self.url, W / 2, H - 120, 0.8 * ease(prog(u, 1.7, 0.8)))
        return to_u8(f)


def shoot(html):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 600, "height": 1000}, device_scale_factor=2)
        pg.goto("file://" + os.path.abspath(html), wait_until="networkidle")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=PAGE, full_page=True, type="jpeg", quality=88)
        b.close()


if __name__ == "__main__":
    if sys.argv[1] == "page":
        shoot(sys.argv[2])
    else:
        film = NewsletterFilm()
        for t in (3.4, 5.4, 7.2, 10.2, 14.0, 17.3, 20.6, 28.0):
            Image.fromarray(film.frame(t)).save(os.path.join(sys.argv[2], f"nl-{t:04.1f}.jpg"), quality=88)
