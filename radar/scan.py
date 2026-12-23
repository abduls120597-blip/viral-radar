"""One radar scan: collect -> measure -> score -> compare with history -> pick report items."""
import json
from collections import Counter
import re
import statistics
from datetime import datetime, timedelta, timezone

from . import quality, scoring, topics
from .youtube import QuotaBudgetExceeded, parse_duration

GTA6_RE = re.compile(r"\bgta\s?(6|vi)\b|grand theft auto\s?(6|vi)\b|\bleonida\b|\blucia\b", re.I)
BASELINE_MAX_AGE_DAYS = 7
BASELINES_PER_SCAN = 120


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def to_int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def gate(r, m, cfg):
    """Hard minimums: age, engagement and views per hour. Returns a reason to leave the video out, or None."""
    if r["age_h"] > cfg.get("max_age_hours", 72):
        return f"older than {cfg.get('max_age_hours', 72)}h"
    eng = m["engagement"]
    if eng is None or eng < cfg.get("min_engagement", 0.035):
        return "engagement below minimum"
    vph = m["vph_recent"] if m["vph_recent"] is not None else m["vph_lifetime"]
    need = cfg.get("min_vph_short", 1500) if r["is_short"] else cfg.get("min_vph_long", 1000)
    if vph < need:
        return "views per hour below minimum"
    return None


def run(con, yt, cfg, now=None, log=print, track_only=False):
    now = now or datetime.now(timezone.utc)
    cur = con.execute("INSERT INTO scans(started_at,status) VALUES(?,?)", (iso(now), "running"))
    scan_id = cur.lastrowid
    con.commit()
    notes = []

    # ---------- 1. collect candidates ----------
    sources = {}      # video_id -> (group, source)
    items = {}        # video_id -> API item
    after = iso(now - timedelta(hours=cfg["search_window_hours"]))
    try:
        if track_only:
            raise StopIteration  # silent check: only re-read videos we already know
        for ch in cfg.get("trending_charts", []):
            for it in yt.trending(ch["region"], ch.get("category")):
                items[it["id"]] = it
                sources.setdefault(it["id"], (ch["group"], f"trending {ch['region']}"))
        for s in cfg["searches"]:
            if yt.units + 100 > yt.max_units - 150:  # keep ~150 units for video, channel and baseline lookups
                notes.append(f"quota share reached: ran {cfg['searches'].index(s)} of {len(cfg['searches'])} searches")
                break
            try:
                for vid in yt.search(s["q"], after, s.get("duration", "any")):
                    sources.setdefault(vid, (s["group"], f"search: {s['q']}"))
            except QuotaBudgetExceeded:
                raise
            except Exception as e:  # one bad search must not kill the scan
                notes.append(f"search '{s['q']}' failed: {e}")
                log(notes[-1])
    except StopIteration:
        pass
    except QuotaBudgetExceeded as e:
        notes.append(f"stopped searching early: {e}")
        log(notes[-1])

    # videos we are still tracking from earlier scans
    # only keep re-checking videos that could still make a report: recent, decent score, and not
    # ruled out for good (wrong country, fake views, spam). Keeps tracking cheap on quota.
    cutoff = iso(now - timedelta(days=cfg["track_days"]))
    tracked = [r["video_id"] for r in con.execute(
        """SELECT video_id, MAX(score) sc FROM snapshots WHERE taken_at >= ?
           AND (reason NOT LIKE 'Left out:%' OR reason LIKE 'Left out: engagement%' OR reason LIKE 'Left out: views per hour%')
           GROUP BY video_id HAVING sc >= 35 ORDER BY sc DESC LIMIT ?""",
        (cutoff, cfg.get("max_tracked", 2500)))]
    tracked += [r["video_id"] for r in con.execute("SELECT video_id FROM reported WHERE last_reported >= ?", (cutoff,))]
    for vid in tracked:
        sources.setdefault(vid, (None, None))

    need = [v for v in sources if v not in items]
    try:
        for it in yt.videos(need):
            items[it["id"]] = it
    except QuotaBudgetExceeded as e:
        notes.append(f"could not refresh every video: {e}")

    # ---------- 2. channels ----------
    ch_ids = {it["snippet"]["channelId"] for it in items.values()}
    try:
        for c in yt.channels(list(ch_ids)):
            st = c.get("statistics", {})
            subs = None if st.get("hiddenSubscriberCount") else to_int(st.get("subscriberCount"))
            con.execute("""INSERT INTO channels(id,title,subscribers,uploads_playlist,updated_at,country) VALUES(?,?,?,?,?,?)
                           ON CONFLICT(id) DO UPDATE SET title=excluded.title, subscribers=excluded.subscribers,
                           uploads_playlist=excluded.uploads_playlist, updated_at=excluded.updated_at,
                           country=excluded.country""",
                        (c["id"], c["snippet"]["title"], subs,
                         c.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads"), iso(now),
                         c["snippet"].get("country")))
    except QuotaBudgetExceeded as e:
        notes.append(f"channel lookup cut short: {e}")
    con.commit()

    # ---------- 3. store videos, first-pass metrics ----------
    rows = []
    for vid, it in items.items():
        sn, st, cd = it["snippet"], it.get("statistics", {}), it.get("contentDetails", {})
        dur = parse_duration(cd.get("duration"))
        grp, src = sources.get(vid, (None, None))
        if GTA6_RE.search(sn.get("title", "") + " " + " ".join(sn.get("tags", [])[:10])):
            grp = "gta6"
        old = con.execute("SELECT grp, source, first_seen FROM videos WHERE id=?", (vid,)).fetchone()
        grp = grp or (old["grp"] if old else None) or "general"
        src = src or (old["source"] if old else "tracked")
        con.execute("""INSERT INTO videos(id,title,channel_id,published_at,duration_s,is_short,grp,source,description,tags,first_seen,last_seen)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET title=excluded.title, last_seen=excluded.last_seen,
                       grp=CASE WHEN excluded.grp='gta6' THEN 'gta6' ELSE videos.grp END""",
                    (vid, sn.get("title"), sn["channelId"], sn["publishedAt"][:19] + "Z", dur,
                     1 if dur is not None and dur <= 180 else 0, grp, src,
                     (sn.get("description") or "")[:600], json.dumps(sn.get("tags", [])[:15]),
                     iso(now), iso(now)))
        ch = con.execute("SELECT * FROM channels WHERE id=?", (sn["channelId"],)).fetchone()
        # compare with the last snapshot at least 2 hours old, so back-to-back test scans don't give noisy growth
        prev = con.execute("""SELECT s.*, sc.started_at FROM snapshots s JOIN scans sc ON sc.id=s.scan_id
                              WHERE s.video_id=? AND s.scan_id<? AND sc.started_at<=? ORDER BY s.scan_id DESC LIMIT 1""",
                           (vid, scan_id, iso(now - timedelta(hours=2)))).fetchone()
        age_h = (now - parse_iso(sn["publishedAt"][:19] + "Z")).total_seconds() / 3600
        v = {"id": vid, "title": sn.get("title"), "channel_id": sn["channelId"],
             "channel": ch["title"] if ch else sn.get("channelTitle"),
             "views": to_int(st.get("viewCount")), "likes": to_int(st.get("likeCount")),
             "comments": to_int(st.get("commentCount")), "age_h": age_h,
             "subs": ch["subscribers"] if ch else None,
             "median_views": ch["median_views"] if ch else None,
             "uploads": ch["uploads_playlist"] if ch else None,
             "baseline_at": ch["baseline_at"] if ch else None,
             "duration_s": dur, "is_short": dur is not None and dur <= 180, "grp": grp,
             "prev": dict(prev) if prev else None,
             "hours_since_prev": ((now - parse_iso(prev["started_at"])).total_seconds() / 3600) if prev else None,
             "published_at": sn["publishedAt"], "description": (sn.get("description") or "")[:600],
             "tags": sn.get("tags", [])[:15],
             "audio_lang": sn.get("defaultAudioLanguage"), "lang": sn.get("defaultLanguage")}
        if v["views"] is None:
            continue
        v["excluded"] = quality.check(v, ch["country"] if ch else None, cfg)
        m = scoring.metrics(v)
        v["m"] = m
        v["score"], _ = scoring.score(v, m)
        rows.append(v)

    # ---------- 4. channel baselines for the most promising videos ----------
    rows.sort(key=lambda r: -r["score"])
    done = 0
    stale = iso(now - timedelta(days=BASELINE_MAX_AGE_DAYS))
    for r in rows:
        if track_only or done >= BASELINES_PER_SCAN:
            break
        if r["excluded"] or not r["uploads"] or (r["baseline_at"] and r["baseline_at"] >= stale):
            continue
        try:
            ids = yt.recent_uploads(r["uploads"], 12)
            vids = yt.videos(ids)
        except QuotaBudgetExceeded as e:
            notes.append(f"channel baselines cut short: {e}")
            break
        except Exception as e:
            if "404" not in str(e):  # auto-generated "- Topic" channels have no uploads list; that's normal
                notes.append(f"baseline for {r['channel']} failed: {str(e)[:120]}")
            continue
        views = []
        for it in vids:
            pub = parse_iso(it["snippet"]["publishedAt"][:19] + "Z")
            if it["id"] != r["id"] and (now - pub).total_seconds() > 48 * 3600:
                vc = to_int(it.get("statistics", {}).get("viewCount"))
                if vc is not None:
                    views.append(vc)
        med = statistics.median(views) if len(views) >= 3 else None
        con.execute("UPDATE channels SET median_views=?, baseline_n=?, baseline_at=? WHERE id=?",
                    (med, len(views), iso(now), r["channel_id"]))
        for o in rows:
            if o["channel_id"] == r["channel_id"]:
                o["median_views"], o["baseline_at"] = med, iso(now)
        done += 1

    # ---------- 5. final score, class, snapshot ----------
    for r in rows:
        m = scoring.metrics(r)
        r["m"] = m
        r["score"], r["parts"] = scoring.score(r, m)
        if not r["excluded"]:
            r["excluded"] = gate(r, m, cfg)
        r["cls"] = None if r["excluded"] else scoring.classify(r, m, r["score"])
        r["reason"] = ("Left out: " + r["excluded"]) if r["excluded"] else scoring.reason(r, m, r["cls"])
        con.execute("""INSERT OR REPLACE INTO snapshots(video_id,scan_id,taken_at,views,likes,comments,score,class,reason,
                       vph_lifetime,vph_recent,accel) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (r["id"], scan_id, iso(now), r["views"], r["likes"], r["comments"], r["score"], r["cls"],
                     r["reason"], m["vph_lifetime"], m["vph_recent"], m["accel"]))
    con.commit()

    # ---------- 6. movement since last scan ----------
    movement = {"accelerating": [], "slowing": [], "new_entries": [], "comebacks": []}
    for r in rows:
        if r["excluded"]:
            continue
        a = r["m"]["accel"]
        if r["age_h"] > 14 * 24 and a is not None and a >= 1.5 and (r["m"]["vph_recent"] or 0) >= 200:
            movement["comebacks"].append(r)  # an older video suddenly picking up again
            continue
        if r["cls"] and a is not None and a >= 1.3:
            movement["accelerating"].append(r)
        elif r["prev"] and r["prev"].get("class") and a is not None and a < 0.7:
            movement["slowing"].append(r)
        elif r["cls"] and not r["prev"]:
            movement["new_entries"].append(r)
    for k in movement:
        movement[k].sort(key=lambda r: -r["score"])

    # ---------- 7. topics across channels (last 72h of everything seen) ----------
    topic_rows = [{"title": r["title"], "channel_id": r["channel_id"], "score": r["score"], "age_h": r["age_h"]}
                  for r in rows if r["age_h"] <= 24 * 7 and not r["excluded"]]
    topic_list = topics.analyse(topic_rows)

    # ---------- 8. choose what goes in the report ----------
    fresh = []
    for r in sorted([r for r in rows if r["cls"] and not track_only], key=lambda r: -r["score"]):
        r["again"] = None
        if con.execute("SELECT 1 FROM reported WHERE video_id=?", (r["id"],)).fetchone():
            continue  # never send the same video twice; it stays on the dashboard
        fresh.append(r)
    # fill each group's share first (GTA 6 gets most slots), then top up with whatever scores best
    mix = cfg.get("report_mix", {"gta6": 8, "gaming": 3, "general": 1})
    picked = []
    for grp, n in mix.items():
        picked += [r for r in fresh if r["grp"] == grp][:n]
    order = list(mix)
    # empty slots are topped up with gaming only; non-gaming never goes past its share
    rest = sorted([r for r in fresh if r not in picked and r["grp"] in ("gta6", "gaming")],
                  key=lambda r: (order.index(r["grp"]) if r["grp"] in order else 9, -r["score"]))
    picked += rest[:max(0, cfg["report_size"] - len(picked))]
    rank = {g: i for i, g in enumerate(order)}
    picked.sort(key=lambda r: (rank.get(r["grp"], 9), -r["score"]))
    # leave room for different groups: make sure GTA 6 isn't crowded out and vice versa
    for r in picked:
        vph = r["m"]["vph_recent"] or r["m"]["vph_lifetime"]
        con.execute("""INSERT INTO reported(video_id,first_reported,last_reported,last_class,last_score,last_vph,times)
                       VALUES(?,?,?,?,?,?,1) ON CONFLICT(video_id) DO UPDATE SET last_reported=excluded.last_reported,
                       last_class=excluded.last_class,last_score=excluded.last_score,last_vph=excluded.last_vph,
                       times=reported.times+1""",
                    (r["id"], iso(now), iso(now), r["cls"], r["score"], vph))

    excluded = [r for r in rows if r["excluded"] and not r["excluded"].startswith(("older than", "engagement below", "views per hour below"))]
    below = Counter(r["excluded"] for r in rows if r["excluded"] and r["excluded"].startswith(("engagement below", "views per hour below")))
    why = Counter(r["excluded"].split(" for ")[0] if r["excluded"].startswith("only") else
                  ("channel based outside the US" if r["excluded"].startswith("channel based") else
                   ("non-English language" if r["excluded"].startswith("language") else r["excluded"]))
                  for r in excluded)
    filtered = {"total": len(excluded), "reasons": why.most_common(6), "below_minimums": sum(below.values())}
    status = ("tracked" if track_only else "ok") + ("" if not notes else " with warnings")
    con.execute("UPDATE scans SET finished_at=?, status=?, units_used=?, videos_checked=?, notes=? WHERE id=?",
                (iso(datetime.now(timezone.utc)), status, yt.units, len(rows), json.dumps(notes), scan_id))
    con.commit()
    return {"scan_id": scan_id, "now": now, "rows": rows, "picked": picked, "movement": movement,
            "topics": topic_list, "notes": notes, "units": yt.units, "filtered": filtered}
