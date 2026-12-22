"""Virality score (0-100), classification and the plain-English reason.

Weights favour momentum and outlier performance over lifetime views:
  views per hour 25 | growth between scans 20 | views vs subscribers 20
  views vs the channel's normal videos 20 | engagement 10 | freshness 5
A factor with no data (hidden subscriber count, first sighting, hidden likes)
is left out and the remaining weights are rescaled, so missing data never
counts as zero and is never invented.
"""
import math

W = {"vph": 25, "growth": 20, "subs": 20, "baseline": 20, "engagement": 10, "fresh": 5}


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def human(n):
    if n is None:
        return "n/a"
    n = float(n)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.1f}{unit}".replace(".0" + unit, unit)
    return f"{n:.0f}"


def metrics(v):
    """v: dict with views, likes, comments, age_h, subs, median_views, prev (dict or None), hours_since_prev."""
    age_h = max(v["age_h"], 0.5)
    views = v["views"] or 0
    m = {"vph_lifetime": views / age_h, "vph_recent": None, "accel": None,
         "growth_views": None, "growth_pct": None, "sub_ratio": None, "perf": None, "engagement": None,
         "like_ratio": None, "comment_ratio": None}
    p = v.get("prev")
    if p and v.get("hours_since_prev"):
        dh = max(v["hours_since_prev"], 0.25)
        gained = max(views - (p["views"] or 0), 0)
        m["growth_views"] = gained
        m["growth_pct"] = (gained / p["views"] * 100) if p["views"] else None
        m["vph_recent"] = gained / dh
        base = p.get("vph_recent") or p.get("vph_lifetime")
        if base and base > 0:
            m["accel"] = m["vph_recent"] / base
    if v.get("subs"):
        m["sub_ratio"] = views / v["subs"]
    if v.get("median_views"):
        # a young video is compared with how far a normal video would have got by that age
        age_factor = max(0.15, min(1.0, (age_h / 168) ** 0.5))
        m["perf"] = views / (v["median_views"] * age_factor)
    if views and v.get("likes") is not None:
        m["like_ratio"] = v["likes"] / views
        m["comment_ratio"] = (v.get("comments") or 0) / views
        m["engagement"] = (v["likes"] + (v.get("comments") or 0)) / views
    return m


def score(v, m):
    parts = {}
    vph = m["vph_recent"] if m["vph_recent"] is not None else m["vph_lifetime"]
    parts["vph"] = clamp(math.log10(vph + 1) / 5)                 # 100K/h = full marks
    if m["accel"] is not None:
        parts["growth"] = clamp(0.5 + math.log2(max(m["accel"], 1e-3)) / 4)  # 4x faster = full
    if m["sub_ratio"] is not None:
        parts["subs"] = clamp((math.log10(max(m["sub_ratio"], 1e-4)) + 1) / 3)  # 100x subs = full
    if m["perf"] is not None:
        parts["baseline"] = clamp(math.log10(max(m["perf"], 1e-4)) / 1.5)     # ~30x normal = full
    if m["engagement"] is not None:
        parts["engagement"] = clamp(m["engagement"] / 0.08)
    age = v["age_h"]
    parts["fresh"] = 1.0 if age <= 24 else 0.75 if age <= 72 else 0.45 if age <= 168 else 0.15
    total_w = sum(W[k] for k in parts)
    s = 100 * sum(W[k] * parts[k] for k in parts) / total_w
    if (v["views"] or 0) < 2000:
        s *= 0.6  # tiny numbers are noise
    return round(s, 1), parts


def classify(v, m, s):
    accel = m["accel"]
    if s >= 72 and ((accel or 0) >= 1.2 or (m["perf"] or 0) >= 10 or (m["sub_ratio"] or 0) >= 5):
        return "BREAKING OUT"
    if s >= 55 and (accel is None or accel >= 0.8):
        return "RISING"
    if v["age_h"] <= 48 and s >= 42:
        return "EMERGING"
    return None


def reason(v, m, cls):
    bits = []
    vph = m["vph_recent"] if m["vph_recent"] is not None else m["vph_lifetime"]
    label = "views/hour since last scan" if m["vph_recent"] is not None else "views/hour on average"
    bits.append(f"{human(vph)} {label}")
    if m["sub_ratio"] is not None and m["sub_ratio"] >= 1:
        bits.append(f"{m['sub_ratio']:.1f}x more views than the channel has subscribers")
    if m["perf"] is not None and m["perf"] >= 2:
        bits.append(f"{m['perf']:.1f}x the channel's normal views")
    if m["accel"] is not None:
        if m["accel"] >= 1.2:
            bits.append(f"growth speeding up ({m['accel']:.1f}x faster than last scan)")
        elif m["accel"] < 0.7:
            bits.append(f"growth slowing ({m['accel']:.1f}x of last scan's pace)")
    else:
        bits.append("first sighting, no growth history yet")
    if m["engagement"] is not None and m["engagement"] >= 0.04:
        bits.append(f"strong engagement ({m['engagement'] * 100:.1f}%)")
    if v["age_h"] <= 24:
        bits.append(f"only {v['age_h']:.0f}h old")
    lead = {"BREAKING OUT": "Growing exceptionally fast: ",
            "RISING": "Strong, steady momentum: ",
            "EMERGING": "New and showing early promise: "}.get(cls, "")
    return lead + "; ".join(bits) + "."
