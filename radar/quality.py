"""Filters that keep inflated, spammy and non-US/non-English videos out of the report.

Each check returns a short reason when a video should be left out, or None.
Left-out videos are still stored (so the dashboard can show why), they just never get a class.
"""
import re

# scripts that mean the title isn't English (Devanagari, Bengali, Gurmukhi, Gujarati, Tamil, Telugu,
# Kannada, Malayalam, Sinhala, Thai, Arabic, Urdu/Persian, Cyrillic, CJK, Hangul)
NON_LATIN = re.compile(r"[\u0900-\u0DFF\u0E00-\u0E7F\u0600-\u06FF\u0400-\u04FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]")
ADULT = re.compile(r"\b(topless|nude|naked|nsfw|onlyfans|thirst ?trap|bikini glitch)\b", re.I)
SPAM_WORDS = re.compile(r"\b(edit|status|whatsapp|attitude|sigma|trending)\b", re.I)


def check(v, channel_country, cfg):
    q = cfg.get("quality", {})
    title = v["title"] or ""
    views = v["views"] or 0

    # --- where it's from ---
    allowed = [c.upper() for c in cfg.get("allowed_countries", [])]
    if allowed:
        if channel_country:
            if channel_country.upper() not in allowed:
                return f"channel based in {channel_country}"
        elif not cfg.get("allow_unknown_country", False):
            return "channel hasn't set a country"
    lang = (v.get("audio_lang") or v.get("lang") or "").lower()
    if lang and not lang.startswith("en") and lang not in ("zxx", "und"):
        return f"language '{lang}'"
    if NON_LATIN.search(title):
        return "non-English title"

    # --- signs of bought views ---
    big = views >= q.get("min_views_to_check", 30000)
    if big and v["likes"] is None:
        return "likes hidden on a high-view video"
    if big and v["likes"] is not None and v["likes"] / views < q.get("min_like_ratio", 0.008):
        return f"only {v['likes'] / views * 100:.2f}% likes for {views:,} views"
    if views >= 200000 and (v["comments"] or 0) / views < q.get("min_comment_ratio", 0.00005):
        return "almost no comments for its views"

    # --- not usable for the channel ---
    if ADULT.search(title):
        return "adult clickbait"

    # --- spam-style titles ---
    if title.count("#") >= q.get("max_hashtags", 6):
        return "hashtag-stuffed title"
    if q.get("skip_edits", True) and SPAM_WORDS.search(title):
        return "edit/status-style video"
    return None
