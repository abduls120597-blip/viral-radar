"""Entry point: python run.py  (needs YOUTUBE_API_KEY; Telegram, email and Anthropic keys are optional)."""
import os
import sys

import yaml

from radar import dashboard, db, ideas, notify, report, scan
from radar.youtube import YouTube

ROOT = os.path.dirname(os.path.abspath(__file__))


def main(yt=None, now=None):
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "docs", "reports"), exist_ok=True)
    con = db.connect(os.path.join(ROOT, "data", "radar.db"))
    if yt is None:
        key = os.environ.get("YOUTUBE_API_KEY", "").strip()
        if not key:
            sys.exit("YOUTUBE_API_KEY is not set. See SETUP.md, step 2.")
        yt = YouTube(key, cfg["max_units_per_scan"], region=cfg.get("search_region", "US"))

    res = scan.run(con, yt, cfg, now=now)
    print(f"Scan {res['scan_id']}: {len(res['rows'])} videos, {len(res['picked'])} picked, {res['units']} units")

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
    text = ("✅ <b>Viral Radar is connected.</b>\nReports will arrive at about 6am, 12 noon, 6pm and midnight (Dubai)."
            + (f"\n\n📊 Dashboard: {pages}/" if pages else "")
            + ("\n📄 The latest report is attached." if page else ""))
    print("Telegram:", notify.telegram(text, page, "radar-latest.html"))


if __name__ == "__main__":
    if os.environ.get("RADAR_MODE") == "telegram-test":
        telegram_test()
    else:
        main()
