"""Builds the 6-hourly report as a phone-friendly HTML page, a Markdown copy and a short Telegram summary."""
import html
from datetime import timedelta
from zoneinfo import ZoneInfo

from .scoring import human

E = html.escape


def age_text(h):
    if h < 1:
        return f"{h * 60:.0f} min"
    if h < 48:
        return f"{h:.0f} h"
    return f"{h / 24:.0f} days"


def fmt_time(dt, tz):
    return dt.astimezone(ZoneInfo(tz)).strftime("%a %d %b %Y, %H:%M") + " (" + tz.split("/")[-1] + ")"


def kind(r):
    d = r["duration_s"]
    if d is None:
        return "Unknown length"
    if d < 60:
        return "Short (under 60s)"
    if d <= 180:
        return "Short (60-180s)"
    return "Long-form (1-20 min)" if d <= 1200 else "Long-form (20+ min)"


def growth_text(m):
    if m["growth_views"] is None:
        return "First scan of this video, no growth data yet"
    pct = f" (+{m['growth_pct']:.1f}%)" if m["growth_pct"] is not None else ""
    acc = ""
    if m["accel"] is not None:
        acc = f", pace {m['accel']:.1f}x last scan"
    return f"+{human(m['growth_views'])} views{pct}{acc}"


def na(x, f=human):
    return "Not public" if x is None else f(x)


def pct(x):
    return "n/a" if x is None else f"{x * 100:.2f}%"


CLASS_COLOR = {"BREAKING OUT": "#ff4d4f", "RISING": "#fa8c16", "EMERGING": "#1677ff"}

CSS = """body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;background:#0d0f14;color:#e8e8ee;margin:0;padding:16px;line-height:1.45}
.wrap{max-width:860px;margin:auto}h1{font-size:22px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 10px;border-bottom:1px solid #2a2f3a;padding-bottom:6px}
.meta{color:#9aa0ae;font-size:14px}.card{background:#161a22;border:1px solid #262b36;border-radius:10px;padding:14px;margin:10px 0}
.card h3{margin:0 0 6px;font-size:16px}.card a{color:#7cb7ff}.tag{display:inline-block;font-size:12px;font-weight:700;padding:2px 8px;border-radius:20px;color:#fff;margin-right:6px}
table{border-collapse:collapse;width:100%;font-size:14px}td{padding:3px 6px;border-bottom:1px solid #222733;vertical-align:top}td:first-child{color:#9aa0ae;width:38%}
.score{font-size:22px;font-weight:800}.small{font-size:13px;color:#9aa0ae}ol,ul{margin:4px 0 4px 20px;padding:0}.why{margin-top:8px}
.pill{background:#222836;border-radius:6px;padding:2px 6px;font-size:12px}"""


def build(res, ideas, cfg, pages_url=None):
    tz = cfg["timezone"]
    now = res["now"]
    nxt = now + timedelta(hours=cfg["scan_every_hours"])
    picked = res["picked"]
    h = [f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>YouTube Viral Radar - {fmt_time(now, tz)}</title><style>{CSS}</style></head><body><div class='wrap'>",
         "<h1>📡 YOUTUBE VIRAL RADAR</h1>",
         f"<div class='meta'>Scan date and time: {fmt_time(now, tz)}<br>Next report: {fmt_time(nxt, tz)}<br>"
         f"Videos checked: {len(res['rows'])} · API units used: {res['units']}</div>"]
    f = res.get("filtered") or {}
    if f.get("total"):
        why = ", ".join(f"{k} ({n})" for k, n in f["reasons"])
        h.append(f"<div class='meta' style='margin-top:6px'>🧹 Filtered out {f['total']} videos: {E(why)}</div>")
    if f.get("below_minimums"):
        h.append(f"<div class='meta'>📉 {f['below_minimums']} recent videos didn't reach {cfg.get('min_engagement', 0.035) * 100:.1f}% engagement "
                 f"and {cfg.get('min_vph_short', 1500):,}/h (Shorts) or {cfg.get('min_vph_long', 1000):,}/h (long) views per hour</div>")
    if res["notes"]:
        h.append("<div class='card small'>⚠️ " + "<br>".join(E(n) for n in res["notes"]) + "</div>")

    # ---- top trending ----
    h.append("<h2>TOP TRENDING VIDEOS</h2>")
    if not picked:
        h.append("<p class='meta'>No new video met all the minimums today (US channel, last 72 hours, engagement and views per hour). Nothing was padded in.</p>")
    for i, r in enumerate(picked, 1):
        m = r["m"]
        vph = m["vph_recent"] if m["vph_recent"] is not None else m["vph_lifetime"]
        eng = pct(m["engagement"])
        again = f"<div class='small'>🔁 Reported before: {E(r['again'])}</div>" if r.get("again") else ""
        h.append(f"""<div class='card'><span class='tag' style='background:{CLASS_COLOR[r['cls']]}'>{r['cls']}</span>
<span class='pill'>{E(kind(r))}</span> <span class='pill'>{E(r['grp'].upper())}</span>
<h3>{i}. <a href='https://www.youtube.com/watch?v={r['id']}'>{E(r['title'])}</a></h3>{again}
<table>
<tr><td>Link</td><td><a href='https://www.youtube.com/watch?v={r['id']}'>youtube.com/watch?v={r['id']}</a></td></tr>
<tr><td>Channel</td><td>{E(r['channel'] or '')}</td></tr>
<tr><td>Subscribers</td><td>{na(r['subs'])}</td></tr>
<tr><td>Video age</td><td>{age_text(r['age_h'])}</td></tr>
<tr><td>Total views</td><td>{human(r['views'])}</td></tr>
<tr><td>Views per hour</td><td>{human(vph)} {'(since last scan)' if m['vph_recent'] is not None else '(average since upload)'}</td></tr>
<tr><td>Likes / comments</td><td>{na(r['likes'])} / {na(r['comments'])}</td></tr>
<tr><td>Engagement rate</td><td>{eng} (likes {pct(m['like_ratio'])}, comments {pct(m['comment_ratio'])})</td></tr>
<tr><td>Vs subscribers</td><td>{'n/a' if m['sub_ratio'] is None else f"{m['sub_ratio']:.1f}x"}</td></tr>
<tr><td>Vs channel's normal</td><td>{'Not enough channel history' if m['perf'] is None else f"{m['perf']:.1f}x"}</td></tr>
<tr><td>Growth since last scan</td><td>{growth_text(m)}</td></tr>
<tr><td>Virality score</td><td><span class='score'>{r['score']:.0f}</span>/100</td></tr>
</table><div class='why'><b>Why it is trending:</b> {E(r['reason'])}</div></div>""")

    # ---- content opportunities ----
    h.append("<h2>🎬 CONTENT OPPORTUNITIES</h2>")
    for i, r in enumerate(picked, 1):
        idea = ideas.get(r["id"])
        if not idea:
            continue
        steps = "".join(f"<li>{E(str(s))}</li>" for s in idea.get("structure", []))
        src = "" if idea.get("source") == "Claude" else "<div class='small'>Template idea. Add an Anthropic API key for ideas written for each video.</div>"
        h.append(f"""<div class='card'><h3>{i}. Inspired by: <a href='https://www.youtube.com/watch?v={r['id']}'>{E(r['title'])}</a></h3>{src}
<table>
<tr><td>What's happening</td><td>{E(idea.get('happening', ''))}</td></tr>
<tr><td>Why viewers care</td><td>{E(idea.get('why_viewers_care', ''))}</td></tr>
<tr><td>What makes it viral</td><td>{E(idea.get('viral_factor', ''))}</td></tr>
<tr><td>Can we do it in GTA 6?</td><td>{E(idea.get('gta6_fit', ''))}</td></tr>
<tr><td>Our version</td><td>{E(idea.get('our_version', ''))}</td></tr>
<tr><td>Suggested title</td><td><b>{E(idea.get('title', ''))}</b></td></tr>
<tr><td>Opening hook</td><td>"{E(idea.get('hook', ''))}"</td></tr>
<tr><td>Structure</td><td><ol>{steps}</ol></td></tr></table></div>""")

    # ---- movement ----
    mv = res["movement"]
    h.append("<h2>📈 SINCE THE LAST SCAN</h2>")

    def lst(title, rows, f):
        if not rows:
            return f"<p><b>{title}:</b> <span class='meta'>none</span></p>"
        items = "".join(f"<li><a href='https://www.youtube.com/watch?v={r['id']}'>{E(r['title'][:80])}</a> <span class='small'>{f(r)}</span></li>" for r in rows[:6])
        return f"<p><b>{title}:</b></p><ul>{items}</ul>"

    h.append(lst("Accelerating", mv["accelerating"], lambda r: f"{r['m']['accel']:.1f}x faster, score {r['score']:.0f}"))
    h.append(lst("Slowing down", mv["slowing"], lambda r: f"{r['m']['accel']:.1f}x of previous pace"))
    h.append(lst("New entries", mv["new_entries"], lambda r: f"{r['cls']}, score {r['score']:.0f}"))

    # ---- topics ----
    h.append("<h2>🧭 TOPICS ACROSS CHANNELS</h2>")
    for status, label in (("UNEXPLORED", "Still open (few channels, strong numbers)"),
                          ("SPREADING", "Spreading across several channels"),
                          ("SATURATED", "Getting crowded")):
        ts = [t for t in res["topics"] if t["status"] == status][:8]
        if ts:
            items = "".join(f"<li><b>{E(t['topic'])}</b> <span class='small'>{E(t['note'])}</span></li>" for t in ts)
            h.append(f"<p><b>{label}</b></p><ul>{items}</ul>")
    h.append("<p class='small'>Scores and classes are explained in the README. Numbers come from the YouTube Data API at scan time; "
             "anything YouTube doesn't make public is marked as such.</p></div></body></html>")
    return "".join(h)


def telegram_summary(res, ideas, cfg, report_url):
    tz = cfg["timezone"]
    picked = res["picked"]
    lines = [f"📡 <b>YOUTUBE VIRAL RADAR</b>", f"{fmt_time(res['now'], tz)}",
             f"Next report: {fmt_time(res['now'] + timedelta(hours=cfg['scan_every_hours']), tz)}", ""]
    if not picked:
        lines.append("No new video met all the minimums today.")
    icon = {"BREAKING OUT": "🔴", "RISING": "🟠", "EMERGING": "🔵"}
    for i, r in enumerate(picked[:8], 1):
        m = r["m"]
        vph = m["vph_recent"] if m["vph_recent"] is not None else m["vph_lifetime"]
        idea = ideas.get(r["id"], {})
        lines.append(f"{icon[r['cls']]} <b>{r['score']:.0f}</b> <a href='https://youtu.be/{r['id']}'>{E(r['title'][:70])}</a>")
        lines.append(f"   {E(r['channel'] or '')} · {na(r['subs'])} subs · {human(r['views'])} views · {human(vph)}/h · {age_text(r['age_h'])} old")
        if idea.get("title"):
            lines.append(f"   💡 <i>{E(idea['title'])}</i>")
    if len(picked) > 8:
        lines.append(f"…and {len(picked) - 8} more in the full report")
    if report_url:
        lines += ["", f"📄 <a href='{report_url}'>Full report with ideas, hooks and structures</a>"]
    # stay under Telegram's 4096-character limit without cutting a tag in half
    out, size = [], 0
    for ln in lines:
        if size + len(ln) + 1 > 3900:
            out.append("…")
            break
        out.append(ln)
        size += len(ln) + 1
    return "\n".join(out)
