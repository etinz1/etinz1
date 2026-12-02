"""Sends each finished video to Postiz as a DRAFT on your channels. Nothing is published.

You open Postiz, watch each draft, edit it if you like, and schedule it yourself.

Usage:
    python publish.py             send every finished video that hasn't been sent yet
    python publish.py --list      show the channels Postiz will use, and their posting rules
    python publish.py --dry-run   show what would be sent, without sending anything
"""

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

import captions

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(errors="replace")

BASE_DIR = Path(__file__).parent
OUTPUT_DIR = BASE_DIR / "output"
load_dotenv(BASE_DIR / ".env")

API_URL = os.environ.get("POSTIZ_API_URL", "https://api.postiz.com/public/v1").rstrip("/")
API_KEY = os.environ.get("POSTIZ_API_KEY", "")
# Optional: only use these channels (names or IDs from --list, comma separated).
ONLY_CHANNELS = {c.strip().lower() for c in os.environ.get("POSTIZ_CHANNELS", "").split(",") if c.strip()}
# Each draft gets a suggested time, one per day, Sundays off. Change it in Postiz anytime.
POST_TIME = os.environ.get("POSTIZ_POST_TIME", "18:00")
TIMEZONE = os.environ.get("POSTIZ_TIMEZONE", "America/Chicago")
DAYS_OFF = {6}  # Sunday (Monday is 0)
# The voice and script are AI-made, so each platform's AI label is on unless you change this.
MADE_WITH_AI = os.environ.get("POSTIZ_MADE_WITH_AI", "yes").strip().lower() not in ("no", "false", "0")

SUPPORTED = ("youtube", "tiktok", "instagram", "instagram-standalone", "facebook")


class PostizError(Exception):
    pass


def call(method, path, **kwargs):
    try:
        response = requests.request(method, f"{API_URL}{path}",
                                    headers={"Authorization": API_KEY}, timeout=300, **kwargs)
    except requests.RequestException as e:
        raise PostizError(f"Couldn't reach Postiz: {e}") from e
    if response.status_code == 401:
        raise PostizError("Postiz rejected the API key. Check POSTIZ_API_KEY in .env.")
    if response.status_code == 429:
        raise PostizError("Postiz's hourly limit was hit. Try again in an hour.")
    if not response.ok:
        raise PostizError(f"Postiz error {response.status_code}: {response.text[:300]}")
    return response.json()


def channels():
    """Connected, enabled channels on the four platforms (narrowed by POSTIZ_CHANNELS)."""
    found = []
    for integration in call("GET", "/integrations"):
        if integration.get("disabled") or integration.get("identifier") not in SUPPORTED:
            continue
        if ONLY_CHANNELS and not ONLY_CHANNELS & {integration["id"].lower(), integration.get("name", "").lower()}:
            continue
        found.append(integration)
    return found


def settings_for(identifier, video_data):
    """Each platform's required settings. Drafts never publish until you schedule them."""
    title = captions.title(video_data)
    if identifier == "youtube":
        return {"__type": "youtube", "title": title[:100].ljust(2, "."), "type": "public",
                "selfDeclaredMadeForKids": "no", "made_with_ai": MADE_WITH_AI}
    if identifier == "tiktok":
        # DIRECT_POST means TikTok publishes it when the time you schedule comes.
        # ("UPLOAD" would only drop it in your TikTok inbox to finish by hand.)
        return {"__type": "tiktok", "title": title[:90], "privacy_level": "PUBLIC_TO_EVERYONE",
                "duet": True, "stitch": True, "comment": True, "autoAddMusic": "no",
                "brand_content_toggle": False, "brand_organic_toggle": False,
                "content_posting_method": "DIRECT_POST", "video_made_with_ai": MADE_WITH_AI}
    if identifier in ("instagram", "instagram-standalone"):
        return {"__type": identifier, "post_type": "post", "made_with_ai": MADE_WITH_AI}
    return {"__type": "facebook", "made_with_ai": MADE_WITH_AI}


def unsent_videos():
    found = []
    for metadata_path in sorted(OUTPUT_DIR.glob("*.json")):
        try:
            video_data = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            print(f"⚠️ Skipping {metadata_path.name}: it can't be read. Check it in Notepad.")
            continue
        video_path = OUTPUT_DIR / f"{metadata_path.stem}.mp4"
        if video_data.get("postiz") or not video_path.exists():
            continue
        found.append((metadata_path, video_data, video_path))
    return found


def next_slots(count):
    """Suggested publish times: the day after the last one already used, one a day, Sundays off."""
    zone = ZoneInfo(TIMEZONE)
    used = []
    for metadata_path in OUTPUT_DIR.glob("*.json"):
        try:
            stamp = json.loads(metadata_path.read_text(encoding="utf-8")).get("postiz", {}).get("date")
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            continue
        if stamp:
            used.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(zone).date())
    day = max([date.today()] + used) + timedelta(days=1)
    hour, minute = (int(x) for x in POST_TIME.split(":"))
    slots = []
    while len(slots) < count:
        if day.weekday() not in DAYS_OFF:
            slots.append(datetime.combine(day, time(hour, minute), tzinfo=zone))
        day += timedelta(days=1)
    return slots


def utc_stamp(moment):
    return moment.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def friendly(moment):
    return f"{moment:%a %b} {moment.day}, {moment:%I:%M %p}".replace(" 0", " ")


def draft_body(video_data, media, targets, when):
    return {
        "type": "draft",  # never "schedule" or "now": you schedule it yourself in Postiz
        "date": when,
        "shortLink": False,
        "tags": [],
        "posts": [
            {
                "integration": {"id": target["id"]},
                "value": [{"content": captions.caption(video_data),
                           "image": [{"id": media["id"], "path": media["path"]}]}],
                "settings": settings_for(target["identifier"], video_data),
            }
            for target in targets
        ],
    }


def list_channels():
    targets = channels()
    if not targets:
        print("No YouTube, TikTok, Instagram or Facebook channel is connected in Postiz yet.")
        return False
    for target in targets:
        print(f"✅ {target['identifier']}: {target.get('name')} (id {target['id']})")
        rules = call("GET", f"/integration-settings/{target['id']}").get("output", {}).get("rules")
        if rules:
            print(f"   Postiz's rules for it: {rules}")
    return True


def send(dry_run):
    pending = unsent_videos()
    if not pending:
        print("✅ Nothing to send. Every finished video is already in Postiz.")
        return True

    if dry_run:
        targets = [{"id": f"<{name} id>", "identifier": name, "name": name}
                   for name in ("youtube", "tiktok", "instagram", "facebook")]
    else:
        targets = channels()
        if not targets:
            print("❌ No YouTube, TikTok, Instagram or Facebook channel is connected in Postiz yet.")
            return False
        print("📮 Channels: " + ", ".join(f"{t.get('name')} ({t['identifier']})" for t in targets))

    print(f"📮 Sending {len(pending)} video(s) to Postiz as drafts...\n")
    failed = 0
    for (metadata_path, video_data, video_path), when in zip(pending, next_slots(len(pending))):
        print(f"🎬 {captions.title(video_data)}  (suggested for {friendly(when)})")
        when = utc_stamp(when)
        if dry_run:
            media = {"id": "<uploaded id>", "path": "<uploaded path>"}
            print(json.dumps(draft_body(video_data, media, targets, when), indent=2))
            continue
        try:
            with open(video_path, "rb") as f:
                media = call("POST", "/upload", files={"file": (video_path.name, f, "video/mp4")})
            created = call("POST", "/posts", json=draft_body(video_data, media, targets, when))
        except PostizError as e:
            print(f"❌ {e}\n")
            failed += 1
            continue
        video_data["postiz"] = {"date": when, "media_path": media.get("path"),
                                "post_ids": [p.get("postId") for p in created]}
        metadata_path.write_text(json.dumps(video_data, indent=2), encoding="utf-8")
        print(f"✅ Draft made on {len(created)} channel(s).\n")

    if dry_run:
        print("Dry run: nothing was sent.")
        return True
    print(f"Done: {len(pending) - failed} sent as drafts, {failed} failed.")
    if failed < len(pending):
        print("👉 Open Postiz, watch each draft, then schedule the ones you're happy with.")
    return failed == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Send finished videos to Postiz as drafts")
    parser.add_argument("--list", action="store_true", help="show the channels Postiz will use")
    parser.add_argument("--dry-run", action="store_true", help="show what would be sent, send nothing")
    args = parser.parse_args()

    if not args.dry_run and not API_KEY:
        sys.exit("❌ POSTIZ_API_KEY is missing. Add it to .env (see README.md, Posting with Postiz).")
    try:
        ok = list_channels() if args.list else send(args.dry_run)
    except PostizError as e:
        sys.exit(f"❌ {e}")
    sys.exit(0 if ok else 1)
