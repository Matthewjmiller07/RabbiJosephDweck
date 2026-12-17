"""Ping Matthew: a Mac notification, plus a phone push via ntfy (the ntfy topic lives in secrets.json or $RJD_NTFY_TOPIC, kept out of git)."""
import json, os, subprocess, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def ping(title, msg, url=None):
    subprocess.run(["osascript", "-e", f'display notification {json.dumps(msg)} with title {json.dumps("RJD · " + title)} sound name "Glass"'],
                   capture_output=True)
    sp = os.path.join(HERE, "secrets.json")
    topic = os.environ.get("RJD_NTFY_TOPIC") or (json.load(open(sp)).get("ntfy_topic") if os.path.exists(sp) else None)
    if not topic:
        return
    h = {"Title": ("RJD · " + title).encode("utf-8").decode("latin-1", "ignore"), "Tags": "movie_camera"}
    if url:
        h["Click"] = url
    try:
        urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{topic}", data=msg.encode(), headers=h), timeout=20)
    except Exception:
        pass


if __name__ == "__main__":
    ping(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
