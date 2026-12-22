"""Turn trending videos into GTA 6 Short ideas.

With ANTHROPIC_API_KEY set, Claude writes a tailored idea for each video from its
title, description, tags and numbers (it reads the metadata; it does not watch
the video). Without a key, a rule-based template is used and clearly labelled.
"""
import json
import os
import re
import urllib.request

MODEL = os.environ.get("RADAR_MODEL", "claude-haiku-5-5")

PROMPT = """You help a YouTube Shorts creator who runs the GTA 6 channel "{channel}".
Below are videos that the trend radar flagged this scan, with their numbers.
You only have each video's title, description and tags; you have NOT watched them,
so describe what is happening as "From the title and description, ..." and never invent details.

For EACH video return an object with these keys:
"id", "happening", "why_viewers_care", "viral_factor", "gta6_fit" (one of "Yes", "Adapt", "No" plus a short reason),
"our_version", "title", "hook" (the first sentence spoken, under 15 words), "structure" (array of 3-6 short beats, with rough seconds).
Our version must be original: copy the format or idea, never the other creator's footage, name or exact title.
Keep every field short and concrete. Reply with a JSON array only.

VIDEOS:
{videos}"""


def _brief(r):
    m = r["m"]
    return {"id": r["id"], "title": r["title"], "channel": r["channel"], "group": r["grp"],
            "format": "Short" if r["is_short"] else "long-form",
            "description": (r.get("description") or "")[:400], "tags": r.get("tags", [])[:10],
            "views": r["views"], "views_per_hour": round(m["vph_recent"] or m["vph_lifetime"]),
            "class": r["cls"], "why_flagged": r["reason"]}


def claude_ideas(rows, channel, key):
    body = {"model": MODEL, "max_tokens": 6000,
            "messages": [{"role": "user", "content": PROMPT.format(
                channel=channel, videos=json.dumps([_brief(r) for r in rows], ensure_ascii=False, indent=1))}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.loads(r.read().decode())
    text = "".join(b.get("text", "") for b in out.get("content", []))
    text = text[text.find("["): text.rfind("]") + 1]
    return {i["id"]: dict(i, source="Claude") for i in json.loads(text)}


FORMATS = [
    (r"\bvs\b|compar|then and now|evolution", "Side-by-side comparison",
     "GTA 6 vs GTA 5: {x}", "Same test, two games. Watch the difference.",
     ["0-2s: split screen, both games labelled", "2-20s: 3-4 quick rounds of the same test",
      "20-25s: running score on screen", "Last 2s: the round GTA 5 wins, to start arguments"]),
    (r"what happens|if you|experiment|test", "\"What happens if\" experiment",
     "What happens if you {x} in GTA 6?", "I tried something stupid in GTA 6...",
     ["0-2s: state the experiment", "2-15s: attempts that go wrong", "15-25s: it finally works",
      "25-30s: the surprise reaction, end on a question"]),
    (r"secret|hidden|easter egg|rare|only way|can't buy|exclusive", "Hidden secret / rare item",
     "The only way to get {x} in GTA 6", "Most players will never find this in GTA 6.",
     ["0-2s: show the payoff first", "2-12s: where it is", "12-22s: step-by-step how", "22-27s: why it matters, quick CTA"]),
    (r"npc|reaction|react|pedestrian|cops|police", "NPC reaction test",
     "Rockstar actually programmed this?! ({x})", "I didn't think NPCs would notice this...",
     ["0-2s: the setup", "2-10s: nothing happens", "10-22s: NPCs start reacting", "22-27s: best reaction, ask for next test"]),
    (r"meme|years|since|history|kept", "Callback / history story",
     "Rockstar kept {x} alive for years", "Rockstar has been hiding this joke for years.",
     ["0-2s: payoff line", "2-12s: where it started (older game)", "12-22s: how it came back",
      "22-30s: the GTA 6 version, cut mid-sentence so it loops"]),
]


def template_idea(r):
    t = (r["title"] or "").lower()
    x = re.sub(r"\s*[#|(\[].*$", "", r["title"] or "this").strip()[:45]
    for pat, name, title, hook, beats in FORMATS:
        if re.search(pat, t):
            break
    else:
        name, title, hook, beats = ("Trend remix", "I tried the viral \"{x}\" idea in GTA 6",
                                    "Everyone's doing this, so I tried it in GTA 6.",
                                    ["0-2s: hook with the result", "2-20s: the attempt", "20-27s: payoff", "Last 2s: ask what to try next"])
    fit = "Yes, already GTA 6" if r["grp"] == "gta6" else "Adapt: borrow the format, not the footage"
    return {"id": r["id"], "happening": f"From the title: \"{r['title']}\" (video not watched; add an Anthropic key for a proper read).",
            "why_viewers_care": r["reason"], "viral_factor": f"Format: {name}.", "gta6_fit": fit,
            "our_version": f"A {name.lower()} Short built around the same idea, with original GTA 6 footage.",
            "title": title.format(x=x), "hook": hook, "structure": beats, "source": "template"}


def make(rows, channel, log=print):
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    out = {}
    if key and rows:
        try:
            out = claude_ideas(rows, channel, key)
        except Exception as e:
            log(f"Claude ideas failed, falling back to templates: {e}")
    for r in rows:
        if r["id"] not in out:
            out[r["id"]] = template_idea(r)
    return out
