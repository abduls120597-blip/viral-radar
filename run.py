"""Entry point: python run.py  (needs YOUTUBE_API_KEY; Telegram, email and Anthropic keys are optional)."""
import os
import sys

import yaml

from radar import dashboard, db, ideas, notify, report, scan
from radar.youtube import YouTube

ROOT = os.path.dirname(os.path.abspath(__file__))


def daily_budget(con, cfg, track_only=False, now=None):
    """Work out how many YouTube API units this run may use. The quota resets at midnight Pacific time.
    The daily report scan gets almost everything; silent tracking runs use very little."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    now = now or datetime.now(timezone.utc)
    pac = now.astimezone(ZoneInfo("America/Los_Angeles"))
    reset = pac.replace(hour=0, minute=0, second=0, microsecond=0)
    start, end = reset.astimezone(timezone.utc), (reset + timedelta(days=1)).astimezone(timezone.utc)
    used = con.execute("SELECT COALESCE(SUM(units_used),0) FROM scans WHERE started_at >= ?",
                       (start.strftime("%Y-%m-%dT%H:%M:%SZ"),)).fetchone()[0]
    limit = cfg.get("daily_quota", 9600)
    if track_only:
        budget = max(0, min(400, limit - used))
        return budget, f"Quota: {used} of {limit} used today; tracking run may use {budget}"
    reserve = cfg.get("tracking_reserve", 300)
    later = 0  # daily report scans still due before the reset (a manual run shares with them)
    for d in (0, 1):
        for h in cfg.get("schedule_utc_hours", [13]):
            t = (now + timedelta(days=d)).replace(hour=h, minute=15, second=0, microsecond=0) + timedelta(minutes=40)
            if now + timedelta(minutes=20) < t < end:
                later += 1
    share = int((limit - reserve - used) / (later + 1))
    budget = max(0, min(cfg["max_units_per_scan"], share))
    return budget, f"Quota: {used} of {limit} used today, {later} report scans still due, this scan may use {budget}"


def main(yt=None, now=None, track_only=False):
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "docs", "reports"), exist_ok=True)
    con = db.connect(os.path.join(ROOT, "data", "radar.db"))
    if yt is None:
        key = os.environ.get("YOUTUBE_API_KEY", "").strip()
        if not key:
            sys.exit("YOUTUBE_API_KEY is not set. See SETUP.md, step 2.")
        budget, why = daily_budget(con, cfg, track_only)
        print(why)
        yt = YouTube(key, budget, region=cfg.get("search_region", "US"))

    res = scan.run(con, yt, cfg, now=now, track_only=track_only)
    print(f"{'Tracking' if track_only else 'Scan'} {res['scan_id']}: {len(res['rows'])} videos, "
          f"{len(res['picked'])} picked, {res['units']} units")
    if track_only:  # silent: just refresh the numbers and the dashboard
        dashboard.export(con, res, cfg, os.path.join(ROOT, "docs", "data.json"))
        return res

    idea_map = ideas.make(res["picked"], cfg["channel_name"])
    for vid, idea in idea_map.items():
        con.execute("INSERT OR REPLACE INTO ideas(video_id,scan_id,json) VALUES(?,?,?)",
                    (vid, res["scan_id"], __import__("json").dumps(idea)))
    con.commit()

    pages = os.environ.get("PAGES_URL", "").rstrip("/")
    stamp = res["now"].strftime("%Y%m%d-%H%M")
    page = report.build(res, idea_map, cfg)
    for name in (f"{stamp}.html", "latest.html"):
        with open(os.path.join(ROOT, "docs", "reports", name), "w", encoding="utf-8") as f:
            f.write(page)
    dashboard.export(con, res, cfg, os.path.join(ROOT, "docs", "data.json"))

    report_url = f"{pages}/reports/{stamp}.html" if pages else None
    summary = report.telegram_summary(res, idea_map, cfg, report_url)
    for name, fn in (("Telegram", lambda: notify.telegram(summary, page, f"radar-{stamp}.html")),
                     ("Email", lambda: notify.email(f"YouTube Viral Radar: {len(res['picked'])} opportunities", page))):
        try:
            print(f"{name}: {fn()}")
        except Exception as e:
            print(f"{name} FAILED (the report is still saved): {e}")
    return res


def telegram_test():
    """Re-send the latest saved report to Telegram without scanning (uses no YouTube quota)."""
    path = os.path.join(ROOT, "docs", "reports", "latest.html")
    page = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    pages = os.environ.get("PAGES_URL", "").rstrip("/")
    text = ("✅ <b>Viral Radar is connected.</b>\nYou'll get one report a day at about 6pm (Dubai)."
            + (f"\n\n📊 Dashboard: {pages}/" if pages else "")
            + ("\n📄 The latest report is attached." if page else ""))
    print("Telegram:", notify.telegram(text, page, "radar-latest.html"))


if __name__ == "__main__":
    mode = os.environ.get("RADAR_MODE", "scan")
    if mode == "telegram-test":
        telegram_test()
    else:
        main(track_only=(mode == "track"))
