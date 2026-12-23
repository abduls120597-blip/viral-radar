"""End-to-end test against a simulated YouTube: three scans six hours apart.
Run: python tests/test_simulated.py   (no API keys needed, writes to a temp copy)"""
import os
import random
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

TITLES = [
    ("GTA 6 NPCs react to a prisoner walking around Vice City", "gta6", 40, 3_000, 9_000),
    ("I found the ONLY glasses you can't buy in GTA 6", "gta6", 35, 8_000, 2_500),
    ("GTA 6 vs GTA 5 physics comparison", "gta6", 26, 120_000, 4_000),
    ("Rockstar kept this meme alive for 18 years (GTA 6)", "gta6", 62, 450_000, 3_000),
    ("GTA 6 Bigfoot easter egg location", "gta6", 600, 900_000, 1_200),
    ("What happens if you call the cops on yourself in GTA 6", "gta6", 45, 2_000, 6_500),
    ("GTA 6 hidden mechanic nobody noticed", "gta6", 50, 60_000, 700),
    ("GTA 6 rare car location secret", "gta6", 480, 1_500_000, 900),
    ("GTA 6 Lucia vs Jason who is better", "gta6", 1300, 3_000_000, 300),
    ("GTA 6 vice city portal easter egg", "gta6", 58, 15_000, 3_800),
    ("Red Dead Redemption 2 secret you missed", "gaming", 55, 30_000, 1_800),
    ("Game physics comparison: Zelda vs Elden Ring", "gaming", 30, 90_000, 2_600),
    ("What happens if you never stop running in Skyrim", "gaming", 40, 6_000, 2_200),
    ("Minecraft easter egg in the new update", "gaming", 59, 5_000_000, 5_000),
    ("I tested every boat in a survival game", "gaming", 900, 40_000, 400),
    ("Chef tries cooking with a vending machine", "general", 50, 700_000, 25_000),
    ("Then vs now: 20 years of phone cameras", "general", 45, 200_000, 11_000),
] + [(f"GTA 6 gameplay part {i}", "gta6", 1500, 250_000, 120) for i in range(1, 9)]


class World:
    def __init__(self, seed=1):
        random.seed(seed)
        self.t0 = datetime(2026, 12, 22, 0, 7, tzinfo=timezone.utc)
        self.now = self.t0
        self.v = {}
        for i, (title, grp, dur, subs, vph) in enumerate(TITLES):
            vid = f"vid{i:03d}AAAA"
            ch = f"UC{i:03d}"
            age = random.uniform(3, 60) if "part" not in title else random.uniform(40, 70)
            self.v[vid] = dict(title=title, grp=grp, dur=dur, ch=ch, subs=subs, base_vph=vph,
                               published=self.t0 - timedelta(hours=age), views=int(vph * age))
        # one old video that suddenly comes back
        self.v["oldCOMEBACK1"] = dict(title="GTA 5 heist glitch still works in 2026", grp="gaming", dur=40, ch="UC900",
                                      subs=50_000, base_vph=5, published=self.t0 - timedelta(days=200), views=90_000)
        self.boost = {"vid000AAAA": 2.2, "vid005AAAA": 1.8, "oldCOMEBACK1": 600}

    def step(self, hours):
        self.now += timedelta(hours=hours)
        for vid, d in self.v.items():
            mult = self.boost.get(vid, random.uniform(0.4, 1.0))
            d["base_vph"] *= mult
            d["views"] += int(d["base_vph"] * hours)

    def item(self, vid):
        d = self.v[vid]
        return {"id": vid, "snippet": {"title": d["title"], "channelId": d["ch"], "channelTitle": "Chan " + d["ch"],
                                       "publishedAt": d["published"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                                       "description": "Simulated video", "tags": []},
                "statistics": {"viewCount": str(d["views"]), "likeCount": str(int(d["views"] * 0.05)),
                               "commentCount": str(int(d["views"] * 0.003))},
                "contentDetails": {"duration": f"PT{d['dur'] // 60}M{d['dur'] % 60}S"}}

    def transport(self, endpoint, p):
        if endpoint == "search":
            q = p["q"].lower().split()
            hits = [vid for vid, d in self.v.items() if all(w in d["title"].lower() for w in q[:2])
                    and d["published"] >= datetime.strptime(p["publishedAfter"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)]
            return {"items": [{"id": {"videoId": v}} for v in hits[:25]]}
        if endpoint == "videos" and p.get("chart"):
            vids = [v for v, d in self.v.items() if d["grp"] != "gta6" and d["views"] > 100_000]
            return {"items": [self.item(v) for v in vids]}
        if endpoint == "videos":
            return {"items": [self.item(v) for v in p["id"].split(",") if v in self.v or v.startswith("UP")] if True else []}
        if endpoint == "channels":
            out = []
            for c in p["id"].split(","):
                subs = next((d["subs"] for d in self.v.values() if d["ch"] == c), 1000)
                out.append({"id": c, "snippet": {"title": "Chan " + c, "country": "IN" if c == "UC015" else "US"},
                            "statistics": {"subscriberCount": str(subs), "hiddenSubscriberCount": c == "UC006"},
                            "contentDetails": {"relatedPlaylists": {"uploads": "UU" + c}}})
            return {"items": out}
        if endpoint == "playlistItems":
            ch = p["playlistId"][2:]
            # fake back catalogue for this channel: normal videos with modest views
            subs = next((d["subs"] for d in self.v.values() if d["ch"] == ch), 1000)
            for k in range(8):
                vid = f"UP{ch}{k}"
                self.v.setdefault(vid, dict(title="older upload", grp="gaming", dur=50, ch=ch, subs=subs, base_vph=0,
                                            published=self.now - timedelta(days=5 + k * 3),
                                            views=int(max(subs * random.uniform(0.05, 0.3), 300))))
            return {"items": [{"contentDetails": {"videoId": f"UP{ch}{k}"}} for k in range(8)]}
        raise ValueError(endpoint)


def main():
    work = tempfile.mkdtemp()
    for item in ("radar", "run.py", "config.yaml", "docs"):
        src = os.path.join(ROOT, item)
        (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, os.path.join(work, item))
    sys.path.insert(0, work)
    os.chdir(work)
    import run
    from radar.youtube import YouTube
    world = World()
    results = []
    for i in range(4):
        if i:
            world.step(6)
        yt = YouTube("fake", 9000, transport=world.transport)
        track = i in (1, 2)  # scan, track, track, scan
        res = run.main(yt=yt, now=world.now, track_only=track)
        if track:
            assert not res["picked"] and yt.units < 50, "tracking must be silent and cheap"
        results.append(res)
        print(f"  picked: {[ (r['cls'], round(r['score'])) for r in res['picked'][:6] ]}")
        print(f"  accelerating={len(res['movement']['accelerating'])} slowing={len(res['movement']['slowing'])} "
              f"new={len(res['movement']['new_entries'])} comebacks={[r['title'] for r in res['movement']['comebacks']]}")
    con = sqlite3.connect(os.path.join(work, "data", "radar.db"))
    n = con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
    dup = con.execute("SELECT COUNT(*) FROM (SELECT video_id, scan_id, COUNT(*) c FROM snapshots GROUP BY 1,2 HAVING c>1)").fetchone()[0]
    assert dup == 0, "duplicate snapshots"
    assert results[0]["picked"], "first scan should report something"
    ids0 = {r["id"] for r in results[0]["picked"]}
    repeats = [r for r in results[3]["picked"] if r["id"] in ids0]
    for x in (results[0], results[3]):
        for r in x["picked"]:
            assert r["age_h"] <= 72 and r["m"]["engagement"] >= 0.035, "gate broken"
    assert not repeats, "a video was reported twice"
    assert not any(r["channel_id"] == "UC015" for x in results for r in x["picked"]), "non-US channel got through"
    print(f"OK: {n} snapshots, no duplicates, no repeats, US filter works; filtered: {results[-1]['filtered']}")
    return work


if __name__ == "__main__":
    main()
