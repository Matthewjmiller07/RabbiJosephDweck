"""When is a haftara read, and which daily reel slots are left before that Shabbat (Hebcal, Israel schedule, Jerusalem time)."""
import datetime as dt, difflib, json, os, re, urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = ZoneInfo("Asia/Jerusalem")
JERUSALEM = 281184  # geonameid
VARIANTS = {"noah": "noach", "lech lecha": "lech-lecha", "chaye sara": "chayei sara", "toldot": "toldot", "vayetse": "vayetzei",
            "vayeshev": "vayeshev", "miketz": "miketz", "mikets": "miketz", "vayigash": "vayigash", "vayehi": "vayechi",
            "beshallah": "beshalach", "beshalah": "beshalach", "teruma": "terumah", "tetsave": "tetzaveh", "pekude": "pekudei",
            "tazria metsora": "tazria-metzora", "ahare mot": "achrei mot", "behukotai": "bechukotai", "behaalotekha": "beha'alotcha",
            "shelah": "sh'lach", "korah": "korach", "hukat": "chukat", "pinhas": "pinchas", "matot mas'ei": "matot-masei",
            "ki tetse": "ki teitzei", "ki tavo": "ki tavo", "haazinu": "ha'azinu", "vaethanan": "vaetchanan"}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "rjd-studio/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def norm(s):
    s = s.lower().replace("’", "'")
    s = re.sub(r"^(haftarat|parashat|parshat)\s+", "", s)
    s = re.sub(r"\b\d{4}\b", "", s).strip()
    return VARIANTS.get(s, s)


def shabbat_for(parasha, year=None):
    """'Haftarat Noah 2026' → (date of that Shabbat, candle-lighting datetime the Friday before), Israel schedule."""
    m = re.search(r"(\d{4})", parasha)
    year = year or (int(m.group(1)) if m else dt.date.today().year)
    cache = os.path.join(HERE, "work", f"hebcal-{year}.json")
    if os.path.exists(cache):
        items = json.load(open(cache))
    else:
        items = [i for i in _get(f"https://www.hebcal.com/hebcal?v=1&cfg=json&s=on&i=on&start={year}-08-01&end={year + 1}-09-30")["items"]
                 if i.get("category") == "parashat"]
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        json.dump(items, open(cache, "w"))
    names = {norm(i["title"]): i for i in items}
    want = norm(parasha)
    hit = names.get(want) or names.get(difflib.get_close_matches(want, list(names), n=1, cutoff=0.6)[0]) if (
        want in names or difflib.get_close_matches(want, list(names), n=1, cutoff=0.6)) else None
    if not hit:
        return None, None
    day = dt.date.fromisoformat(hit["date"])
    fri = day - dt.timedelta(days=1)
    cand = next((i for i in _get(f"https://www.hebcal.com/shabbat?cfg=json&geonameid={JERUSALEM}&M=on&gy={fri.year}&gm={fri.month}&gd={fri.day}")["items"]
                 if i.get("category") == "candles"), None)
    candles = dt.datetime.fromisoformat(cand["date"]) if cand else dt.datetime.combine(fri, dt.time(16, 0), TZ)
    return day, candles


def reel_slots(shabbat, candles, reel_time="19:00", friday_time="10:00", now=None, lead_minutes=45):
    """One slot a day in the week the haftara is read: Sunday to Friday morning (never Friday evening or Shabbat),
    starting no earlier than now."""
    now = now or dt.datetime.now(TZ)
    h, m = map(int, reel_time.split(":"))
    fh, fm = map(int, friday_time.split(":"))
    slots, day = [], max(now.date(), shabbat - dt.timedelta(days=6))  # the Sunday after the previous Shabbat
    while day < shabbat:
        if day.weekday() == 5:  # Saturday
            day += dt.timedelta(days=1)
            continue
        t = dt.datetime.combine(day, dt.time(fh, fm) if day.weekday() == 4 else dt.time(h, m), TZ)
        if t >= now + dt.timedelta(minutes=lead_minutes) and t < candles - dt.timedelta(hours=2):
            slots.append(t)
        day += dt.timedelta(days=1)
    return slots


def week_plan(shabbat, candles, cfg=None):
    """The posting week for a haftara: the full episode on Wednesday, reels around it, at most two before it.
    Returns (full_at, reel_slots) where reel_slots are in the order they're filled: Thu, Fri, Wed (before the episode),
    Tue. So 1 reel → Thu; 2 → Thu, Fri; 3 → Wed, Thu, Fri; 4 → Tue, Wed, Thu, Fri. Nothing on Friday evening or Shabbat."""
    cfg = cfg or {}
    def at(days_before, hhmm):
        h, m = map(int, hhmm.split(":"))
        return dt.datetime.combine(shabbat - dt.timedelta(days=days_before), dt.time(h, m), TZ)
    full_at = at(3, cfg.get("full_time", "19:00"))                         # Wednesday
    order = [at(2, cfg.get("reel_time", "19:00")),                          # Thursday
             at(1, cfg.get("friday_time", "10:00")),                        # Friday morning
             at(3, cfg.get("wed_reel_time", "10:00")),                      # Wednesday, before the episode
             at(4, cfg.get("reel_time", "19:00"))]                          # Tuesday
    return full_at, [t for t in order if t < candles - dt.timedelta(hours=2)]


def chosen_slot(day, kind, cfg=None, now=None, full_day=None):
    """The moment a video goes out on a day picked on /approve: Friday morning on Fridays; a reel on the episode's own day
    goes in the morning, before it; otherwise the evening. Returns (slot, None), or (None, reason) if it can't go out that
    day: Shabbat, or a day already gone. Today with the time already gone goes out now."""
    cfg, now = cfg or {}, now or dt.datetime.now(TZ)
    day = dt.date.fromisoformat(day) if isinstance(day, str) else day
    if day.weekday() == 5:
        return None, "shabbat"
    if day < now.date():
        return None, "passed"
    if day.weekday() == 4:
        hhmm = cfg.get("friday_time", "10:00")
    elif kind == "full":
        hhmm = cfg.get("full_time", "19:00")
    elif day == full_day:
        hhmm = cfg.get("wed_reel_time", "10:00")
    else:
        hhmm = cfg.get("reel_time", "19:00")
    h, m = map(int, hhmm.split(":"))
    return max(dt.datetime.combine(day, dt.time(h, m), TZ), now.replace(second=0, microsecond=0)), None


if __name__ == "__main__":
    import sys
    s, c = shabbat_for(sys.argv[1] if len(sys.argv) > 1 else "Haftarat Noah 2026")
    print("Shabbat", s, "candles", c)
    f, r = week_plan(s, c)
    print("full", f.strftime("%a %d %b %H:%M"), "reels", [t.strftime("%a %d %b %H:%M") for t in r])
