"""Reels that go out before the full episode (Tuesday / Wednesday morning) end on a card saying the full class is
coming out this Wednesday (large "coming soon" headline, tiles as follow links) instead of "Watch the full class". Only the end card's picture changes; the reel and its audio stay.
  python3 prerelease.py <reel.mp4>   → <reel>-pre.mp4
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402

CTA = "Follow now so you don't miss it"


def card(day="Wednesday"):
    path = os.path.join(HERE, "work", "card-reel-end-pre.mp4" if day == "Wednesday" else f"card-reel-end-pre-{day.lower()}.mp4")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        brand.render(brand.ReelEndCard(cta=CTA, coming=("The full Parasha class", f"is out this {day}")), path, brand.REEL_W, brand.REEL_H)
    return path


def duration(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                                capture_output=True, text=True).stdout)


def pre_version(reel, day="Wednesday"):
    """day: the weekday the full episode comes out, which the end card names (it moves when the episode's date is moved)."""
    out = reel[:-4] + ("-pre.mp4" if day == "Wednesday" else f"-pre-{day.lower()}.mp4")
    c = card(day)
    if os.path.exists(out) and os.path.getmtime(out) >= max(os.path.getmtime(reel), os.path.getmtime(c)):
        return out
    t0 = duration(reel) - brand.ReelEndCard.dur  # where the end card starts (it fades in over 0.5s)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", reel, "-i", c, "-filter_complex",
                    f"[1:v]format=yuva420p,fade=in:st=0:d=0.5:alpha=1,setpts=PTS+{t0:.3f}/TB[c];"
                    "[0:v][c]overlay=eof_action=pass,format=yuv420p[v]",
                    "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "copy",
                    "-movflags", "+faststart", out], check=True)
    return out


if __name__ == "__main__":
    print(pre_version(sys.argv[1]))
