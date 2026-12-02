"""The words that go with each video when it's posted: title, caption, disclaimer, hashtags."""

# Money topics get this line under the caption, so no one takes a Short as advice.
DISCLAIMER = "Not financial advice. Faith and education, not a trade signal."
DISCLAIMER_PILLARS = ("PILLAR A", "PILLAR B", "PILLAR C")


def title(video_data):
    return (video_data.get("title") or video_data["hook"]).strip()


def hashtags(video_data):
    tags = (tag.strip().replace(" ", "") for tag in video_data.get("hashtags", []))
    return [t if t.startswith("#") else f"#{t}" for t in tags if t]


def caption(video_data):
    """Caption, disclaimer (money topics only) and hashtags, as one post text."""
    parts = [(video_data.get("caption") or video_data["hook"]).strip()]
    if video_data.get("pillar_used", "").upper().startswith(DISCLAIMER_PILLARS):
        parts.append(DISCLAIMER)
    tags = hashtags(video_data)
    if tags:
        parts.append(" ".join(tags))
    return "\n\n".join(parts)


def post_text(video_data):
    """The text file saved next to each video, for copying by hand."""
    return (
        "TITLE (YouTube Shorts):\n"
        f"{title(video_data)}\n\n"
        "CAPTION (Instagram, TikTok, Facebook, YouTube description):\n"
        f"{caption(video_data)}\n"
    )
