"""Daily Trading Chaplain pipeline: Claude writes the script, ElevenLabs voices it.

Usage:
    python pipeline.py "PILLAR A: The spiritual root of revenge trading"
    python pipeline.py --script-only "PILLAR E: Grief on an ordinary Tuesday"
    python pipeline.py --script-only --topics-file topics.txt
    python pipeline.py --voice-pending
    python pipeline.py --video-pending
"""

import argparse
import base64
import json
import os
import sys
import uuid
from pathlib import Path
from typing import List

import anthropic
from dotenv import load_dotenv
from elevenlabs import VoiceSettings
from elevenlabs.client import ElevenLabs
from pydantic import BaseModel

# Windows can't print emoji when output goes to a file or another program.
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(errors="replace")

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

for key in ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
    if not os.environ.get(key):
        sys.exit(f"❌ {key} is missing. Copy .env.example to .env and add your key.")

# Reads ANTHROPIC_API_KEY from the environment. Keys not scoped to a workspace
# (sk-ant-usr-...) must also name a workspace via ANTHROPIC_WORKSPACE_ID.
workspace_id = os.environ.get("ANTHROPIC_WORKSPACE_ID")
claude_client = anthropic.Anthropic(
    default_headers={"anthropic-workspace-id": workspace_id} if workspace_id else None
)
elevenlabs_client = ElevenLabs(api_key=os.environ["ELEVENLABS_API_KEY"])

CLAUDE_MODEL = "claude-opus-5-5"
# "Brian" (deep, warm narrator). Set ELEVENLABS_VOICE_ID in .env to use another
# voice, such as a clone of your own from your ElevenLabs dashboard.
VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "nPczCjzI2devNBz1zQrb")
OUTPUT_DIR = BASE_DIR / "output"
MAX_WORDS = 120
DEFAULT_TOPIC = "PILLAR A: The spiritual root of revenge trading and moving your stop loss."

# Money topics get this line under the caption, so no one takes a Short as advice.
DISCLAIMER = "Not financial advice. Faith and education, not a trade signal."
DISCLAIMER_PILLARS = ("PILLAR A", "PILLAR B", "PILLAR C")

system_prompt = (BASE_DIR / "system_prompt.xml").read_text(encoding="utf-8")


class VideoScript(BaseModel):
    pillar_used: str
    hook: str
    script: str
    visual_theme: str
    caption_style: str
    title: str
    caption: str
    hashtags: List[str]


def generate_daily_script(topic):
    """Uses Claude to generate the video script and metadata."""
    print(f"🧠 Generating Trading Chaplain script for: {topic}...\n")

    try:
        response = claude_client.messages.parse(
            model=CLAUDE_MODEL,
            max_tokens=16000,  # room for thinking + the JSON
            system=system_prompt,
            messages=[
                {"role": "user", "content": f"Write today's script. The topic is: {topic}"}
            ],
            output_format=VideoScript,  # guarantees schema-valid JSON
        )
    except anthropic.AuthenticationError:
        print("❌ Claude rejected the API key. Check ANTHROPIC_API_KEY in .env.")
        return None
    except anthropic.RateLimitError:
        print("❌ Claude rate limit hit. Try again in a minute.")
        return None
    except anthropic.APIStatusError as e:
        print(f"❌ Claude API error {e.status_code}: {e.message}")
        return None
    except anthropic.APIConnectionError:
        print("❌ Could not reach the Claude API.")
        return None

    if response.stop_reason == "refusal":
        print("❌ Claude declined this topic. Try rephrasing it.")
        return None
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        print("❌ Claude's output was cut off. Raise max_tokens.")
        return None

    script_data = response.parsed_output.model_dump()
    word_count = len(f"{script_data['hook']} {script_data['script']}".split())

    print("✅ Script Generated Successfully!")
    print(f"Hook: {script_data['hook']}")
    print(f"Spoken words: {word_count}")
    if word_count > MAX_WORDS:
        print(f"⚠️ Over the {MAX_WORDS}-word limit. Video may run past 60 seconds.")

    return script_data


def generate_voiceover(text, save_path):
    """Uses ElevenLabs to generate an MP3 from the script.

    Returns (path, word timings for captions), or (None, None) on failure.
    """
    from video import words_from_alignment

    print("🎙️ Sending script to ElevenLabs...")

    try:
        response = elevenlabs_client.text_to_speech.convert_with_timestamps(
            voice_id=VOICE_ID,
            output_format="mp3_44100_128",
            text=text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(
                stability=0.5,        # lower = more emotive/pastoral delivery
                similarity_boost=0.75,
            ),
        )
        with open(save_path, "wb") as f:
            f.write(base64.b64decode(response.audio_base_64))
        words = words_from_alignment(response.alignment) if response.alignment else None

        print(f"✅ Voiceover saved to: {save_path}\n")
        return save_path, words

    except Exception as e:
        print(f"❌ ElevenLabs Error: {e}")
        Path(save_path).unlink(missing_ok=True)  # don't leave a half-written MP3
        return None, None


def post_text(video_data):
    """The title, caption and hashtags to paste when posting the video."""
    caption = video_data.get("caption") or video_data["hook"]
    tags = [t if t.startswith("#") else f"#{t}"
            for t in (tag.strip().replace(" ", "") for tag in video_data.get("hashtags", []))
            if t]
    lines = [
        "TITLE (YouTube Shorts):",
        video_data.get("title") or video_data["hook"],
        "",
        "CAPTION (Instagram, TikTok, Facebook, YouTube description):",
        caption,
    ]
    if video_data.get("pillar_used", "").upper().startswith(DISCLAIMER_PILLARS):
        lines += ["", DISCLAIMER]
    if tags:
        lines += ["", " ".join(tags)]
    return "\n".join(lines) + "\n"


def save_metadata(video_data, run_id):
    metadata_path = OUTPUT_DIR / f"{run_id}.json"
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(video_data, f, indent=2)
    post_path = OUTPUT_DIR / f"{run_id}_post.txt"
    post_path.write_text(post_text(video_data), encoding="utf-8")
    print(f"📝 Script saved to: {metadata_path}")
    print(f"📝 Post text saved to: {post_path}")


def voice_and_save(video_data, run_id):
    # Hook is the spoken opener, so it leads the voiceover.
    spoken_text = f"{video_data['hook']} {video_data['script']}"
    audio_file, words = generate_voiceover(spoken_text, OUTPUT_DIR / f"{run_id}.mp3")
    video_data["audio_file"] = str(audio_file) if audio_file else None
    if words:
        video_data["words"] = words
    save_metadata(video_data, run_id)
    return audio_file


def make_and_save_video(video_data, run_id):
    if not os.environ.get("PEXELS_API_KEY"):
        print("⏭️ Skipping video: add PEXELS_API_KEY to .env to make videos.")
        return None
    from video import make_video

    audio_path = OUTPUT_DIR / f"{run_id}.mp3"
    video_path = OUTPUT_DIR / f"{run_id}.mp4"
    try:
        video_data["broll_credits"] = make_video(video_data, audio_path, video_path)
    except Exception as e:
        print(f"❌ Video Error: {e}")
        video_path.unlink(missing_ok=True)  # don't leave a half-rendered MP4
        return None

    print(f"✅ Video saved to: {video_path}")
    video_data["video_file"] = str(video_path)
    save_metadata(video_data, run_id)
    return video_path


def load_saved(needs_missing, needs_present=None):
    """Saved scripts missing `needs_missing` (and, if given, having `needs_present`)."""
    found = []
    for metadata_path in sorted(OUTPUT_DIR.glob("*.json")):
        try:
            with open(metadata_path, encoding="utf-8") as f:
                video_data = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            # Usually a stray quote mark after editing the script by hand.
            print(f"⚠️ Skipping {metadata_path.name}: it can't be read ({e}). Check it in Notepad.")
            continue
        if video_data.get(needs_missing):
            continue
        if needs_present and not (OUTPUT_DIR / f"{metadata_path.stem}.mp3").exists():
            continue
        found.append((metadata_path.stem, video_data))
    return found


def video_pending():
    """Makes a video for every voiced script that doesn't have one yet."""
    pending = load_saved("video_file", needs_present="audio_file")
    unvoiced = len(load_saved("audio_file"))
    if unvoiced:
        print(f"ℹ️ {unvoiced} script(s) have no voiceover yet. Run --voice-pending first.\n")
    if not pending:
        print("✅ Nothing to render. Every voiced script already has a video.")
        return True

    print(f"🎬 Making {len(pending)} video(s)...\n")
    failed = 0
    for run_id, video_data in pending:
        print(f"Hook: {video_data['hook']}")
        if not make_and_save_video(video_data, run_id):
            failed += 1
        print()
    print(f"Done: {len(pending) - failed} made, {failed} failed.")
    return failed == 0


def voice_pending():
    """Voices every saved script that doesn't have an MP3 yet."""
    pending = load_saved("audio_file")

    if not pending:
        print("✅ Nothing to voice. Every saved script already has an MP3.")
        return True

    print(f"🎙️ Voicing {len(pending)} saved script(s)...\n")
    failed = 0
    for run_id, video_data in pending:
        print(f"Hook: {video_data['hook']}")
        if not voice_and_save(video_data, run_id):
            failed += 1
    print(f"Done: {len(pending) - failed} voiced, {failed} failed.")
    return failed == 0


def read_topics(topics_file):
    # utf-8-sig skips the byte-order mark Notepad sometimes adds.
    with open(topics_file, encoding="utf-8-sig") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Trading Chaplain script + voiceover pipeline")
    parser.add_argument("topic", nargs="*", help="today's topic (defaults to a Pillar A topic)")
    parser.add_argument("--script-only", action="store_true",
                        help="write scripts now, voice them later with --voice-pending")
    parser.add_argument("--topics-file", help="text file with one topic per line")
    parser.add_argument("--voice-pending", action="store_true",
                        help="make MP3s for saved scripts that don't have one yet")
    parser.add_argument("--video-pending", action="store_true",
                        help="make MP4s for voiced scripts that don't have one yet")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(exist_ok=True)

    if args.voice_pending:
        sys.exit(0 if voice_pending() else 1)
    if args.video_pending:
        sys.exit(0 if video_pending() else 1)

    if args.topics_file:
        topics = read_topics(args.topics_file)
    else:
        topics = [" ".join(args.topic) or DEFAULT_TOPIC]

    failed = 0
    for topic in topics:
        video_data = generate_daily_script(topic)
        if not video_data:
            failed += 1
            continue

        run_id = f"chaplain_daily_{uuid.uuid4().hex[:6]}"
        video_data["topic"] = topic
        if args.script_only:
            video_data["audio_file"] = None
            save_metadata(video_data, run_id)
        elif voice_and_save(video_data, run_id):
            make_and_save_video(video_data, run_id)
        print()

    if args.script_only and failed < len(topics):
        print("🏠 Scripts saved. At home, run: python pipeline.py --voice-pending")
    sys.exit(1 if failed else 0)
