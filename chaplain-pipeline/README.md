# Trading Chaplain Pipeline

Claude writes a 45–60 second video script, ElevenLabs turns it into a voiceover, and the pipeline builds a finished vertical video with stock B-roll and synced captions.

## Setup

1. **Get a Claude API key:** sign in at [platform.claude.com](https://platform.claude.com), add billing under **Settings → Billing**, then create a key under **Settings → API Keys**. Create it inside a workspace so it starts with `sk-ant-api`. Copy it right away; it's only shown once. If your key starts with `sk-ant-usr-`, also set `ANTHROPIC_WORKSPACE_ID` in `.env`.
2. **Get an ElevenLabs API key:** in your ElevenLabs dashboard, open your profile and go to **API Keys**.
3. **Get a free stock footage key** from [Pixabay](https://pixabay.com/api/docs/) (sign up, and your key shows on that page) or [Pexels](https://www.pexels.com/api/). Pexels is tried first when both are set. You can also put your own clips (MP4 or MOV) in a `broll` folder next to `pipeline.py`; they're used when no key is set or a search finds nothing. With none of these, videos get a plain dark background.
4. **Install and configure:**

   ```bash
   cd chaplain-pipeline
   python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -U -r requirements.txt
   cp .env.example .env    # then paste your keys into .env
   ```

`.env` is in `.gitignore`, so your keys never get committed.

## On Windows: double-click instead of typing

- `make_videos.bat` voices every saved script, renders the videos, then opens `output`.
- `write_scripts.bat` writes a script for every topic in `topics.txt`. Drag another topics file (like `topics_batch2.txt`) onto it to use that one instead.
- `update.bat` downloads the latest pipeline files and updates the Python packages. Your `.env`, `topics.txt` and `output` folder aren't touched.

## Run

```bash
python pipeline.py "PILLAR E: Grief that shows up on an ordinary Tuesday"
```

With no topic it uses a default Pillar A topic. Each run writes four files to `output/`:

- `chaplain_daily_xxxxxx.mp4`: the finished 1080x1920 video, ready to post
- `chaplain_daily_xxxxxx_post.txt`: the title, caption and hashtags to paste when you post it (money topics also get a "not financial advice" line)
- `chaplain_daily_xxxxxx.mp3`: the voiceover (hook + script)
- `chaplain_daily_xxxxxx.json`: the script, B-roll search query, caption style, word timings and footage credits

## Write now, voice later

On a network that blocks ElevenLabs (but not Claude), save scripts only, then make all the MP3s later:

```bash
python pipeline.py --script-only "PILLAR D: What shalom really means"
python pipeline.py --script-only --topics-file topics.txt   # one topic per line
python pipeline.py --voice-pending                          # later, on another network
python pipeline.py --video-pending                          # then make the videos
```

`--voice-pending` voices every saved script in `output/` that doesn't have an MP3 yet. `--video-pending` makes a video for every voiced script that doesn't have one yet. Rendering takes a minute or two per video.

## Posting with Postiz

`publish.py` sends each finished video to [Postiz](https://postiz.com) as a **draft** on your YouTube, TikTok, Instagram and Facebook channels. Nothing is published: you open Postiz, watch each draft, edit it if you like, and schedule it yourself.

1. Start a Postiz account and connect your four channels in it. Instagram has to be a Business or Creator account linked to a Facebook Page, and Facebook has to be a Page.
2. In Postiz, go to **Settings → Developers** and copy your API key.
3. Add it to `.env` as `POSTIZ_API_KEY=...`.
4. After you've watched your new videos, double-click `send_to_postiz.bat` (or run `python publish.py`).

Each draft gets a suggested time, one a day at 6:00 PM Central with Sundays off, picking up after the last one sent. Change `POSTIZ_POST_TIME` and `POSTIZ_TIMEZONE` in `.env`, or just change the time in Postiz. A video is only sent once; its `.json` remembers it.

- `python publish.py --list` shows the channels it will use and Postiz's rules for each.
- `python publish.py --dry-run` shows what it would send, without sending anything.
- Set `POSTIZ_CHANNELS` to a comma-separated list of channel names or IDs to use only those.
- Each platform's "made with AI" label is on, because the voice and script are AI-made. Set `POSTIZ_MADE_WITH_AI=no` to turn it off.

## Customizing

- **Captions:** the colour comes from each script's `caption_style` (yellow, gold, red, cream, ...), white by default. Size, position and words per caption are at the top of `video.py`. Set `CAPTION_FONT` in `.env` to a `.ttf` path to change the font.

- **Music:** make a `music` folder next to `pipeline.py` and drop royalty-free tracks in it (MP3, WAV or M4A; the YouTube Audio Library is a good free source). Each video gets one at random, quietly under the voice. Set `MUSIC_VOLUME` in `.env` (default `0.10`) to change how loud it is. Leave the folder out if you'd rather add trending sounds in each app.
- **Persona and rules:** edit `system_prompt.xml`.
- **Voice:** the default is ElevenLabs' "Brian". Set `ELEVENLABS_VOICE_ID` in `.env` to use another voice, such as a clone of your own. ElevenLabs' free plan doesn't include a commercial licence, so use a paid plan (Starter or above) before you monetize.
- **Model:** change `CLAUDE_MODEL` in `pipeline.py`. `claude-sonnet-5-5` costs about half as much and works well for short scripts.
