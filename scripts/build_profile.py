#!/usr/bin/env python3
"""Composite live GitHub & engineering telemetry into the Ferrari #44 F1 Steering Wheel.

Uses Python 3 stdlib + Pillow (PIL).
Base artwork: assets/src/wheel-base.png (1376x768 -> 1032x576 grid).
Outputs:
  - assets/wheel-pixel.gif        (26-frame animated loop, 1 frame per week)
  - assets/wheel-pixel-static.png (reduced-motion fallback at peak week)
  - assets/telemetry-cache.json
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
BASE_ART_PATH = ASSETS_DIR / "src" / "wheel-base.png"
CACHE_PATH = ASSETS_DIR / "telemetry-cache.json"
GITHUB_USER = os.environ.get("GITHUB_USER", "AVRanganath")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

W, H = 1032, 576
FRAMES = 26
FRAME_MS = 115

# Exact inner OLED box on 1032x576 grid (clears rounded side bezels & reveals all 6 FIA side LEDs)
OLED_X0, OLED_Y0 = 347, 204
OLED_X1, OLED_Y1 = 685, 403

# Exact 13 physical shift-LED socket centers on 1032x576 brow
BROW_LEDS: tuple[tuple[int, int], ...] = (
    (380, 176), (402, 173), (424, 172), (448, 170),
    (470, 168), (492, 167), (516, 167), (538, 167), (562, 168),
    (584, 170), (607, 172), (629, 174), (652, 176),
)

# Pinned HUD & FIA colors locked into the GIF's 256-color palette so sky dithering never steals them
PINNED_HUD_COLORS: tuple[tuple[int, int, int], ...] = (
    (5, 7, 11),       # OLED black
    (11, 15, 24),     # OLED header dark
    (18, 24, 34),     # Bar track / grid
    (22, 26, 36),     # Smoked unlit LED
    (26, 35, 52),     # Hairline / rim highlight
    (44, 9, 17),      # Waveform area fill
    (120, 32, 52),    # Scrubber vertical line
    (232, 0, 45),     # Ferrari Rosso Corsa
    (255, 235, 240),  # Playhead hot core
    (180, 76, 255),   # FIA Purple (Session Best)
    (248, 228, 255),  # Purple LED core
    (102, 42, 156),   # Purple LED dim
    (0, 230, 118),    # FIA Green (Personal Best / OK)
    (200, 255, 225),  # Green LED core
    (18, 86, 48),     # Green LED dim
    (72, 168, 120),   # Soft green label
    (255, 214, 0),    # FIA Yellow
    (245, 208, 51),   # Giallo Modena
    (245, 247, 250),  # Crisp white
    (176, 186, 202),  # Silver
    (124, 136, 154),  # Steel muted
    (96, 108, 126),   # Slate muted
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

FONT_5X7: dict[str, tuple[str, ...]] = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01111", "10000", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "10010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10011", "10101", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "10000", "11110", "00001", "00001", "11110"),
    "6": ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    "·": ("00000", "00000", "00000", "00100", "00000", "00000", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "#": ("01010", "01010", "11111", "01010", "11111", "01010", "01010"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}

FONT_3X5: dict[str, tuple[str, ...]] = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "001", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
    "+": ("000", "010", "111", "010", "000"),
    "-": ("000", "000", "111", "000", "000"),
    ".": ("000", "000", "000", "000", "010"),
    ":": ("000", "010", "000", "010", "000"),
    "·": ("000", "000", "010", "000", "000"),
    "/": ("001", "001", "010", "100", "100"),
    "(": ("010", "100", "100", "100", "010"),
    ")": ("010", "001", "001", "001", "010"),
    "A": ("010", "101", "111", "101", "101"),
    "B": ("110", "101", "110", "101", "110"),
    "C": ("111", "100", "100", "100", "111"),
    "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"),
    "F": ("111", "100", "110", "100", "100"),
    "G": ("111", "100", "101", "101", "111"),
    "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"),
    "J": ("001", "001", "001", "101", "111"),
    "K": ("101", "101", "110", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "M": ("101", "111", "111", "101", "101"),
    "N": ("110", "101", "101", "101", "101"),
    "O": ("111", "101", "101", "101", "111"),
    "P": ("111", "101", "111", "100", "100"),
    "R": ("110", "101", "110", "101", "101"),
    "S": ("111", "100", "111", "001", "111"),
    "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "W": ("101", "101", "111", "111", "101"),
    "X": ("101", "101", "010", "101", "101"),
    "Y": ("101", "101", "010", "010", "010"),
    "Z": ("111", "001", "010", "100", "111"),
    " ": ("000", "000", "000", "000", "000"),
}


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
                "User-Agent": "AVRanganath-PixelWheel/1.0",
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
            url, headers={"User-Agent": "AVRanganath-PixelWheel/1.0"}, method=method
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
            WEATHER_URL, headers={"User-Agent": "AVRanganath-PixelWheel/1.0"}, method="GET"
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


def draw_bitmap_text(
    px: Any,
    text: str,
    x0: int,
    y0: int,
    color: tuple[int, int, int],
    font: dict[str, tuple[str, ...]],
    glyph_w: int,
    advance: int,
    align: str = "left",
    scale: int = 1,
) -> int:
    text = text.upper()
    step = advance * scale
    total_w = max(0, len(text) * step - (advance - glyph_w) * scale)
    sx = x0 if align == "left" else (x0 - total_w if align == "right" else x0 - total_w // 2)
    for idx, ch in enumerate(text):
        glyph = font.get(ch)
        if not glyph:
            continue
        gx = sx + idx * step
        for r, row in enumerate(glyph):
            for c, bit in enumerate(row):
                if bit == "1":
                    for dy in range(scale):
                        for dx in range(scale):
                            x, y = gx + c * scale + dx, y0 + r * scale + dy
                            if 0 <= x < W and 0 <= y < H:
                                px[x, y] = color
    return sx + total_w


def draw_5x7(
    px: Any, text: str, x0: int, y0: int, color: tuple[int, int, int], align: str = "left", scale: int = 1
) -> int:
    return draw_bitmap_text(px, text, x0, y0, color, FONT_5X7, 5, 6, align=align, scale=scale)


def draw_3x5(
    px: Any, text: str, x0: int, y0: int, color: tuple[int, int, int], align: str = "left", scale: int = 1
) -> int:
    return draw_bitmap_text(px, text, x0, y0, color, FONT_3X5, 3, 4, align=align, scale=scale)


def sector_colors(values: list[int]) -> list[tuple[int, int, int]]:
    indexed = sorted(enumerate(values), key=lambda x: (-x[1], -x[0]))
    palette = [(180, 76, 255), (0, 230, 118), (255, 214, 0)]
    out = [(255, 214, 0)] * len(values)
    for rank, (orig_idx, _) in enumerate(indexed):
        out[orig_idx] = palette[min(rank, 2)]
    return out


def prepare_base_image() -> Image.Image:
    base = Image.open(BASE_ART_PATH).convert("RGB")
    if base.size != (W, H):
        base = base.resize((W, H), Image.Resampling.LANCZOS)
    return base


def build_pinned_palette(base_img: Image.Image) -> Image.Image:
    """Reserve exact palette slots for FIA/HUD colors so sky dithering never alters them."""
    n_pinned = len(PINNED_HUD_COLORS)
    n_base = 256 - n_pinned
    base_q = base_img.quantize(colors=n_base, method=Image.Quantize.MEDIANCUT)
    raw_pal = list(base_q.getpalette()[: n_base * 3])
    while len(raw_pal) < n_base * 3:
        raw_pal.extend([0, 0, 0])
    for r, g, b in PINNED_HUD_COLORS:
        raw_pal.extend([r, g, b])
    master = Image.new("P", (1, 1))
    master.putpalette(raw_pal)
    return master


def week_label(wk: dict[str, Any]) -> str:
    days = wk.get("contributionDays") or []
    d_str = days[0].get("date", "") if days else ""
    if len(d_str) >= 10:
        try:
            return dt.date.fromisoformat(d_str).strftime("%b %d").upper()
        except ValueError:
            pass
    return "WK"


def render_frame(
    frame_idx: int,
    base_img: Image.Image,
    data: dict[str, Any],
    sync_label: str,
) -> Image.Image:
    img = base_img.copy()
    px = img.load()
    draw = ImageDraw.Draw(img)

    # 1. Pitch-Black OLED Interior + Subtle 1px Top-Left Glass Rim
    draw.rectangle([OLED_X0, OLED_Y0, OLED_X1, OLED_Y1], fill=(5, 7, 11))

    # Top OLED Header Bar (y=204..224)
    draw.rectangle([OLED_X0, OLED_Y0, OLED_X1, OLED_Y0 + 20], fill=(11, 15, 24))
    draw.line([(OLED_X0, OLED_Y0), (OLED_X1, OLED_Y0)], fill=(26, 35, 52), width=1)
    draw.line([(OLED_X0, OLED_Y0), (OLED_X0, OLED_Y1)], fill=(18, 24, 34), width=1)
    draw.line([(OLED_X0, OLED_Y0 + 20), (OLED_X1, OLED_Y0 + 20)], fill=(26, 35, 52), width=1)
    end_name = draw_5x7(px, "A V RANGANATH", OLED_X0 + 8, OLED_Y0 + 7, (245, 247, 250), align="left")
    draw_5x7(px, "#44", end_name + 7, OLED_Y0 + 7, (245, 208, 51), align="left")

    weather = data.get("weather", {})
    w_temp = int(round(float(weather.get("temp_c", 23))))
    w_track = str(weather.get("track", "DRY"))
    t_col = (0, 230, 118) if w_track == "DRY" else (255, 214, 0)
    led_col = (0, 230, 118) if (frame_idx // 4) % 2 == 0 else (18, 86, 48)
    draw.rectangle([OLED_X1 - 83, OLED_Y0 + 9, OLED_X1 - 80, OLED_Y0 + 12], fill=led_col)
    draw_5x7(px, f"BLR {w_temp}C", OLED_X1 - 31, OLED_Y0 + 7, (176, 186, 202), align="right")
    draw_5x7(px, w_track, OLED_X1 - 8, OLED_Y0 + 7, t_col, align="right")

    # 2. ROW 1: 3-Column Clear GitHub Metrics (y=225..261)
    r1_y0, r1_y1 = OLED_Y0 + 21, OLED_Y0 + 57
    draw.line([(OLED_X0, r1_y1), (OLED_X1, r1_y1)], fill=(26, 35, 52), width=1)
    draw.line([(OLED_X0 + 112, r1_y0 + 2), (OLED_X0 + 112, r1_y1 - 2)], fill=(18, 24, 34), width=1)
    draw.line([(OLED_X0 + 224, r1_y0 + 2), (OLED_X0 + 224, r1_y1 - 2)], fill=(18, 24, 34), width=1)

    total_c = int(data.get("total_contributions", 785))
    last_30 = int(data.get("last_30_days", 293))
    cur_streak = int(data.get("current_streak", 3))
    best_streak = int(data.get("longest_streak", 13))

    draw_3x5(px, "COMMITS (1Y)", OLED_X0 + 8, r1_y0 + 4, (124, 136, 154), align="left")
    draw_5x7(px, f"{total_c}", OLED_X0 + 8, r1_y0 + 14, (245, 247, 250), align="left", scale=2)

    draw_3x5(px, "LAST 30 DAYS", OLED_X0 + 120, r1_y0 + 4, (124, 136, 154), align="left")
    draw_5x7(px, f"+{last_30}", OLED_X0 + 120, r1_y0 + 14, (0, 230, 118), align="left", scale=2)

    draw_3x5(px, "CURRENT STREAK", OLED_X0 + 232, r1_y0 + 4, (124, 136, 154), align="left")
    draw_5x7(px, f"{cur_streak}D", OLED_X0 + 232, r1_y0 + 14, (245, 247, 250), align="left", scale=2)
    draw_5x7(px, f"BEST {best_streak}D", OLED_X1 - 8, r1_y0 + 21, (176, 186, 202), align="right")

    # 3. ROW 2: Full-Width 26-Week GitHub Commit Telemetry Graph + Live Scrubber
    r2_y0, r2_y1 = OLED_Y0 + 58, OLED_Y0 + 137
    draw.line([(OLED_X0, r2_y1), (OLED_X1, r2_y1)], fill=(26, 35, 52), width=1)

    weeks = (data.get("weeks") or [])[-26:]
    while len(weeks) < 26:
        weeks.insert(0, {"contributionDays": [{"date": "", "contributionCount": 0}]})
    wtotals = [sum(int(d.get("contributionCount", 0)) for d in wk.get("contributionDays", [])) for wk in weeks]
    max_w = max(wtotals + [1])
    peak_i = max(range(len(wtotals)), key=lambda i: wtotals[i])

    # Scrubber tracks frame index across the 26 weeks!
    scrub_i = frame_idx % len(wtotals)
    scrub_val = wtotals[scrub_i]
    scrub_lbl = week_label(weeks[scrub_i])
    if scrub_i == peak_i:
        scrub_col = (180, 76, 255)
    elif scrub_val >= 40:
        scrub_col = (0, 230, 118)
    else:
        scrub_col = (176, 186, 202)

    draw_5x7(px, "GITHUB COMMITS · 26 WEEKS", OLED_X0 + 8, r2_y0 + 5, (245, 247, 250), align="left")
    draw_3x5(px, f"{scrub_lbl} · {scrub_val}/WK", OLED_X1 - 8, r2_y0 + 6, scrub_col, align="right")

    gx0, gx1 = OLED_X0 + 8, OLED_X1 - 8
    gy0, gy1 = r2_y0 + 17, r2_y0 + 64
    gw, gh = gx1 - gx0, gy1 - gy0

    for gy in (gy0, gy0 + gh // 2):
        for dx in range(gx0, gx1, 6):
            draw.line([(dx, gy), (min(gx1, dx + 2), gy)], fill=(18, 24, 34))
    draw.line([(gx0, gy1), (gx1, gy1)], fill=(26, 35, 52))

    wpts: list[tuple[int, int]] = []
    for i, val in enumerate(wtotals):
        wx = gx0 + round((i / max(1, len(wtotals) - 1)) * gw)
        wy = gy1 - round((val / max_w) * gh)
        wpts.append((wx, wy))

    draw.polygon([(gx0, gy1)] + wpts + [(gx1, gy1)], fill=(44, 9, 17))
    draw.line([(gx0, gy1), (gx1, gy1)], fill=(26, 35, 52))

    for i in range(len(wpts) - 1):
        draw.line([wpts[i], wpts[i + 1]], fill=(232, 0, 45), width=2)

    # Peak marker
    pk_x, pk_y = wpts[peak_i]
    draw.rectangle([pk_x - 2, pk_y - 2, pk_x + 2, pk_y + 2], fill=(180, 76, 255))
    px[pk_x, pk_y] = (245, 247, 250)

    # Active Scrubber Playhead snapped cleanly onto week scrub_i
    sc_x, sc_y = wpts[scrub_i]
    for sy in range(gy0, gy1 + 1, 2):
        px[sc_x, sy] = (120, 32, 52)
    draw.rectangle([sc_x - 2, sc_y - 2, sc_x + 2, sc_y + 2], fill=scrub_col)
    px[sc_x, sc_y] = (255, 235, 240)

    # X-axis month ticks from actual GitHub week start dates
    last_mx = -999
    last_mlbl = ""
    for i, wk in enumerate(weeks):
        days = wk.get("contributionDays") or []
        d_str = days[0].get("date", "") if days else ""
        if len(d_str) >= 7:
            try:
                m_lbl = dt.date.fromisoformat(d_str).strftime("%b").upper()
            except ValueError:
                m_lbl = ""
        else:
            m_lbl = ""
        if m_lbl and m_lbl != last_mlbl:
            mx = wpts[i][0]
            if mx - last_mx >= 38 and mx <= gx1 - 24:
                draw_3x5(px, m_lbl, mx, gy1 + 5, (124, 136, 154), align="left")
                last_mx = mx
                last_mlbl = m_lbl
    end_days = weeks[-1].get("contributionDays") or []
    end_d = end_days[-1].get("date", "") if end_days else ""
    if len(end_d) >= 7:
        try:
            end_lbl = dt.date.fromisoformat(end_d).strftime("%b").upper()
            if end_lbl != last_mlbl and gx1 - 12 - last_mx >= 28:
                draw_3x5(px, end_lbl, gx1, gy1 + 5, (124, 136, 154), align="right")
        except ValueError:
            pass

    # 4. ROW 3: Split Bottom Panel (y=342..402)
    r3_y0 = OLED_Y0 + 138
    split_x = OLED_X0 + 178
    draw.line([(split_x, r3_y0 + 3), (split_x, OLED_Y1 - 3)], fill=(18, 24, 34), width=1)

    # Left Half: LIVE DEPLOYMENTS + Real Sync Timestamp
    draw_3x5(px, "LIVE DEPLOYMENTS", OLED_X0 + 8, r3_y0 + 5, (124, 136, 154), align="left")
    draw_3x5(px, "HTTP 200", split_x - 8, r3_y0 + 5, (72, 168, 120), align="right")

    probes = data.get("probes", [])[:2]
    for idx, pr in enumerate(probes):
        py = r3_y0 + 17 + idx * 14
        ok = bool(pr.get("ok", True))
        pcol = (0, 230, 118) if ok else (255, 214, 0)
        lat = pr.get("latency_ms")
        lat_txt = f"{lat}MS" if lat is not None else "OK"
        draw.rectangle([OLED_X0 + 8, py + 2, OLED_X0 + 10, py + 4], fill=pcol)
        draw_5x7(px, str(pr.get("name", "")).upper(), OLED_X0 + 15, py, (245, 247, 250), align="left")
        draw_5x7(px, lat_txt, split_x - 8, py, pcol, align="right")

    draw_3x5(px, sync_label, OLED_X0 + 8, OLED_Y1 - 8, (96, 108, 126), align="left")

    # Right Half: 90D FIA PACE SECTORS (true pinned FIA Purple / Green / Yellow!)
    sx0 = split_x + 9
    sx1 = OLED_X1 - 8
    draw_3x5(px, "90D SECTORS", sx0, r3_y0 + 5, (124, 136, 154), align="left")
    draw_3x5(px, "COMMITS", sx1, r3_y0 + 5, (124, 136, 154), align="right")

    sectors = [int(v) for v in (data.get("sectors") or [0, 0, 0])[:3]]
    scols = sector_colors(sectors)
    max_sec = max(sectors + [1])
    sec_windows = ("61-90D", "31-60D", "01-30D")
    for idx, (sval, scol, win_lbl) in enumerate(zip(sectors, scols, sec_windows)):
        cy = r3_y0 + 17 + idx * 14
        draw_5x7(px, f"S{idx + 1}", sx0, cy, scol, align="left")
        draw_3x5(px, win_lbl, sx0 + 15, cy + 1, (124, 136, 154), align="left")
        bar_x0, bar_w = sx0 + 43, 44
        fill_w = max(2, round((sval / max_sec) * bar_w)) if sval > 0 else 0
        draw.rectangle([bar_x0, cy + 2, bar_x0 + bar_w, cy + 5], fill=(18, 24, 34))
        if fill_w > 0:
            draw.rectangle([bar_x0, cy + 2, bar_x0 + fill_w, cy + 5], fill=scol)
        draw_5x7(px, f"{sval}", sx1, cy, scol, align="right")

    # 5. All 13 Live Brow Shift LEDs driven dynamically by 30-day commit pace
    lit_leds = max(1, min(13, round((last_30 / 280.0) * 13)))
    for i, (lx, ly) in enumerate(BROW_LEDS):
        if i < 4:
            lcol, lcore = (0, 230, 118), (200, 255, 225)
        elif i < 9:
            lcol, lcore = (232, 0, 45), (255, 235, 240)
        else:
            lcol, lcore = (180, 76, 255), (248, 228, 255)

        if i < lit_leds:
            if i >= 9 and (frame_idx // 3) % 2 == 1:
                draw.rectangle([lx - 2, ly - 2, lx + 2, ly + 2], fill=(102, 42, 156))
                px[lx, ly] = (180, 76, 255)
            else:
                draw.rectangle([lx - 2, ly - 2, lx + 2, ly + 2], fill=lcol)
                draw.rectangle([lx - 1, ly - 1, lx + 1, ly + 1], fill=lcore)
        else:
            draw.rectangle([lx - 2, ly - 2, lx + 2, ly + 2], fill=(22, 26, 36))

    # 6. Live Side FIA Marshaling LEDs
    last_7 = int(data.get("last_7_days", 0))
    m_col = (0, 230, 118) if last_7 > 0 else (255, 214, 0)
    m_core = (200, 255, 225) if last_7 > 0 else (245, 247, 250)
    m_bright = (frame_idx // 4) % 2 == 0
    for mx in (340, 691):
        for my in (211, 230, 249):
            if m_bright:
                draw.rectangle([mx - 2, my - 2, mx + 2, my + 2], fill=m_col)
                px[mx, my] = m_core
            else:
                draw.rectangle([mx - 1, my - 1, mx + 1, my + 1], fill=(18, 86, 48) if last_7 > 0 else (96, 108, 126))

    # 7. Live Weather Atmosphere in Upper Twilight Sky
    if w_track in ("WET", "DAMP"):
        for r_i in range(32):
            rx = (r_i * 67 + frame_idx * 15) % W
            ry = (r_i * 29 + frame_idx * 17) % 105
            draw.line([(rx, ry), (rx - 2, ry + 6)], fill=(176, 186, 202), width=1)
    else:
        stars = [(218, 24), (336, 16), (462, 30), (630, 18), (768, 34), (880, 22)]
        for idx, (sx, sy) in enumerate(stars):
            tw = (frame_idx + idx * 3) % 20
            if tw < 10:
                px[sx, sy] = (245, 247, 250)

    return img


def main() -> None:
    if not BASE_ART_PATH.exists():
        raise FileNotFoundError(f"Missing base illustration: {BASE_ART_PATH}")

    data = collect_telemetry()
    base_img = prepare_base_image()
    now_ist = dt.datetime.now(dt.timezone.utc).astimezone(IST)
    sync_label = f"SYNC {now_ist.strftime('%b %d · %H:%M').upper()} IST"

    weeks = (data.get("weeks") or [])[-26:]
    wtotals = [sum(int(d.get("contributionCount", 0)) for d in wk.get("contributionDays", [])) for wk in weeks]
    peak_i = max(range(len(wtotals)), key=lambda i: wtotals[i]) if wtotals else 0

    frames = [render_frame(f, base_img, data, sync_label) for f in range(FRAMES)]

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    static_path = ASSETS_DIR / "wheel-pixel-static.png"
    gif_path = ASSETS_DIR / "wheel-pixel.gif"

    # Static fallback highlights peak week
    frames[peak_i % len(frames)].save(static_path, format="PNG", optimize=True)

    palette_master = build_pinned_palette(base_img)
    pal_frames = [
        fr.quantize(palette=palette_master, dither=Image.Dither.NONE)
        for fr in frames
    ]
    pal_frames[0].save(
        gif_path,
        save_all=True,
        append_images=pal_frames[1:],
        duration=FRAME_MS,
        loop=0,
        optimize=True,
        disposal=1,
    )
    print(f"Wrote {static_path} ({static_path.stat().st_size // 1024} KB)")
    print(f"Wrote {gif_path} ({gif_path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
