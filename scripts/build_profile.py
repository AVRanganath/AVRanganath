#!/usr/bin/env python3
"""Composite live GitHub & engineering telemetry into the Ferrari #44 F1 Steering Wheel.

Pure Python 3 standard library only (zero external runtime dependencies).
Base artwork: assets/src/wheel-hd.jpg (1280x774 studio macro photograph).
Outputs:
  - assets/wheel-hd.svg
  - assets/telemetry-cache.json
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
BASE_ART_PATH = ASSETS_DIR / "src" / "wheel-hd.jpg"
CACHE_PATH = ASSETS_DIR / "telemetry-cache.json"
OUT_SVG_PATH = ASSETS_DIR / "wheel-hd.svg"
GITHUB_USER = os.environ.get("GITHUB_USER", "AVRanganath")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

W, H = 1280, 774

# Verified inner recessed OLED bounds inside assets/src/wheel-hd.jpg (617x372)
OLED_X0, OLED_Y0 = 331, 173
OLED_X1, OLED_Y1 = 948, 545
OLED_W = OLED_X1 - OLED_X0
OLED_H = OLED_Y1 - OLED_Y0
OLED_RX = 11

# Verified 13 physical brow shift-LED socket centers
BROW_LEDS: tuple[tuple[int, int], ...] = (
    (395, 104), (436, 103), (477, 102), (518, 102),
    (558, 101), (599, 101), (640, 101), (681, 101),
    (722, 101), (762, 102), (803, 102), (844, 103), (885, 104),
)

# Verified 6 physical FIA side marshaling LED socket centers
SIDE_LEDS: tuple[tuple[int, int], ...] = (
    (276, 191), (276, 235), (276, 277),
    (1003, 191), (1003, 235), (1003, 277),
)

MONO_FONT = (
    "'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, "
    "ui-monospace, monospace"
)

PROBES = [
    {"name": "ranganath.tech", "code": "WEB", "url": "https://ranganath.tech"},
    {"name": "ringss.app", "code": "APP", "url": "https://ringss.app"},
]

WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=12.9716&longitude=77.5946"
    "&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m"
    "&timezone=Asia%2FKolkata"
)


def load_cache() -> dict[str, Any]:
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def get_github_token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    try:
        res = subprocess.run(
            ["gh", "auth", "token"], check=True, capture_output=True, text=True, timeout=5
        )
        return res.stdout.strip()
    except Exception:
        return ""


def fetch_github_contributions(user: str, now_utc: dt.datetime) -> dict[str, Any] | None:
    token = get_github_token()
    if not token:
        return None
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                weekday
              }
            }
          }
        }
      }
    }
    """
    try:
        payload = json.dumps({"query": query, "variables": {"login": user}}).encode("utf-8")
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Authorization": f"bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "AVRanganath-HDWheel/2.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        user_data = raw.get("data", {}).get("user")
        if not user_data:
            return None
        cal = user_data["contributionsCollection"]["contributionCalendar"]
        weeks = cal["weeks"][-52:]
        all_days = [d for w in weeks for d in w.get("contributionDays", [])]

        longest_streak = 0
        run = 0
        for day in all_days:
            if int(day.get("contributionCount", 0)) > 0:
                run += 1
                longest_streak = max(longest_streak, run)
            else:
                run = 0

        current_streak = 0
        idx = len(all_days) - 1
        if idx >= 0 and int(all_days[idx].get("contributionCount", 0)) == 0:
            idx -= 1
        while idx >= 0 and int(all_days[idx].get("contributionCount", 0)) > 0:
            current_streak += 1
            idx -= 1

        last_7_days = sum(int(d.get("contributionCount", 0)) for d in all_days[-7:])
        last_30_days = sum(int(d.get("contributionCount", 0)) for d in all_days[-30:])
        s1 = sum(int(d.get("contributionCount", 0)) for d in all_days[-90:-60])
        s2 = sum(int(d.get("contributionCount", 0)) for d in all_days[-60:-30])
        s3 = last_30_days

        return {
            "synced_at": now_utc.strftime("%Y-%m-%d"),
            "synced_iso": now_utc.isoformat(),
            "total_contributions": int(cal["totalContributions"]),
            "current_streak": current_streak,
            "longest_streak": longest_streak,
            "last_7_days": last_7_days,
            "last_30_days": last_30_days,
            "sectors": [s1, s2, s3],
            "weeks": weeks,
        }
    except Exception:
        return None


def probe_endpoint(spec: dict[str, str]) -> dict[str, Any] | None:
    url = spec["url"]
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(
            url, headers={"User-Agent": "AVRanganath-HDWheel/2.0"}, method=method
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                elapsed_ms = max(1, round((time.perf_counter() - t0) * 1000))
                code = getattr(resp, "status", 200) or 200
                return {
                    "name": spec["name"],
                    "code": spec["code"],
                    "url": url,
                    "status_code": code,
                    "latency_ms": elapsed_ms,
                    "ok": 200 <= code < 400,
                }
        except urllib.error.HTTPError as err:
            if err.code == 405 and method == "HEAD":
                continue
            elapsed_ms = max(1, round((time.perf_counter() - t0) * 1000))
            return {
                "name": spec["name"],
                "code": spec["code"],
                "url": url,
                "status_code": err.code,
                "latency_ms": elapsed_ms,
                "ok": 200 <= err.code < 400,
            }
        except Exception:
            return None
    return None


def fetch_weather() -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(
            WEATHER_URL, headers={"User-Agent": "AVRanganath-HDWheel/2.0"}, method="GET"
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        cur = raw.get("current") or {}
        temp = float(cur.get("temperature_2m", 23.0))
        humidity = int(round(float(cur.get("relative_humidity_2m", 58))))
        precip = float(cur.get("precipitation", 0.0))
        wind = int(round(float(cur.get("wind_speed_10m", 10.0))))
        track = "WET" if precip > 1.0 else ("DAMP" if precip > 0.0 else "DRY")
        return {
            "city": "BLR",
            "temp_c": round(temp, 1),
            "humidity": humidity,
            "wind_kmh": wind,
            "track": track,
        }
    except Exception:
        return None


def collect_telemetry() -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    cached = load_cache()
    gh = fetch_github_contributions(GITHUB_USER, now_utc)
    merged: dict[str, Any] = {
        "synced_at": now_utc.strftime("%Y-%m-%d"),
        "synced_iso": now_utc.isoformat(),
        "total_contributions": cached.get("total_contributions", 785),
        "current_streak": cached.get("current_streak", 3),
        "longest_streak": cached.get("longest_streak", 13),
        "last_7_days": cached.get("last_7_days", 17),
        "last_30_days": cached.get("last_30_days", 293),
        "weeks": cached.get("weeks", []),
    }
    if gh:
        cached_total = int(cached.get("total_contributions", 0) or 0)
        if not cached.get("weeks") or gh["total_contributions"] >= int(cached_total * 0.6):
            merged.update(gh)
    if not merged["weeks"]:
        merged["weeks"] = [
            {"contributionDays": [{"date": "2026-08-01", "contributionCount": (w * 5 + d) % 9} for d in range(7)]}
            for w in range(26)
        ]

    if "sectors" not in merged:
        all_days = [d for w in merged["weeks"] for d in w.get("contributionDays", [])]
        s1 = sum(int(d.get("contributionCount", 0)) for d in all_days[-90:-60])
        s2 = sum(int(d.get("contributionCount", 0)) for d in all_days[-60:-30])
        s3 = sum(int(d.get("contributionCount", 0)) for d in all_days[-30:])
        merged["sectors"] = [s1, s2, s3]

    cached_probes = {p["name"]: p for p in cached.get("probes", []) if isinstance(p, dict) and "name" in p}
    live_probes = []
    for spec in PROBES:
        res = probe_endpoint(spec)
        if res is not None:
            live_probes.append(res)
        elif spec["name"] in cached_probes:
            live_probes.append(cached_probes[spec["name"]])
        else:
            live_probes.append({"name": spec["name"], "code": spec["code"], "latency_ms": None, "ok": True})
    merged["probes"] = live_probes

    weather = fetch_weather()
    merged["weather"] = weather if weather is not None else cached.get(
        "weather", {"city": "BLR", "temp_c": 23.0, "humidity": 55, "wind_kmh": 10, "track": "DRY"}
    )

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return merged


def sector_colors(values: list[int]) -> list[str]:
    """Return FIA ranking colors: #b44cff (Session Best), #00e676 (PB), #ffd600 (Baseline)."""
    indexed = sorted(enumerate(values), key=lambda x: (-x[1], -x[0]))
    palette = ["#b44cff", "#00e676", "#ffd600"]
    out = ["#ffd600"] * len(values)
    for rank, (orig_idx, _) in enumerate(indexed):
        out[orig_idx] = palette[min(rank, 2)]
    return out


def week_label(wk: dict[str, Any]) -> str:
    days = wk.get("contributionDays") or []
    d_str = days[0].get("date", "") if days else ""
    if len(d_str) >= 10:
        try:
            return dt.date.fromisoformat(d_str).strftime("%b %d").upper()
        except ValueError:
            pass
    return "WK"


def build_svg(data: dict[str, Any], sync_label: str) -> str:
    img_b64 = base64.b64encode(BASE_ART_PATH.read_bytes()).decode("ascii")

    weather = data.get("weather", {})
    w_temp = int(round(float(weather.get("temp_c", 23))))
    w_track = escape(str(weather.get("track", "DRY")).upper())
    track_col = "#00e676" if w_track == "DRY" else "#ffd600"
    weather_str = f"BLR {w_temp}°C · {w_track}"
    dot_cx = 928 - round(len(weather_str) * 9.0) - 12

    total_c = int(data.get("total_contributions", 787))
    last_30 = int(data.get("last_30_days", 295))
    cur_streak = int(data.get("current_streak", 4))
    best_streak = int(data.get("longest_streak", 13))
    last_7 = int(data.get("last_7_days", 0))

    weeks = (data.get("weeks") or [])[-26:]
    while len(weeks) < 26:
        weeks.insert(0, {"contributionDays": [{"date": "", "contributionCount": 0}]})
    wtotals = [sum(int(d.get("contributionCount", 0)) for d in wk.get("contributionDays", [])) for wk in weeks]
    max_w = max(wtotals + [1])
    peak_i = max(range(len(wtotals)), key=lambda i: wtotals[i])
    peak_val = wtotals[peak_i]
    peak_date = escape(week_label(weeks[peak_i]))

    # Plot coordinates inside Row 2
    gx0, gx1 = 351.0, 928.0
    gy0, gy1 = 335.0, 409.0
    gw, gh = gx1 - gx0, gy1 - gy0

    pts: list[tuple[float, float]] = []
    for i, val in enumerate(wtotals):
        px = gx0 + (i / max(1, len(wtotals) - 1)) * gw
        py = gy1 - (val / max_w) * gh
        pts.append((px, py))

    line_d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    area_d = f"M {gx0:.1f} {gy1:.1f} L " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts) + f" L {gx1:.1f} {gy1:.1f} Z"
    pk_x, pk_y = pts[peak_i]

    # Month ticks aligned cleanly under 26-week axis
    month_svg: list[str] = []
    last_mx = -999.0
    last_mlbl = ""
    for i, wk in enumerate(weeks):
        days = wk.get("contributionDays") or []
        d_str = days[0].get("date", "") if days else ""
        m_lbl = ""
        if len(d_str) >= 7:
            try:
                m_lbl = dt.date.fromisoformat(d_str).strftime("%b").upper()
            except ValueError:
                pass
        if m_lbl and m_lbl != last_mlbl:
            mx = pts[i][0]
            if mx - last_mx >= 56 and mx <= gx1 - 40:
                month_svg.append(
                    f'<text x="{mx:.1f}" y="427" fill="#7f93b0" font-size="12" font-weight="600" letter-spacing="1.1">{escape(m_lbl)}</text>'
                )
                last_mx = mx
                last_mlbl = m_lbl
    end_days = weeks[-1].get("contributionDays") or []
    end_d = end_days[-1].get("date", "") if end_days else ""
    if len(end_d) >= 7:
        try:
            end_lbl = dt.date.fromisoformat(end_d).strftime("%b").upper()
            if end_lbl != last_mlbl and gx1 - 22 - last_mx >= 44:
                month_svg.append(
                    f'<text x="{gx1:.1f}" y="427" fill="#7f93b0" font-size="12" font-weight="600" letter-spacing="1.1" text-anchor="end">{escape(end_lbl)}</text>'
                )
        except ValueError:
            pass

    # Live deployment probes
    probes = data.get("probes", [])[:2]
    all_ok = all(bool(p.get("ok", True)) for p in probes)
    http_badge = "200 OK" if all_ok else "DEGRADED"
    http_col = "#3cd089" if all_ok else "#ffd600"
    probe_svg: list[str] = []
    for idx, pr in enumerate(probes):
        py = 484 + idx * 26
        ok = bool(pr.get("ok", True))
        pcol = "#00e676" if ok else "#ffd600"
        name = escape(str(pr.get("name", "")))
        lat = pr.get("latency_ms")
        lat_txt = escape(f"{lat}ms" if lat is not None else "OK")
        probe_svg.append(
            f'<circle cx="356" cy="{py - 5}" r="4.2" fill="{pcol}" filter="url(#glow-green)"/>'
            f'<circle cx="356" cy="{py - 5}" r="2" fill="#dcffed"/>'
            f'<text x="369" y="{py}" fill="#f4f7fb" font-size="15" font-weight="600" letter-spacing="0.3">{name}</text>'
            f'<text x="622" y="{py}" fill="{pcol}" font-size="15" font-weight="700" text-anchor="end">{lat_txt}</text>'
        )

    # 90D FIA Pace Sectors with segmented F1 LED meter bars
    sectors = [int(v) for v in (data.get("sectors") or [0, 0, 0])[:3]]
    scols = sector_colors(sectors)
    max_sec = max(sectors + [1])
    sec_windows = ("61-90D", "31-60D", "01-30D")
    sector_svg: list[str] = []
    bar_x0, bar_w, bar_h = 746, 130, 9
    for idx, (sval, scol, win_lbl) in enumerate(zip(sectors, scols, sec_windows)):
        cy = 483 + idx * 24
        fill_w = max(4, round((sval / max_sec) * bar_w)) if sval > 0 else 0
        glow_id = "glow-purple" if scol == "#b44cff" else ("glow-green" if scol == "#00e676" else "glow-yellow")
        notches = "".join(
            f'<rect x="{bar_x0 + nx}" y="{cy - 10}" width="2" height="{bar_h + 2}" fill="#05080f"/>'
            for nx in range(11, bar_w, 11)
        )
        fill_el = (
            f'<rect x="{bar_x0}" y="{cy - 9}" width="{fill_w}" height="{bar_h}" rx="2" fill="{scol}" filter="url(#{glow_id})"/>'
            if fill_w > 0 else ""
        )
        sector_svg.append(
            f'<text x="658" y="{cy}" fill="{scol}" font-size="14.5" font-weight="800">S{idx + 1}</text>'
            f'<text x="684" y="{cy}" fill="#8598b3" font-size="12" font-weight="600">{win_lbl}</text>'
            f'<rect x="{bar_x0}" y="{cy - 9}" width="{bar_w}" height="{bar_h}" rx="2" fill="#161f2e"/>'
            f'{fill_el}'
            f'{notches}'
            f'<text x="928" y="{cy}" fill="{scol}" font-size="14.5" font-weight="700" text-anchor="end">{sval}</text>'
        )

    # 13 Brow shift LEDs (4 Green, 5 Red, 4 Redline Purple)
    lit_leds = max(1, min(13, round((last_30 / 280.0) * 13)))
    brow_svg: list[str] = []
    for i, (lx, ly) in enumerate(BROW_LEDS):
        if i < 4:
            grad_id, body_col, core_col, anim_cls = "led-green", "#00e676", "#dcffed", ""
        elif i < 9:
            grad_id, body_col, core_col, anim_cls = "led-red", "#ff1744", "#ffe4ea", ""
        else:
            grad_id, body_col, core_col, anim_cls = "led-purple", "#c054ff", "#f6e5ff", " anim led-redline"

        if i < lit_leds:
            brow_svg.append(
                f'<g class="{anim_cls.strip()}">'
                f'<circle cx="{lx}" cy="{ly}" r="18" fill="url(#{grad_id})"/>'
                f'<circle cx="{lx}" cy="{ly}" r="8.2" fill="{body_col}" opacity="0.95"/>'
                f'<circle cx="{lx - 2.3}" cy="{ly - 2.3}" r="2.4" fill="{core_col}" opacity="0.92"/>'
                f'</g>'
            )
        else:
            brow_svg.append(
                f'<circle cx="{lx}" cy="{ly}" r="8.2" fill="#080b11" opacity="0.48"/>'
            )

    # 6 Side FIA marshaling LEDs
    m_grad = "led-green" if last_7 > 0 else "led-yellow"
    m_col = "#00e676" if last_7 > 0 else "#ffd600"
    m_core = "#dcffed" if last_7 > 0 else "#fff8d6"
    side_svg: list[str] = []
    for sx, sy in SIDE_LEDS:
        side_svg.append(
            f'<g class="anim led-marshal">'
            f'<circle cx="{sx}" cy="{sy}" r="19" fill="url(#{m_grad})"/>'
            f'<circle cx="{sx}" cy="{sy}" r="9.0" fill="{m_col}" opacity="0.92"/>'
            f'<circle cx="{sx - 2.5}" cy="{sy - 2.5}" r="2.6" fill="{m_core}" opacity="0.90"/>'
            f'</g>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="A V Ranganath — Ferrari #44 F1 Steering Wheel Live Engineering Telemetry">
  <defs>
    <clipPath id="outer-clip">
      <rect x="0" y="0" width="{W}" height="{H}" rx="16" ry="16"/>
    </clipPath>
    <clipPath id="oled-clip">
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="{OLED_W}" height="{OLED_H}" rx="{OLED_RX}" ry="{OLED_RX}"/>
    </clipPath>
    <clipPath id="plot-clip">
      <rect x="{gx0:.0f}" y="{gy0 - 6:.0f}" width="{gw:.0f}" height="{gh + 12:.0f}"/>
    </clipPath>

    <!-- Recessed OLED Bezel Inset Shadows -->
    <linearGradient id="inset-top" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#000000" stop-opacity="0.92"/>
      <stop offset="40%" stop-color="#000000" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="inset-left" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#000000" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="inset-right" x1="1" y1="0" x2="0" y2="0">
      <stop offset="0%" stop-color="#000000" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="inset-bottom" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0%" stop-color="#000000" stop-opacity="0.78"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>

    <!-- Coated Anti-Glare OLED Glass Sheen -->
    <linearGradient id="glass-sheen" x1="0" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.045"/>
      <stop offset="38%" stop-color="#ffffff" stop-opacity="0.014"/>
      <stop offset="46%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>

    <!-- Subtle OLED Micro-Scanlines -->
    <pattern id="oled-scanlines" width="4" height="2" patternUnits="userSpaceOnUse">
      <rect x="0" y="0" width="4" height="1" fill="#000000" fill-opacity="0.16"/>
    </pattern>

    <!-- Waveform Area Fill & Animated Telemetry Scan Beam -->
    <linearGradient id="area-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e8002d" stop-opacity="0.38"/>
      <stop offset="100%" stop-color="#e8002d" stop-opacity="0.02"/>
    </linearGradient>
    <linearGradient id="scan-beam" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ff1744" stop-opacity="0"/>
      <stop offset="78%" stop-color="#ff1744" stop-opacity="0.14"/>
      <stop offset="96%" stop-color="#ff5277" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.85"/>
    </linearGradient>

    <!-- Emissive Optical Bloom Filters -->
    <filter id="glow-red" x="-20%" y="-30%" width="140%" height="160%">
      <feGaussianBlur stdDeviation="2.6" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="glow-green" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.2" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="glow-purple" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.4" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="glow-yellow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.0" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>

    <!-- Hardware LED Chromatic Bloom Gradients -->
    <radialGradient id="led-green" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#00ff88" stop-opacity="0.95"/>
      <stop offset="48%" stop-color="#00e676" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#00e676" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="led-red" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#ff2e55" stop-opacity="0.95"/>
      <stop offset="48%" stop-color="#e8002d" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#e8002d" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="led-purple" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#d275ff" stop-opacity="0.95"/>
      <stop offset="48%" stop-color="#b44cff" stop-opacity="0.58"/>
      <stop offset="100%" stop-color="#b44cff" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="led-yellow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#ffe14d" stop-opacity="0.95"/>
      <stop offset="48%" stop-color="#ffd600" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#ffd600" stop-opacity="0"/>
    </radialGradient>

    <style>
      text {{
        font-family: {MONO_FONT};
        text-rendering: geometricPrecision;
      }}
      .scan-group {{
        animation: scanSweep 6.5s linear infinite;
      }}
      .led-redline {{
        animation: redlinePulse 1.1s ease-in-out infinite;
      }}
      .led-marshal {{
        animation: marshalPulse 2.4s ease-in-out infinite;
      }}
      .live-dot {{
        animation: liveBlink 2.0s ease-in-out infinite;
      }}
      @keyframes scanSweep {{
        0% {{ transform: translateX(-56px); opacity: 0; }}
        8% {{ opacity: 1; }}
        92% {{ opacity: 1; }}
        100% {{ transform: translateX({gw + 10:.0f}px); opacity: 0; }}
      }}
      @keyframes redlinePulse {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.42; }}
      }}
      @keyframes marshalPulse {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.65; }}
      }}
      @keyframes liveBlink {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      @media (prefers-reduced-motion: reduce) {{
        .anim {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#outer-clip)">
    <!-- Base Studio Macro Photograph -->
    <image href="data:image/jpeg;base64,{img_b64}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="none"/>

    <!-- OLED Screen Layer (recessed physically behind carbon bezel) -->
    <g clip-path="url(#oled-clip)">
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="{OLED_W}" height="{OLED_H}" fill="#05080f"/>

      <!-- Header Strip -->
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="{OLED_W}" height="43" fill="#0b111d"/>
      <rect x="348" y="185" width="3.5" height="19" rx="1.5" fill="#e8002d"/>
      <line x1="{OLED_X0}" y1="216" x2="{OLED_X1}" y2="216" stroke="#1c2a3f" stroke-width="1"/>
      <text x="360" y="200" fill="#f5f8fc" font-size="17" font-weight="700" letter-spacing="1.2">A V RANGANATH<tspan fill="#f5d033" dx="9">#44</tspan></text>

      <circle cx="{dot_cx}" cy="195" r="4.2" fill="{track_col}" class="anim live-dot" filter="url(#glow-green)"/>
      <text x="928" y="200" fill="#9eb0c9" font-size="14" font-weight="700" letter-spacing="0.8" text-anchor="end">BLR {w_temp}°C · <tspan fill="{track_col}">{w_track}</tspan></text>

      <!-- Row 1: 3-Column Hero Digital Telemetry -->
      <line x1="536" y1="224" x2="536" y2="292" stroke="#162133" stroke-width="1"/>
      <line x1="742" y1="224" x2="742" y2="292" stroke="#162133" stroke-width="1"/>
      <line x1="{OLED_X0}" y1="300" x2="{OLED_X1}" y2="300" stroke="#1c2a3f" stroke-width="1"/>

      <text x="351" y="238" fill="#8598b3" font-size="12.5" font-weight="600" letter-spacing="1.0">COMMITS · 1Y</text>
      <text x="351" y="283" fill="#ffffff" font-size="38" font-weight="800" letter-spacing="-0.5">{total_c}</text>

      <text x="556" y="238" fill="#8598b3" font-size="12.5" font-weight="600" letter-spacing="1.0">LAST 30 DAYS</text>
      <text x="556" y="283" fill="#00e676" font-size="38" font-weight="800" letter-spacing="-0.5" filter="url(#glow-green)">+{last_30}</text>

      <text x="762" y="238" fill="#8598b3" font-size="12.5" font-weight="600" letter-spacing="1.0">STREAK</text>
      <text x="762" y="283" fill="#ffffff" font-size="38" font-weight="800" letter-spacing="-0.5">{cur_streak}D</text>
      <text x="928" y="281" fill="#b5c4da" font-size="13.5" font-weight="700" text-anchor="end">BEST {best_streak}D</text>

      <!-- Row 2: 26-Week Commit Waveform -->
      <line x1="{OLED_X0}" y1="436" x2="{OLED_X1}" y2="436" stroke="#1c2a3f" stroke-width="1"/>
      <text x="351" y="322" fill="#eef3fa" font-size="13.5" font-weight="700" letter-spacing="0.9">GITHUB COMMITS · 26 WEEKS</text>
      <text x="928" y="322" fill="#c77dff" font-size="13.5" font-weight="700" letter-spacing="0.6" text-anchor="end">PEAK {peak_val}/WK · {peak_date}</text>

      <line x1="{gx0:.0f}" y1="{gy0:.0f}" x2="{gx1:.0f}" y2="{gy0:.0f}" stroke="#172233" stroke-width="1" stroke-dasharray="4 5"/>
      <line x1="{gx0:.0f}" y1="{(gy0 + gy1) / 2:.0f}" x2="{gx1:.0f}" y2="{(gy0 + gy1) / 2:.0f}" stroke="#172233" stroke-width="1" stroke-dasharray="4 5"/>
      <line x1="{gx0:.0f}" y1="{gy1:.0f}" x2="{gx1:.0f}" y2="{gy1:.0f}" stroke="#202f46" stroke-width="1"/>

      <path d="{area_d}" fill="url(#area-grad)"/>
      <path d="{line_d}" fill="none" stroke="#ff1a45" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round" filter="url(#glow-red)"/>

      <!-- Animated Telemetry Scan Beam -->
      <g clip-path="url(#plot-clip)">
        <g class="anim scan-group">
          <rect x="{gx0:.0f}" y="{gy0:.0f}" width="48" height="{gh:.0f}" fill="url(#scan-beam)"/>
        </g>
      </g>

      <!-- Peak Node Marker -->
      <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="6.5" fill="#b44cff" opacity="0.45" filter="url(#glow-purple)"/>
      <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="3.8" fill="#c77dff"/>
      <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="1.6" fill="#ffffff"/>

      {"".join(month_svg)}

      <!-- Row 3: Split Cockpit Footer -->
      <line x1="640" y1="444" x2="640" y2="{OLED_Y1 - 8}" stroke="#162133" stroke-width="1"/>

      <text x="351" y="457" fill="#8598b3" font-size="12" font-weight="600" letter-spacing="1.0">LIVE DEPLOYMENTS</text>
      <text x="622" y="457" fill="{http_col}" font-size="12" font-weight="700" letter-spacing="0.8" text-anchor="end">{http_badge}</text>
      {"".join(probe_svg)}
      <text x="351" y="534" fill="#687c99" font-size="11.5" font-weight="600" letter-spacing="0.6">{escape(sync_label)}</text>

      <text x="658" y="457" fill="#8598b3" font-size="12" font-weight="600" letter-spacing="1.0">90D SECTORS</text>
      <text x="928" y="457" fill="#8598b3" font-size="12" font-weight="600" letter-spacing="1.0" text-anchor="end">COMMITS</text>
      {"".join(sector_svg)}

      <!-- Recessed OLED Glass Realism Overlay -->
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="{OLED_W}" height="{OLED_H}" fill="url(#oled-scanlines)" opacity="0.45" pointer-events="none"/>
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="{OLED_W}" height="18" fill="url(#inset-top)" pointer-events="none"/>
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="12" height="{OLED_H}" fill="url(#inset-left)" pointer-events="none"/>
      <rect x="{OLED_X1 - 12}" y="{OLED_Y0}" width="12" height="{OLED_H}" fill="url(#inset-right)" pointer-events="none"/>
      <rect x="{OLED_X0}" y="{OLED_Y1 - 10}" width="{OLED_W}" height="10" fill="url(#inset-bottom)" pointer-events="none"/>
      <rect x="{OLED_X0}" y="{OLED_Y0}" width="{OLED_W}" height="{OLED_H}" fill="url(#glass-sheen)" pointer-events="none"/>
      <rect x="{OLED_X0 + 0.5}" y="{OLED_Y0 + 0.5}" width="{OLED_W - 1}" height="{OLED_H - 1}" rx="{OLED_RX}" fill="none" stroke="#2c3f5e" stroke-opacity="0.38" stroke-width="1" pointer-events="none"/>
    </g>

    <!-- Physical Illuminated Brow Shift LEDs & Side FIA Marshaling LEDs -->
    {"".join(brow_svg)}
    {"".join(side_svg)}
  </g>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" ry="16" fill="none" stroke="#1f2937" stroke-opacity="0.55" stroke-width="1"/>
</svg>
'''


def main() -> None:
    if not BASE_ART_PATH.exists():
        raise FileNotFoundError(f"Missing studio photo base art: {BASE_ART_PATH}")

    data = collect_telemetry()
    now_ist = dt.datetime.now(dt.timezone.utc).astimezone(IST)
    sync_label = f"SYNC {now_ist.strftime('%b %d · %H:%M').upper()} IST"

    svg_text = build_svg(data, sync_label)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_SVG_PATH.write_text(svg_text, encoding="utf-8")
    print(f"Wrote {OUT_SVG_PATH} ({OUT_SVG_PATH.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
