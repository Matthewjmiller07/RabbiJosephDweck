#!/usr/bin/env python3
"""Put an episode with alternative versions on /approve: uploads the media and writes src/data/approvals.json.
It does not commit: look at the page first (npm run dev), then commit and push.

    python3 publish_versions.py <video>

Reads work/<slug>/picks.json, description.json (with "texts" per full version) and publish.json:
  {"reader": {...}, "thumbs": [{key,label,note,suffix}], "thumb_note": "…"}
Every file that hasn't changed since the last run keeps its URL and isn't uploaded again (work/<slug>/uploads.json).
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import produce  # noqa: E402
from produce import SITE, clean_words, duration, log, pick_span, poster  # noqa: E402

FULLS = [("epic", "Epic cut", "Opens cold on his strongest lines, then source verses, art and chapter titles on screen, and closer framing at key moments.", "-full-epic"),
         ("classic", "Classic cut", "The usual series look: opening cards, the class straight through, closing card.", "-full")]
REELS = [("expanded", "Expanded look", "The room continues above and below him (Descript AI), with the parasha name large at the top.", "-expanded"),
         ("classic", "Classic look", "Navy background, with captions above him.", "")]


def main():
    src = os.path.abspath(sys.argv[1])
    parasha, title = produce.parse_name(src)
    slug = produce.slugify(f"{parasha} {title}")
    work, out = os.path.join(produce.WORK_ROOT, slug), os.path.join(produce.OUT_ROOT, f"{parasha} - {title}")
    cfg, desc = (json.load(open(os.path.join(work, f))) for f in ("publish.json", "description.json"))
    words, base, iid = json.load(open(os.path.join(work, "words.json"))), f"reels/haftara/{slug}", f"haftara:{slug}:"
    cache_path = os.path.join(work, "uploads.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}

    def up(path, key, ctype=None):
        """ctype None = a video (MP4, or HLS when it's large). Returns (url, hls)."""
        stamp = f"{key}|{os.path.getsize(path)}|{int(os.path.getmtime(path))}"
        if stamp not in cache:
            log("upload", key)
            cache[stamp] = list(produce.upload_video(path, key, work)) if ctype is None else [produce.upload(path, key, ctype), False]
            json.dump(cache, open(cache_path, "w"), indent=1)
        return cache[stamp]

    def still(video, at, name):
        p = os.path.join(work, name + ".jpg")
        if not os.path.exists(p) or os.path.getmtime(p) < os.path.getmtime(video):
            poster(video, at, p)
        return up(p, f"{base}/{name}.jpg", "image/jpeg")[0]

    items, vs = [], []
    for key, label, note, sfx in FULLS:
        review = os.path.join(out, f"{slug}{sfx}-review-720p.mp4")
        url, hls = up(review, f"{base}/{os.path.basename(review)[len(slug) + 1:-4]}")
        vs.append({"key": key, "label": label, "note": note, "url": url, "hls": hls, "duration": round(duration(review)),
                   "poster": still(review, cfg.get("poster_at", {}).get(key, 3.6), f"full-poster-{key}"), "file": f"{slug}{sfx}-1080p.mp4"})
    items.append({"id": iid + "full", "kind": "full", "title": f"{parasha}: {title}", "url": vs[0]["url"], "hls": vs[0]["hls"],
                  "poster": vs[0]["poster"], "duration": vs[0]["duration"], "master": vs[0]["file"], "versions": vs})
    items.append({"id": iid + "description", "kind": "description", "title": desc["title"], "text": desc["texts"][vs[0]["key"]],
                  "chapters": desc["chapters"], "texts": desc["texts"]})
    r = dict(cfg["reader"])
    pdf = r.pop("pdf")
    items.append({"id": iid + "reader", "kind": "reader", "url": up(os.path.join(out, pdf), f"{base}/parasha-reader-en.pdf", "application/pdf")[0], **r})
    ts = []
    for t in cfg["thumbs"]:
        f = f"{slug}-thumbnail{t['suffix']}.jpg"
        ts.append({"key": t["key"], "label": t["label"], "note": t["note"], "file": f,
                   "url": up(os.path.join(out, f), f"{base}/thumbnail{t['suffix']}.jpg", "image/jpeg")[0]})
    short = re.sub(r"\s*\d{4}\s*$", "", parasha)
    items.append({"id": iid + "thumbnail", "kind": "thumb", "title": f"{short}: {title}", "url": ts[0]["url"], "size": "2688×1520",
                  "note": cfg["thumb_note"], "versions": ts})
    for p in json.load(open(os.path.join(work, "picks.json"))):
        a, b, inside = pick_span(words, p)
        vs = []
        for key, label, note, sfx in REELS:
            f = os.path.join(out, f"{slug}-reel-{p['id']}{sfx}-nomusic.mp4")
            k = f"{base}/reel-{p['id']}{sfx}-nomusic"
            vs.append({"key": key, "label": label, "note": note, "url": up(f, k + ".mp4", "video/mp4")[0],
                       "pre_url": up(f[:-4] + "-pre.mp4", k + "-pre.mp4", "video/mp4")[0],
                       "poster": still(f, 1.0, f"reel-{p['id']}{sfx}"), "duration": round(duration(f)), "file": os.path.basename(f)})
        v = vs[0]
        items.append({"id": iid + p["id"], "kind": "reel", "title": " ".join(p["hook"]), "hook": p["hook"], "url": v["url"], "pre_url": v["pre_url"],
                      "nomusic_url": v["url"], "nomusic_pre_url": v["pre_url"], "poster": v["poster"], "duration": v["duration"],
                      "start": round(a, 2), "end": round(b, 2), "text": " ".join(w["t"] for w in clean_words(inside, p.get("fixes", []))),
                      "why": p["why"], **({"credit": p["credit"]} if p.get("credit") else {}), "versions": vs})
    path = os.path.join(SITE, "src", "data", "approvals.json")
    data = [e for e in json.load(open(path)) if e["slug"] != slug]
    data.insert(0, {"slug": slug, "parasha": parasha, "title": title, "items": items})
    json.dump(data, open(path, "w"), indent=1, ensure_ascii=False)
    log("wrote", path, f"({len(items)} items)")


if __name__ == "__main__":
    main()
