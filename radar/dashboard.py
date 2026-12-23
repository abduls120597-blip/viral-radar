"""Writes docs/data.json, which docs/index.html (the dashboard) reads."""
import json
from datetime import timedelta


def export(con, res, cfg, path):
    scan_id = res["scan_id"]
    rows = sorted(res["rows"], key=lambda r: -r["score"])
    keep = [r for r in rows if not r.get("excluded") and (r["cls"] or r["score"] >= 35)][:300]
    ids = [r["id"] for r in keep]
    hist = {}
    if ids:
        q = ",".join("?" * len(ids))
        for s in con.execute(f"""SELECT video_id, taken_at, views, score FROM snapshots WHERE video_id IN ({q})
                                ORDER BY taken_at""", ids):
            hist.setdefault(s["video_id"], []).append([s["taken_at"], s["views"], s["score"]])

    def row(r):
        m = r["m"]
        return {"id": r["id"], "title": r["title"], "channel": r["channel"], "subs": r["subs"], "grp": r["grp"],
                "short": bool(r["is_short"]), "duration": r["duration_s"], "views": r["views"], "likes": r["likes"],
                "comments": r["comments"], "age_h": round(r["age_h"], 1),
                "vph": round(m["vph_recent"] if m["vph_recent"] is not None else m["vph_lifetime"]),
                "vph_recent": m["vph_recent"] is not None, "accel": m["accel"], "growth": m["growth_views"],
                "growth_pct": m["growth_pct"], "engagement": m["engagement"], "sub_ratio": m["sub_ratio"],
                "perf": m["perf"], "score": r["score"], "cls": r["cls"], "reason": r["reason"],
                "history": hist.get(r["id"], [])}

    discovered = [dict(x) for x in con.execute(
        """SELECT r.video_id id, v.title, c.title channel, v.grp, v.is_short short, r.first_reported, r.last_reported,
           r.last_class cls, r.last_score score, r.times FROM reported r JOIN videos v ON v.id=r.video_id
           LEFT JOIN channels c ON c.id=v.channel_id ORDER BY r.first_reported DESC LIMIT 200""")]
    scans = [dict(x) for x in con.execute(
        "SELECT id, started_at, status, units_used, videos_checked FROM scans ORDER BY id DESC LIMIT 60")]
    data = {"generated": res["now"].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "next_scan": (res["now"] + timedelta(hours=cfg["scan_every_hours"])).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timezone": cfg["timezone"], "channel": cfg["channel_name"],
            "videos": [row(r) for r in keep], "topics": res["topics"], "discovered": discovered, "scans": scans,
            "latest_report": f"reports/{res['now'].strftime('%Y%m%d-%H%M')}.html"}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
