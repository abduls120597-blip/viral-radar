"""Find topics that repeat across channels, and judge which are crowded or still open."""
import re
from collections import defaultdict

STOP = set("""a an the and or of to in on for with is it this that i you we my your our me us at by from as be are
was were what when how why who which if not no but so just only all any can do does did has have had will would
should could its it's im i'm ever never new best top most more very really game games gaming gameplay video videos
gta gta6 gta5 gta4 vi v 6 5 4 grand theft auto rockstar shorts short part ep episode vs official trailer full first
every one two get got make made use used out up down into over about after before than then there their they them
he she his her him time day days today now actually literally insane crazy omg secret secrets happens happened
try tried trying test tested testing nobody noticed missed still works found find upload uploads older""".split())


def words(title):
    t = re.sub(r"#\w+", " ", title.lower())
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    return [w.strip("'") for w in t.split() if len(w.strip("'")) > 2 and w.strip("'") not in STOP]


def terms(title):
    w = words(title)
    out = set(w)
    out |= {f"{a} {b}" for a, b in zip(w, w[1:])}
    return out


def analyse(rows):
    """rows: list of dicts with title, channel_id, score, age_h, scan_presence (count of recent sightings).

    Returns list of topic dicts sorted by interest."""
    by = defaultdict(lambda: {"channels": set(), "scores": [], "videos": 0, "fresh_channels": set()})
    for r in rows:
        for t in terms(r["title"]):
            d = by[t]
            d["channels"].add(r["channel_id"])
            d["scores"].append(r["score"] or 0)
            d["videos"] += 1
            if r["age_h"] <= 48:
                d["fresh_channels"].add(r["channel_id"])
    topics = []
    for t, d in by.items():
        n = len(d["channels"])
        if n < 2:
            continue
        avg = sum(d["scores"]) / len(d["scores"])
        if n >= 8:
            status = "SATURATED"
            note = f"{n} channels already covering it"
        elif n >= 3:
            status = "SPREADING"
            note = f"picked up by {n} channels, {len(d['fresh_channels'])} in the last 48h"
        else:
            status = "UNEXPLORED" if avg >= 55 else None
            note = f"only {n} channels so far, but averaging a {avg:.0f} score"
        if not status:
            continue
        topics.append({"topic": t, "channels": n, "videos": d["videos"], "avg_score": round(avg, 1),
                       "status": status, "note": note})
    # prefer two-word topics and drop single words already covered by a stronger phrase
    topics.sort(key=lambda x: (-(" " in x["topic"]), -x["avg_score"]))
    seen_words, final = set(), []
    for t in topics:
        if " " not in t["topic"] and t["topic"] in seen_words:
            continue
        final.append(t)
        seen_words |= set(t["topic"].split())
    order = {"UNEXPLORED": 0, "SPREADING": 1, "SATURATED": 2}
    final.sort(key=lambda x: (order[x["status"]], -x["avg_score"]))
    return final[:30]
