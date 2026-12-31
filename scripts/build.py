#!/usr/bin/env python3
"""
PM-CyberSec profile generator — 0xr brand system.

Renders every visual in the profile README as a hand-built, animated SVG
(dark + light themes from the 0xr brand kit), embeds subset fonts so the
cards look identical everywhere, pulls live GitHub telemetry, and rewrites
README.md from data/profile.json.

    python scripts/build.py            # live data if GITHUB_TOKEN is set, else REST/snapshot
    python scripts/build.py --offline  # never touch the network
    python scripts/build.py --mock     # fake calendar for local design previews only
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import io
import json
import os
import random
import re
import sys
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "data/profile.json").read_text(encoding="utf-8"))
SNAP_FILE = ROOT / "data/snapshot.json"
OUT = ROOT / "assets"

# --------------------------------------------------------------------------- themes
# Straight from the 0xr brand kit:
#   dark  = "soc"   (#0b1426 / #111827 / #00ffcc)
#   light = default (#f2f4f6 / #ffffff / #0891b2)
THEMES = {
    "dark": dict(
        name="soc",
        bg="#0b1426", s1="#111827", s2="#152033", s3="#1a2940",
        line="#19303f", line2="#224556",
        ink="#f9fafb", ink2="#94a3b8", ink3="#607d94", ink4="#1c3347",
        g0="#f9fafb", g1="#7f93a8", acc="#00ffcc", inv="#0b1426",
        red="#ff5f57", yellow="#febc2e", ok="#28c840",
        heat=["#122033", "#0f3747", "#0b6670", "#00b8a0", "#00ffcc"],
        star=0.75,
    ),
    "light": dict(
        name="light",
        bg="#f2f4f6", s1="#ffffff", s2="#e9eef3", s3="#e2e8ee",
        line="#d5dce3", line2="#b8c5d2",
        ink="#16212c", ink2="#566574", ink3="#8595a5", ink4="#cfd9e2",
        g0="#16212c", g1="#5d7387", acc="#0891b2", inv="#ffffff",
        red="#ff5f57", yellow="#febc2e", ok="#28c840",
        heat=["#e6edf3", "#b5e2eb", "#5cc4d6", "#18a4bf", "#0891b2"],
        star=0.45,
    ),
}

# --------------------------------------------------------------------------- fonts
FONT_FILES = {
    ("SG", 500): "SpaceGrotesk-500", ("SG", 700): "SpaceGrotesk-700",
    ("JB", 400): "JetBrainsMono-400", ("JB", 700): "JetBrainsMono-700",
}
_tt: dict = {}


def _font(key):
    if key not in _tt:
        _tt[key] = TTFont(ROOT / "fonts" / f"{FONT_FILES[key]}.woff2")
    return _tt[key]


def tw(text: str, fam="SG", weight=500, size=16, ls=0.0) -> float:
    """Exact advance width of text in px using the embedded font metrics."""
    f = _font((fam, weight))
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    w = 0
    for ch in text:
        g = cmap.get(ord(ch)) or cmap.get(ord("?"))
        w += hmtx[g][0]
    return w * size / upm + ls * max(len(text) - 1, 0)


def _subset_b64(key, chars: str) -> str:
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga"]
    opts.name_IDs = []
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    font = TTFont(ROOT / "fonts" / f"{FONT_FILES[key]}.woff2")
    sub.populate(text=chars)
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def fit(text, fam, weight, size, maxw, min_size=18):
    """Largest font size <= size that keeps text inside maxw."""
    while size > min_size and tw(text, fam, weight, size) > maxw:
        size -= 1
    return size


def finalize(w, h, body, css, title, defs=""):
    """Wrap body in an <svg>, embedding only the glyphs actually used."""
    chars = set(" 0123456789")
    for t in re.findall(r">([^<>]+)<", body):
        chars |= set(html.unescape(t))
    chars = "".join(sorted(chars))
    faces = []
    for (fam, wt) in FONT_FILES:
        if f"'{fam}'" in css or f"f-{fam.lower()}{wt}" in body:
            faces.append(
                f"@font-face{{font-family:'{fam}';font-weight:{wt};"
                f"src:url(data:font/woff2;base64,{_subset_b64((fam, wt), chars)}) format('woff2')}}"
            )
    base_css = (
        ".f-sg500{font-family:'SG',sans-serif;font-weight:500}"
        ".f-sg700{font-family:'SG',sans-serif;font-weight:700}"
        ".f-jb400{font-family:'JB',monospace;font-weight:400}"
        ".f-jb700{font-family:'JB',monospace;font-weight:700}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'fill="none" role="img" aria-label="{esc(title)}"><title>{esc(title)}</title>'
        f"<style>{''.join(faces)}{base_css}{css}</style><defs>{defs}</defs>{body}</svg>"
    )


def T(x, y, s, cls="f-sg500", size=16, fill="#fff", anchor="start", ls=0, extra=""):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    l = f' letter-spacing="{ls}"' if ls else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" fill="{fill}"{a}{l} {extra}>{esc(s)}</text>'


EASE = "cubic-bezier(.22,1,.36,1)"
FADEUP = f"@keyframes up{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1;transform:none}}}}.up{{animation:up .9s {EASE} both}}"
BLINK = "@keyframes bl{0%,100%{opacity:1}50%{opacity:.2}}.blink{animation:bl 1.6s ease-in-out infinite}"
PING = ("@keyframes ping{0%{transform:scale(.6);opacity:.55}100%{transform:scale(2.2);opacity:0}}"
        ".ping{transform-box:fill-box;transform-origin:center;animation:ping 1.8s ease-out infinite}")
TWINKLE = "@keyframes tw{0%,100%{opacity:.15}50%{opacity:1}}.tw{animation:tw 3.2s ease-in-out infinite}"


def frame(W, H, c, r=18, fill=None, ticks=True):
    """Card body with hairline border and blueprint corner ticks."""
    out = [f'<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="{r}" fill="{fill or c["s1"]}" stroke="{c["line"]}"/>']
    if ticks:
        k, o = 9, 10
        for (x, y, dx, dy) in ((o, o, 1, 1), (W - o, o, -1, 1), (o, H - o, 1, -1), (W - o, H - o, -1, -1)):
            out.append(f'<path d="M{x} {y+dy*k} V{y} H{x+dx*k}" stroke="{c["ink3"]}" stroke-width="1.2" opacity=".7"/>')
    return "".join(out)


def ticks_box(x, y, w, h, c, k=7, col=None):
    col = col or c["ink3"]
    out = []
    for (px, py, dx, dy) in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
        out.append(f'<path d="M{px} {py+dy*k} V{py} H{px+dx*k}" stroke="{col}" stroke-width="1.4"/>')
    return "".join(out)


def stars(c, n, box, seed, cluster=None, r_max=1.3):
    """Deterministic particle field; a few particles twinkle."""
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    out = []
    for i in range(n):
        if cluster:
            cx, cy, sx, sy = cluster
            x, y = rnd.gauss(cx, sx), rnd.gauss(cy, sy)
            if not (x0 < x < x1 and y0 < y < y1):
                continue
        else:
            x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        r = rnd.uniform(0.35, r_max)
        op = rnd.uniform(0.15, 0.9) * c["star"]
        cls = ' class="tw"' if i % 9 == 0 else ""
        st = f' style="animation-delay:{-rnd.uniform(0,3.2):.2f}s"' if cls else ""
        out.append(f'<circle{cls}{st} cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}" fill="{c["ink"]}" opacity="{op:.2f}"/>')
    return "".join(out)


def grad_defs(c, gid="gt", x2=1, y2=0, c0=None, c1=None):
    return (f'<linearGradient id="{gid}" x1="0" y1="0" x2="{x2}" y2="{y2}">'
            f'<stop offset="0" stop-color="{c0 or c["g0"]}"/><stop offset="1" stop-color="{c1 or c["g1"]}"/></linearGradient>')


# --------------------------------------------------------------------------- glyphs & brand marks
def glyph(kind, x, y, s, c):
    """Line glyphs on a 24-unit grid, ink linework with accent details."""
    I, A = c["ink"], c["acc"]
    G = {
        "detect": f'<circle cx="12" cy="12" r="8.5" stroke="{I}"/><circle cx="12" cy="12" r="4" stroke="{I}"/>'
                  f'<circle cx="12" cy="12" r="1.3" fill="{A}" stroke="none"/>'
                  f'<path d="M12 1.2v2.8M12 20v2.8M1.2 12H4M20 12h2.8" stroke="{A}"/>',
        "respond": f'<path d="M12 2.5l7.5 3v5.5c0 4.6-3 8.3-7.5 10-4.5-1.7-7.5-5.4-7.5-10V5.5z" stroke="{I}"/>'
                   f'<path d="M8.3 12l2.7 2.7 4.8-5.4" stroke="{A}"/>',
        "automate": f'<rect x="2.5" y="9.5" width="5" height="5" rx="1.2" stroke="{I}"/>'
                    f'<rect x="16.5" y="3.5" width="5" height="5" rx="1.2" stroke="{I}"/>'
                    f'<rect x="16.5" y="15.5" width="5" height="5" rx="1.2" stroke="{I}"/>'
                    f'<path d="M7.5 12h4.5M12 12V6h4.5M12 12v6h4.5" stroke="{A}"/>',
        "forensics": f'<circle cx="5" cy="6" r="2.2" stroke="{I}"/><circle cx="19" cy="6" r="2.2" stroke="{I}"/>'
                     f'<circle cx="12" cy="18.5" r="2.2" stroke="{I}"/>'
                     f'<path d="M7.2 6h9.6M6.3 7.8l4.6 8.8M17.7 7.8l-4.6 8.8" stroke="{A}"/>',
        "soar": f'<circle cx="12" cy="12" r="2.7" stroke="{I}"/><circle cx="12" cy="3.6" r="1.9" stroke="{A}"/>'
                f'<circle cx="20.1" cy="16.4" r="1.9" stroke="{A}"/><circle cx="3.9" cy="16.4" r="1.9" stroke="{A}"/>'
                f'<path d="M12 5.6v3.8M13.9 13.4l4.4 2.2M10.1 13.4l-4.4 2.2" stroke="{I}"/>',
        "network": f'<path d="M1.5 12h3.1l2-5.6 3.2 11.2 3.2-14.6 3.2 15 2-9 1.6 3h2.7" stroke="{I}"/>'
                   f'<circle cx="20.5" cy="12" r="1.3" fill="{A}" stroke="none"/>',
        "config": f'<path d="M4 6h16M4 12h16M4 18h16" stroke="{I}"/>'
                  f'<circle cx="9" cy="6" r="2.3" fill="{c["bg"]}" stroke="{A}"/>'
                  f'<circle cx="15" cy="12" r="2.3" fill="{c["bg"]}" stroke="{A}"/>'
                  f'<circle cx="7" cy="18" r="2.3" fill="{c["bg"]}" stroke="{A}"/>',
        "lock": f'<rect x="4.5" y="10.5" width="15" height="10.5" rx="2" stroke="{I}"/>'
                f'<path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" stroke="{I}"/>'
                f'<circle cx="12" cy="16" r="1.5" fill="{A}" stroke="none"/>',
        "terminal": f'<rect x="2.5" y="4" width="19" height="16" rx="2.5" stroke="{I}"/>'
                    f'<path d="M6.5 9l3 3-3 3M12.5 15h5" stroke="{A}"/>',
        "book": f'<path d="M4 4.5h10.5a3 3 0 0 1 3 3V20H7a3 3 0 0 1-3-3z" stroke="{I}"/>'
                f'<path d="M4 17a3 3 0 0 1 3-3h10.5" stroke="{I}"/>'
                f'<path d="M8 8.5h5M8 11.5h3.5" stroke="{A}"/>',
        "eye": f'<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z" stroke="{I}"/>'
               f'<circle cx="12" cy="12" r="3" stroke="{A}"/>',
        "chip": f'<rect x="7" y="7" width="10" height="10" rx="1.5" stroke="{I}"/>'
                f'<path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4" stroke="{A}"/>',
        "code": f'<path d="M8 6l-6 6 6 6M16 6l6 6-6 6" stroke="{I}"/>'
                f'<path d="M13.5 4l-3 16" stroke="{A}"/>',
        "server": f'<rect x="3" y="4" width="18" height="7" rx="2" stroke="{I}"/>'
                  f'<rect x="3" y="13" width="18" height="7" rx="2" stroke="{I}"/>'
                  f'<circle cx="7" cy="7.5" r="1.2" fill="{A}" stroke="none"/>'
                  f'<circle cx="7" cy="16.5" r="1.2" fill="{A}" stroke="none"/>'
                  f'<path d="M11 7.5h6M11 16.5h6" stroke="{I}" opacity=".55"/>',
        "layers": f'<path d="M12 2.5l9 5-9 5-9-5z" stroke="{I}"/>'
                  f'<path d="M3.5 12l8.5 4.7 8.5-4.7M3.5 16.5l8.5 4.7 8.5-4.7" stroke="{A}"/>',
        "spark": f'<path d="M11 3l1.7 5 5 1.7-5 1.7L11 16.4l-1.7-5-5-1.7 5-1.7z" stroke="{I}"/>'
                 f'<path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" stroke="{A}"/>',
    }
    k = s / 24
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({k:.4f})" fill="none" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round">{G[kind]}</g>')


FLASK_INK = ("M4 0h8v1h-8zM5 1h1v1h-1zM10 1h1v1h-1zM5 2h1v1h-1zM10 2h1v1h-1zM5 3h1v1h-1zM10 3h1v1h-1z"
             "M4 4h1v1h-1zM11 4h1v1h-1zM3 5h1v1h-1zM12 5h1v1h-1zM2 6h1v1h-1zM13 6h1v1h-1zM1 7h1v1h-1zM14 7h1v1h-1z"
             "M0 8h1v1h-1zM15 8h1v1h-1zM0 9h1v1h-1zM15 9h1v1h-1zM0 10h1v1h-1zM15 10h1v1h-1z"
             "M0 11h1v1h-1zM15 11h1v1h-1zM0 12h1v1h-1zM15 12h1v1h-1zM0 13h1v1h-1zM15 13h1v1h-1z"
             "M1 14h14v1h-14zM4 9h3v1h-3zM4 10h1v1h-1zM6 10h1v1h-1zM4 11h1v1h-1zM6 11h1v1h-1z"
             "M4 12h1v1h-1zM6 12h1v1h-1zM4 13h3v1h-3z")
FLASK_LIQ = "M1 8h14v1h-14zM1 9h14v1h-14zM1 10h14v1h-14zM1 11h14v1h-14zM1 12h14v1h-14zM1 13h14v1h-14z"
FLASK_ACC = ("M7 4h1v1h-1zM9 6h1v1h-1zM7 2h1v1h-1zM9 9h1v1h-1zM11 9h1v1h-1zM9 10h1v1h-1zM11 10h1v1h-1z"
             "M10 11h1v1h-1zM9 12h1v1h-1zM11 12h1v1h-1zM9 13h1v1h-1zM11 13h1v1h-1z")


def pixel_flask(cx, cy, size, c):
    s = size / 16
    x, y = cx - size / 2, cy - size / 2
    return (f'<g transform="translate({x:.2f} {y:.2f}) scale({s:.4f})" shape-rendering="crispEdges">'
            f'<path fill="{c["ink"]}" d="{FLASK_INK}"/>'
            f'<path fill="{c["acc"]}" opacity=".28" d="{FLASK_LIQ}"/>'
            f'<path fill="{c["acc"]}" d="{FLASK_ACC}"/></g>')


def chip_logo(cx, cy, size, c, long_pins=True):
    """0xr1ck0m3nd3r microchip mark from the 0xr brand kit."""
    s = size / 200
    x, y = cx - size / 2, cy - size / 2
    pins = ("M30 70H50M30 90H50M30 110H50M30 130H50M150 70H170M150 90H170M150 110H170M150 130H170"
            "M70 30V50M90 30V50M110 30V50M130 30V50M70 150V170M90 150V170M110 150V170M130 150V170")
    extra = ('<path d="M30 70H14M170 130H186M130 30V14M70 170V186" stroke="%s" stroke-width="3" '
             'opacity=".6" fill="none"/>' % c["acc"]) if long_pins else ""
    return (f'<g transform="translate({x:.2f} {y:.2f}) scale({s:.5f})">'
            f'<rect x="50" y="50" width="100" height="100" fill="none" stroke="{c["ink"]}" stroke-width="9"/>'
            f'<path d="{pins}" stroke="{c["acc"]}" stroke-width="8" fill="none"/>{extra}'
            f'<rect x="58" y="58" width="8" height="8" fill="{c["acc"]}"/>'
            f'<rect x="69.7" y="86.5" width="19.8" height="27" fill="none" stroke="{c["ink"]}" stroke-width="8"/>'
            f'<path d="M104.8 86.5L126.4 113.5M126.4 86.5L104.8 113.5" stroke="{c["acc"]}" stroke-width="8" fill="none"/>'
            f'</g>')


def gen_logo(kind, cx, cy, box, c):
    if kind == "flask":
        return pixel_flask(cx, cy, box * 0.9, c)
    if kind == "chip":
        return chip_logo(cx, cy, box * 0.86, c)
    return glyph(kind, cx - box * 0.27, cy - box * 0.27, box * 0.54, c)


def logo_tile(key, c, x, y, size, prefix, scan=True):
    out = [f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="14" fill="{c["s2"]}" stroke="{c["line"]}"/>',
           f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="14" fill="url(#{prefix}tg)"/>',
           ticks_box(x - 5, y - 5, size + 10, size + 10, c, 6),
           gen_logo(key, x + size / 2, y + size / 2, size, c)]
    if scan:
        out.append(f'<g clip-path="url(#{prefix}tc)"><rect class="scan" x="{x}" y="{y-2}" width="{size}" height="1.5" fill="{c["acc"]}" opacity=".7"/></g>')
    defs = (f'<radialGradient id="{prefix}tg" cx=".5" cy="0" r="1"><stop offset="0" stop-color="{c["acc"]}" stop-opacity=".14"/>'
            f'<stop offset="1" stop-color="{c["acc"]}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="{prefix}tc"><rect x="{x}" y="{y}" width="{size}" height="{size}" rx="14"/></clipPath>')
    css = (f"@keyframes sc{{0%{{transform:translateY(0);opacity:0}}10%{{opacity:.8}}90%{{opacity:.8}}100%{{transform:translateY({size+4}px);opacity:0}}}}"
           f".scan{{animation:sc 3.6s {EASE} infinite}}")
    return "".join(out), defs, css


# --------------------------------------------------------------------------- hero
def hero(c, theme):
    W, H = 1200, 470
    d = DATA
    nm = (f'<linearGradient id="nm" x1="0" y1="0" x2="1" y2="0">'
          f'<stop offset="0" stop-color="{c["ink"]}"/><stop offset=".55" stop-color="{c["ink"]}"/>'
          f'<stop offset="1" stop-color="{c["acc"]}"/></linearGradient>')
    defs = nm + (
        f'<clipPath id="clip"><rect width="{W}" height="{H}" rx="22"/></clipPath>'
        f'<radialGradient id="halo" cx="930" cy="255" r="280" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{c["acc"]}" stop-opacity="{.13 if theme=="dark" else .09}"/>'
        f'<stop offset="1" stop-color="{c["acc"]}" stop-opacity="0"/></radialGradient>'
        f'<pattern id="dots" width="24" height="24" patternUnits="userSpaceOnUse">'
        f'<circle cx="1" cy="1" r=".8" fill="{c["ink"]}" opacity=".10"/></pattern>'
        f'<linearGradient id="fadeL" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".45" stop-color="#fff" stop-opacity=".25"/>'
        f'<stop offset="1" stop-color="#fff"/></linearGradient>'
        f'<mask id="dm"><rect width="{W}" height="{H}" fill="url(#fadeL)"/></mask>')
    b = ['<g clip-path="url(#clip)">', f'<rect width="{W}" height="{H}" fill="{c["bg"]}"/>',
         f'<rect width="{W}" height="{H}" fill="url(#dots)" mask="url(#dm)"/>',
         f'<rect width="{W}" height="{H}" fill="url(#halo)"/>',
         stars(c, 420, (560, 60, W, H), 88, cluster=(930, 255, 155, 120), r_max=1.2),
         stars(c, 55, (0, 0, W, H), 7, r_max=.85)]

    # nav pill (0xr brand bar: mark + name + signature pill + section links)
    b.append(f'<rect x="24.5" y="22.5" width="{W-49}" height="50" rx="25" fill="{c["s1"]}" fill-opacity=".9" stroke="{c["line2"]}"/>')
    b.append(chip_logo(46, 47.5, 26, c, long_pins=False))
    b.append(T(66, 53, "PAULA MAGED", "f-sg700", 15.5, c["ink"], ls=1.4))
    sig = "by 0xr1ck0m3nd3r"
    sw_ = tw(sig, "JB", 700, 11, 0.4) + 24
    sx = 196
    b.append(f'<rect x="{sx:.1f}" y="32" width="{sw_:.1f}" height="27" rx="13.5" fill="{c["acc"]}" fill-opacity=".12" stroke="{c["acc"]}" stroke-opacity=".4"/>')
    b.append(T(sx + 12, 49.3, sig, "f-jb700", 11, c["acc"], ls=0.4))
    navx = 575
    for i, lab in enumerate(["PROFILE", "BUILDS", "ARSENAL", "TELEMETRY"]):
        b.append(T(navx, 52, lab, "f-jb400", 10.5, c["acc"] if i == 0 else c["ink3"], ls=2))
        navx += tw(lab, "JB", 400, 10.5, 2) + 26
    b.append(T(W - 44, 52, "AR / EN / FR", "f-jb400", 10.5, c["ink3"], "end", 1.6))

    # ---- 0xr core die ------------------------------------------------------
    cx, cy, s = 930, 258, 168
    x0, y0 = cx - s / 2, cy - s / 2
    rnd = random.Random(1337)
    pins, traces = 7, []
    for side in range(4):
        for i in range(pins):
            t = (i + 1) / (pins + 1)
            off = (t - 0.5) * 2
            l1 = 14 + rnd.randint(0, 12)
            dg = off * (24 + rnd.randint(0, 26))
            if side == 0:
                px, py = x0 + s * t, y0
                pts = [(px, py), (px, py - l1), (px + dg, py - l1 - abs(dg)), (px + dg, 92)]
            elif side == 2:
                px, py = x0 + s * t, y0 + s
                pts = [(px, py), (px, py + l1), (px + dg, py + l1 + abs(dg)), (px + dg, H + 10)]
            elif side == 1:
                px, py = x0 + s, y0 + s * t
                pts = [(px, py), (px + l1, py), (px + l1 + abs(dg), py + dg), (W + 10, py + dg)]
            else:
                px, py = x0, y0 + s * t
                end = 652 + rnd.randint(0, 46)
                pts = [(px, py), (px - l1, py), (px - l1 - abs(dg), py + dg), (end, py + dg)]
            traces.append((side, pts))
    tb, tp, pads = [], [], []
    for k, (side, pts) in enumerate(traces):
        dp = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        tb.append(f'<path d="{dp}" stroke="{c["ink"]}" stroke-opacity="{.16 if theme=="dark" else .2}" stroke-width="1.3" stroke-linejoin="round"/>')
        if k % 3 == 0 or side == 3:
            dur = 2.2 + (k % 5) * 0.45
            dl = -((k * 0.61) % dur)
            col = c["acc"] if k % 4 == 0 else c["ink"]
            tp.append(f'<path d="{dp}" stroke="{col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
                      f'stroke-dasharray="26 640" class="pulse" style="animation-duration:{dur:.2f}s;animation-delay:{dl:.2f}s"/>')
        if side == 3:
            ex, ey = pts[-1]
            pads.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.2" fill="{c["bg"]}" stroke="{c["ink2"]}" stroke-width="1.3"/>')
        if side == 0:
            ex, ey = pts[-1]
            pads.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="2.6" fill="{c["bg"]}" stroke="{c["ink3"]}" stroke-width="1.2"/>')
    b += tb + tp + pads
    for side in range(4):
        for i in range(pins):
            t = (i + 1) / (pins + 1)
            if side in (0, 2):
                px = x0 + s * t - 2.5
                py = y0 - 6 if side == 0 else y0 + s - 1
                b.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="5" height="7" rx="1" fill="{c["ink3"]}"/>')
            else:
                py = y0 + s * t - 2.5
                px = x0 - 6 if side == 3 else x0 + s - 1
                b.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="7" height="5" rx="1" fill="{c["ink3"]}"/>')
    b.append(f'<rect x="{x0}" y="{y0}" width="{s}" height="{s}" rx="18" fill="{c["s2"]}" stroke="{c["line2"]}" stroke-width="1.5"/>')
    b.append(f'<rect class="breathe" x="{x0}" y="{y0}" width="{s}" height="{s}" rx="18" stroke="{c["acc"]}" stroke-width="1.5"/>')
    b.append(f'<rect x="{x0+14}" y="{y0+14}" width="{s-28}" height="{s-28}" rx="10" stroke="{c["line2"]}" stroke-dasharray="2 4"/>')
    b.append(chip_logo(cx, cy - 10, 108, c))
    b.append(T(cx, cy + 62, "0xr-CORE // BLUE TEAM", "f-jb400", 8.2, c["ink3"], "middle", 1.2))
    b.append(T(x0 - 6, y0 + s + 34, "CORE/0xR  ·  BLUE TEAM OPS  ·  2026", "f-jb400", 9.5, c["ink3"], "start", 1.6))

    # ---- identity ----------------------------------------------------------
    L = 64
    b.append('<g class="up" style="animation-delay:.05s">'
             + T(L, 136, "[ 0xr1ck0m3nd3r  ·  SOC ANALYST  ·  BLUE TEAM ]", "f-jb400", 12, c["acc"], ls=2.2) + '</g>')
    b.append('<g class="up" style="animation-delay:.15s">' + T(L - 5, 222, d["name_first"].upper(), "f-sg700", 92, c["ink"], ls=-1.5) + '</g>')
    b.append('<g class="up" style="animation-delay:.28s">' + T(L - 5, 311, d["name_last"].upper(), "f-sg700", 92, "url(#nm)", ls=-1.5) + '</g>')
    b.append(f'<rect class="up" style="animation-delay:.45s" x="{L}" y="340" width="34" height="2" fill="{c["acc"]}"/>')
    roles = d["roles"]
    period = 3.2 * len(roles)
    for i, r in enumerate(roles):
        b.append(f'<g class="role" style="animation-duration:{period}s;animation-delay:{0.6 + i*3.2:.1f}s">'
                 + T(L, 384, r, "f-sg500", 24.5, c["ink"]) + '</g>')
    meta = "   /   ".join(d["meta"])
    b.append('<g class="up" style="animation-delay:.6s">' + T(L, 428, meta, "f-jb400", 11.5, c["ink3"], ls=2) + '</g>')
    status = d["status"]
    stw = tw(status, "JB", 400, 10.5, 2)
    b.append(f'<circle class="blink" cx="{W-40-stw-16:.1f}" cy="{H-32.5}" r="3.2" fill="{c["acc"]}"/>')
    b.append(T(W - 40, H - 29, status, "f-jb400", 10.5, c["acc"], "end", 2))
    b.append('</g>')
    b.append(f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="22" stroke="{c["line"]}" stroke-width="1.5"/>')

    span = period
    css = FADEUP + BLINK + TWINKLE + (
        "@keyframes pulse{from{stroke-dashoffset:666}to{stroke-dashoffset:0}}.pulse{animation:pulse 3s linear infinite}"
        "@keyframes br{0%,100%{opacity:.08}50%{opacity:.55}}.breathe{animation:br 4s ease-in-out infinite}"
        f"@keyframes role{{0%{{opacity:0;transform:translateY(14px)}}{100*0.35/span:.2f}%{{opacity:1;transform:none}}"
        f"{100*2.85/span:.2f}%{{opacity:1;transform:none}}{100*3.2/span:.2f}%{{opacity:0;transform:translateY(-14px)}}100%{{opacity:0}}}}"
        f".role{{opacity:0;animation-name:role;animation-iteration-count:infinite;animation-timing-function:{EASE};animation-fill-mode:both}}")
    return finalize(W, H, "".join(b), css, d["hero_alt"], defs)


# --------------------------------------------------------------------------- whoami terminal
def terminal(c, theme):
    lines = DATA["whoami"]
    W = 1200
    top, lh = 96, 36
    H = top + lh * len(lines) + 36
    defs = f'<clipPath id="win"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
    b = [frame(W, H, c, ticks=False), '<g clip-path="url(#win)">',
         f'<rect width="{W}" height="52" fill="{c["s2"]}"/>', f'<rect y="52" width="{W}" height="1" fill="{c["line"]}"/>']
    for i, col in enumerate((c["red"], c["yellow"], c["ok"])):
        b.append(f'<circle cx="{30 + i*21}" cy="26" r="6" fill="{col}"/>')
    b.append(T(W / 2, 31, "paula@pm-cybersec: ~/whoami", "f-jb400", 12.5, c["ink2"], "middle", 0.5))
    b.append(T(W - 28, 31, "ZSH  ·  UTF-8", "f-jb400", 10.5, c["ink3"], "end", 1.6))
    t, size = 0.5, 18
    cw = tw("M", "JB", 400, size)
    clips = []
    for i, (p, txt) in enumerate(lines):
        y = top + i * lh
        is_cmd = p == "$"
        x = 76
        per = 0.05 if is_cmd else 0.010
        dur = max(len(txt) * per, 0.2)
        vals = ";".join(f"{k*cw:.1f}" for k in range(len(txt) + 1))
        clips.append(f'<clipPath id="l{i}"><rect x="{x}" y="{y-24}" width="0" height="34">'
                     f'<animate attributeName="width" values="{vals}" calcMode="discrete" begin="{t:.2f}s" dur="{dur:.2f}s" fill="freeze"/></rect></clipPath>')
        b.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{t:.2f}s" fill="freeze"/>'
                 + T(44, y, "$" if is_cmd else "›", "f-jb700", size, c["acc"] if is_cmd else c["ink3"]) + '</g>')
        b.append(f'<g clip-path="url(#l{i})">' + T(x, y, txt, "f-jb700" if is_cmd else "f-jb400", size, c["ink"] if is_cmd else c["ink2"]) + '</g>')
        t += dur + (0.32 if is_cmd else 0.22)
    ly = top + len(lines) * lh
    b.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{t:.2f}s" fill="freeze"/>'
             + T(44, ly, "$", "f-jb700", size, c["acc"])
             + f'<rect class="cur" x="76" y="{ly-17}" width="{cw:.1f}" height="22" fill="{c["acc"]}"/></g>')
    b.append('</g>')
    defs += "".join(clips)
    css = "@keyframes cu{0%,49%{opacity:1}50%,100%{opacity:0}}.cur{animation:cu 1.05s steps(1) infinite}"
    return finalize(W, H, "".join(b), css, "whoami: Paula Maged (0xr1ck0m3nd3r), SOC Analyst and blue team operator", defs)


# --------------------------------------------------------------------------- method band
def method(c, theme):
    W, H = 1200, 108
    names = DATA["method"]
    n = len(names)
    x0, x1, ny = 226, 1118, 42
    span = x1 - x0
    b = [frame(W, H, c)]
    b.append(T(32, 46, "METHOD", "f-jb700", 10.5, c["acc"], ls=2.2))
    b.append(T(32, 68, "EVIDENCE FIRST", "f-jb400", 9.5, c["ink3"], ls=1.6))
    b.append(f'<rect x="196" y="22" width="1" height="{H-44}" fill="{c["line"]}"/>')
    b.append(f'<rect x="{x0}" y="{ny-.5}" width="{span}" height="1" fill="{c["line2"]}"/>')
    b.append(f'<circle class="mvp" cx="{x0}" cy="{ny}" r="3.4" fill="{c["acc"]}"/>')
    for i, nm in enumerate(names):
        sx = x0 + span * i / (n - 1)
        last = i == n - 1
        b.append(f'<circle cx="{sx:.1f}" cy="{ny}" r="8.5" fill="{c["s1"]}" stroke="{c["acc"]}" stroke-width="1.4"/>')
        b.append(f'<circle cx="{sx:.1f}" cy="{ny}" r="2.7" fill="{c["acc"]}"/>')
        lab = f"{i+1:02d}  {nm}"
        b.append(T(sx, 80, lab, "f-jb700", 11, c["acc"] if last else c["ink"], "middle", 1.1))
    css = (f"@keyframes mvp{{0%{{transform:translateX(0);opacity:0}}8%{{opacity:1}}92%{{opacity:1}}"
           f"100%{{transform:translateX({span}px);opacity:0}}}}.mvp{{animation:mvp 5.5s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, "Method: " + " → ".join(names))


# --------------------------------------------------------------------------- section header
def section(c, theme, num, title, sub):
    W, H = 1200, 80
    defs = (f'<linearGradient id="ln" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{c["acc"]}" stop-opacity=".55"/>'
            f'<stop offset="1" stop-color="{c["acc"]}" stop-opacity="0"/></linearGradient>')
    b = [T(2, 50, f"[{num}]", "f-jb700", 14, c["acc"], ls=1)]
    tx = 2 + tw(f"[{num}]", "JB", 700, 14, 1) + 16
    b.append(T(tx, 52, title, "f-sg700", 32, c["ink"], ls=1))
    ex = tx + tw(title, "SG", 700, 32, 1) + 26
    sw = tw(sub, "JB", 400, 11, 2)
    lx2 = W - 2 - sw - 24
    b.append(T(W - 2, 48, sub, "f-jb400", 11, c["ink3"], "end", 2))
    L = max(lx2 - ex, 10)
    b.append(f'<rect x="{ex:.1f}" y="43" width="{L:.1f}" height="1" fill="url(#ln)"/>')
    b.append(f'<rect class="mv" x="{ex:.1f}" y="42" width="22" height="3" fill="{c["acc"]}"/>')
    css = (f"@keyframes mv{{0%{{transform:translateX(0);opacity:0}}12%{{opacity:1}}88%{{opacity:1}}"
           f"100%{{transform:translateX({L-22:.0f}px);opacity:0}}}}.mv{{animation:mv 4.8s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, f"{num} {title}: {sub}", defs)


# --------------------------------------------------------------------------- capability card
def capability(c, theme, cap, idx):
    W, H = 600, 330
    tile, tdefs, tcss = logo_tile(cap["glyph"], c, 28, 72, 100, "v")
    b = [frame(W, H, c)]
    lab = f"C/{idx+1:02d}"
    b.append(T(28, 36, lab, "f-jb700", 11, c["acc"], ls=2))
    b.append(T(28 + tw(lab, "JB", 700, 11, 2) + 12, 36, "CAPABILITY", "f-jb400", 11, c["ink3"], ls=2))
    act = "ACTIVE"
    ox = W - 28 - tw(act, "JB", 400, 11, 2) - 20
    b.append(T(W - 28, 36, act, "f-jb400", 11, c["ink2"], "end", 2))
    b.append(T(ox, 36, "ONLINE", "f-jb400", 11, c["ink3"], "end", 2))
    dx = ox - tw("ONLINE", "JB", 400, 11, 2) - 10
    b.append(f'<circle class="ping" cx="{dx:.1f}" cy="32" r="3.5" fill="{c["acc"]}"/><circle cx="{dx:.1f}" cy="32" r="3.5" fill="{c["acc"]}"/>')
    b.append(f'<rect x="0" y="52" width="{W}" height="1" fill="{c["line"]}"/>')
    b.append(tile)
    ts = fit(cap["title"], "SG", 700, 34, 412, 22)
    b.append(T(152, 118, cap["title"], "f-sg700", ts, c["ink"], ls=0.5))
    b.append(f'<rect x="152" y="132" width="16" height="1.5" fill="{c["acc"]}"/>')
    b.append(T(176, 138, f"BLUE TEAM  ·  {cap['cols'][0][1]}", "f-jb400", 11.5, c["ink2"], ls=2))
    s1 = fit(cap["line1"], "SG", 500, 17.5, 544, 13)
    s2 = fit(cap["line2"], "SG", 500, 15.5, 544, 13)
    b.append(T(28, 214, cap["line1"], "f-sg500", s1, c["ink"]))
    b.append(T(28, 240, cap["line2"], "f-sg500", s2, c["ink2"]))
    b.append(f'<rect x="0" y="264" width="{W}" height="1" fill="{c["line"]}"/>')
    cwid = W / 3
    for i, (lab_, val) in enumerate(cap["cols"]):
        x = 28 + i * cwid
        if i:
            b.append(f'<rect x="{i*cwid:.1f}" y="264" width="1" height="{H-264}" fill="{c["line"]}"/>')
        b.append(T(x, 288, lab_, "f-jb400", 9.5, c["ink3"], ls=2))
        b.append(T(x, 311, val, "f-jb700", 12, c["ink"], ls=0.5))
    css = tcss + PING
    return finalize(W, H, "".join(b), css, f"{cap['title']}: {cap['line1']} {cap['line2']}", tdefs)


# --------------------------------------------------------------------------- project card
def project(c, theme, p, idx):
    W, H = 600, 300
    tile, tdefs, tcss = logo_tile(p["glyph"], c, 28, 72, 76, "p", scan=False)
    b = [frame(W, H, c)]
    lab = f"P/{idx+1:02d}"
    b.append(T(28, 36, lab, "f-jb700", 11, c["acc"], ls=2))
    b.append(T(28 + tw(lab, "JB", 700, 11, 2) + 12, 36, "BUILD", "f-jb400", 11, c["ink3"], ls=2))
    b.append(T(W - 28, 36, p["path"], "f-jb400", 11, c["ink3"], "end", 0.6))
    b.append(f'<rect x="0" y="52" width="{W}" height="1" fill="{c["line"]}"/>')
    b.append(tile)
    ts = fit(p["title"], "SG", 700, 28, 448, 20)
    b.append(T(124, 104, p["title"], "f-sg700", ts, c["ink"], ls=0.8))
    x = 124
    for k, bd in enumerate(p["badges"]):
        w = tw(bd, "JB", 700, 10, 1.6) + 20
        if k == 0:
            b.append(f'<rect x="{x:.1f}" y="120" width="{w:.1f}" height="22" rx="4" fill="{c["acc"]}"/>')
            b.append(T(x + 10, 135, bd, "f-jb700", 10, c["inv"], ls=1.6))
        else:
            b.append(f'<rect x="{x+.5:.1f}" y="120.5" width="{w-1:.1f}" height="21" rx="4" stroke="{c["line2"]}"/>')
            b.append(T(x + 10, 135, bd, "f-jb700", 10, c["ink2"], ls=1.6))
        x += w + 8
    for k, ln in enumerate(p["desc"]):
        ds = fit(ln, "SG", 500, 16.5, 544, 12)
        b.append(T(28, 190 + k * 25, ln, "f-sg500", ds, c["ink2"]))
    b.append(f'<rect x="0" y="240" width="{W}" height="1" fill="{c["line"]}"/>')
    stack_s = "  /  ".join(p["stack"]).upper()
    ss = fit(stack_s, "JB", 400, 11, 396, 8)
    b.append(T(28, 275, stack_s, "f-jb400", ss, c["ink"], ls=1.3))
    cta = p["cta"]
    cw_ = tw(cta, "JB", 700, 11, 2.2)
    col = c["acc"] if p.get("ping") else c["ink3"]
    b.append(T(W - 28, 275, cta, "f-jb700", 11, col, "end", 2.2))
    if p.get("ping"):
        b.append(f'<circle class="ping" cx="{W-28-cw_-13:.1f}" cy="271" r="3.6" fill="{c["acc"]}"/>'
                 f'<circle cx="{W-28-cw_-13:.1f}" cy="271" r="3.6" fill="{c["acc"]}"/>')
    css = tcss + PING
    return finalize(W, H, "".join(b), css, f"{p['title']}: {' '.join(p['desc'])}", tdefs)


# --------------------------------------------------------------------------- arsenal / stack
def stack(c, theme):
    W = 1200
    rows = DATA["stack"]
    top, gap, chip_h, line_h = 34, 8, 38, 48
    x_start, x_end = 226, W - 34
    layout = []
    for row in rows:
        lines, cur, x = [], [], x_start
        for nm in row["items"]:
            w = 14 + 6 + 8 + tw(nm, "SG", 500, 15) + 15
            if cur and x + w > x_end:
                lines.append(cur)
                cur, x = [], x_start
            cur.append((nm, w))
            x += w + gap
        lines.append(cur)
        layout.append(lines)
    H = int(top + sum(len(l) * line_h + 16 for l in layout) + 8)
    defs = (f'<linearGradient id="sh" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["acc"]}" stop-opacity="0"/>'
            f'<stop offset=".5" stop-color="{c["acc"]}" stop-opacity="{.08 if theme=="dark" else .06}"/><stop offset="1" stop-color="{c["acc"]}" stop-opacity="0"/></linearGradient>'
            f'<clipPath id="cl"><rect width="{W}" height="{H}" rx="18"/></clipPath>')
    b = [frame(W, H, c)]
    n, y = 0, top
    for r, (row, lines) in enumerate(zip(rows, layout)):
        b.append(glyph(row["glyph"], 40, y + 10, 17, c))
        b.append(T(66, y + 25, row["label"], "f-jb700", 11, c["ink"], ls=2))
        for li, line in enumerate(lines):
            x = x_start
            yy = y + li * line_h
            for nm, w in line:
                b.append(f'<g class="up" style="animation-delay:{0.1 + n*0.03:.2f}s">'
                         f'<rect x="{x:.1f}" y="{yy+1}" width="{w:.1f}" height="{chip_h}" rx="9" fill="{c["s2"]}" stroke="{c["line"]}"/>'
                         f'<rect x="{x+14:.1f}" y="{yy+16}" width="6" height="6" rx="1.2" fill="{c["acc"]}"/>'
                         + T(x + 28, yy + 25.5, nm, "f-sg500", 15, c["ink"]) + '</g>')
                x += w + gap
                n += 1
        y += len(lines) * line_h + 16
        if r < len(rows) - 1:
            b.append(f'<rect x="40" y="{y-12}" width="{W-80}" height="1" fill="{c["line"]}"/>')
    b.append(f'<g clip-path="url(#cl)"><rect class="shine" x="-320" y="0" width="320" height="{H}" fill="url(#sh)"/></g>')
    css = FADEUP + (f"@keyframes sh{{0%{{transform:translateX(0)}}60%,100%{{transform:translateX({W+640}px)}}}}"
                    f".shine{{animation:sh 6.5s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, "Arsenal: Wazuh, Splunk, Suricata, Wireshark, Arkime, Velociraptor, Sysmon, Volatility, TheHive, Cortex, MISP, Python, SQL, Bash, Java, C++, JavaScript, PHP, Docker, Ansible, Linux, Active Directory, MITRE ATT&CK, NIST IR, Cyber Kill Chain, Scikit-learn, Pandas, LLMs and ML pipelines", defs)


# --------------------------------------------------------------------------- case card
def case_card(c, theme, case, idx):
    W, H = 600, 300
    tile, tdefs, tcss = logo_tile(case["glyph"], c, 28, 72, 76, "cs", scan=False)
    b = [frame(W, H, c)]
    lab = f"CASE/{idx+1:02d}"
    b.append(T(28, 36, lab, "f-jb700", 11, c["acc"], ls=2))
    b.append(T(28 + tw(lab, "JB", 700, 11, 2) + 12, 36, "INVESTIGATION", "f-jb400", 11, c["ink3"], ls=2))
    b.append(T(W - 28, 36, case["meta"], "f-jb400", 11, c["ink3"], "end", 0.8))
    b.append(f'<rect x="0" y="52" width="{W}" height="1" fill="{c["line"]}"/>')
    b.append(tile)
    ts = fit(case["title"], "SG", 700, 28, 448, 20)
    b.append(T(124, 104, case["title"], "f-sg700", ts, c["ink"], ls=0.8))
    x = 124
    for k, bd in enumerate(case["badges"]):
        w = tw(bd, "JB", 700, 10, 1.4) + 18
        if k == 0:
            b.append(f'<rect x="{x:.1f}" y="120" width="{w:.1f}" height="22" rx="4" fill="{c["acc"]}"/>')
            b.append(T(x + 9, 135, bd, "f-jb700", 10, c["inv"], ls=1.4))
        else:
            b.append(f'<rect x="{x+.5:.1f}" y="120.5" width="{w-1:.1f}" height="21" rx="4" stroke="{c["line2"]}"/>')
            b.append(T(x + 9, 135, bd, "f-jb700", 10, c["ink2"], ls=1.4))
        x += w + 8
    for k, ln in enumerate(case["desc"]):
        ds = fit(ln, "SG", 500, 16.5, 544, 12)
        b.append(T(28, 190 + k * 25, ln, "f-sg500", ds, c["ink2"]))
    b.append(f'<rect x="0" y="240" width="{W}" height="1" fill="{c["line"]}"/>')
    tools_s = "  /  ".join(case["tools"]).upper()
    ts2 = fit(tools_s, "JB", 400, 11, 400, 8)
    b.append(T(28, 275, tools_s, "f-jb400", ts2, c["ink"], ls=1.2))
    cta = case["cta"]
    cw_ = tw(cta, "JB", 700, 11, 2.2)
    col = c["acc"] if case.get("ping") else c["ink3"]
    b.append(T(W - 28, 275, cta, "f-jb700", 11, col, "end", 2.2))
    if case.get("ping"):
        b.append(f'<circle class="ping" cx="{W-28-cw_-13:.1f}" cy="271" r="3.6" fill="{c["acc"]}"/>'
                 f'<circle cx="{W-28-cw_-13:.1f}" cy="271" r="3.6" fill="{c["acc"]}"/>')
    css = tcss + PING
    return finalize(W, H, "".join(b), css, f"{case['title']}: {' '.join(case['desc'])}", tdefs)


# --------------------------------------------------------------------------- lab note strip
def lab_note(c, theme, note):
    W, H = 1200, 156
    tile, tdefs, tcss = logo_tile(note["glyph"], c, 32, 46, 64, "ln", scan=False)
    b = [frame(W, H, c)]
    b.append(tile)
    b.append(T(32 + 64 + 22, 68, note["title"], "f-sg700", 23, c["ink"], ls=0.5))
    b.append(T(32 + 64 + 22, 96, note["desc"], "f-sg500", 14.5, c["ink2"]))
    tags = "  /  ".join(note["tags"])
    b.append(T(32 + 64 + 22, 128, tags, "f-jb400", 10.5, c["ink3"], ls=1.6))
    cta = note["cta"]
    cw_ = tw(cta, "JB", 700, 11, 2.2)
    b.append(T(W - 32, 98, cta, "f-jb700", 11, c["acc"], "end", 2.2))
    b.append(f'<circle class="ping" cx="{W-32-cw_-14:.1f}" cy="94" r="3.6" fill="{c["acc"]}"/>'
             f'<circle cx="{W-32-cw_-14:.1f}" cy="94" r="3.6" fill="{c["acc"]}"/>')
    b.append(T(W - 32, 44, "LAB NOTE  ·  FIELD WRITEUP", "f-jb400", 10, c["ink3"], "end", 1.8))
    css = tcss + PING
    return finalize(W, H, "".join(b), css, f"{note['title']}: {note['desc']}", tdefs)


# --------------------------------------------------------------------------- telemetry (live)
GQL = """query($login:String!){user(login:$login){
 followers{totalCount}
 repositories(first:100,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){totalCount nodes{stargazerCount
   languages(first:12,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}
 contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount contributionLevel}}}}}}"""
LEVEL = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


def fetch_live(token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": GQL, "variables": {"login": DATA["login"]}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "pm-cybersec-profile"})
    with urllib.request.urlopen(req, timeout=30) as r:
        u = json.loads(r.read())["data"]["user"]
    langs, stars = {}, 0
    for n in u["repositories"]["nodes"]:
        stars += n["stargazerCount"]
        for e in n["languages"]["edges"]:
            nm = e["node"]["name"]
            langs.setdefault(nm, [0, e["node"]["color"] or "#8A90B8"])
            langs[nm][0] += e["size"]
    tot = sum(v[0] for v in langs.values()) or 1
    languages = sorted(([k, round(v[0] * 100 / tot, 2), v[1]] for k, v in langs.items()), key=lambda x: -x[1])
    cal = []
    for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]:
        cal.append([[d["date"], d["contributionCount"], LEVEL[d["contributionLevel"]]] for d in w["contributionDays"]])
    return dict(contributions=u["contributionsCollection"]["contributionCalendar"]["totalContributions"],
                repos=u["repositories"]["totalCount"], stars=stars, followers=u["followers"]["totalCount"],
                languages=languages, calendar=cal, updated=dt.date.today().isoformat())


def fetch_live_rest():
    """Public fallback: REST for repos/languages, contributions calendar scrape for the heatmap."""
    UA = {"User-Agent": "Mozilla/5.0 (pm-cybersec-profile)", "Accept": "application/vnd.github+json"}

    def get_json(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return json.loads(r.read())

    def get_text(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]}), timeout=30) as r:
            return r.read().decode("utf-8", "replace")

    login = DATA["login"]
    u = get_json(f"https://api.github.com/users/{login}")
    repos = get_json(f"https://api.github.com/users/{login}/repos?per_page=100&type=owner&sort=updated")
    own = [r for r in repos if not r.get("fork")]
    langs, stars = {}, 0
    for r in own:
        stars += r.get("stargazers_count", 0)
        try:
            l = get_json(f"https://api.github.com/repos/{r['full_name']}/languages")
        except Exception:
            l = {}
        for k, v in l.items():
            langs[k] = langs.get(k, 0) + v
    tot = sum(langs.values()) or 1
    languages = sorted(([k, round(v * 100 / tot, 2), ""] for k, v in langs.items()), key=lambda x: -x[1])

    s = get_text(f"https://github.com/users/{login}/contributions")
    tips = {}
    for m in re.finditer(r'<tool-tip[^>]*for="([^"]+)"[^>]*>(.*?)</tool-tip>', s, re.S):
        tips[m.group(1)] = html.unescape(re.sub("<[^>]+>", "", m.group(2))).strip()
    day_map = {}
    for tag in re.findall(r'<td[^>]*data-date="[^"]+"[^>]*>', s):
        date = re.search(r'data-date="([^"]+)"', tag).group(1)
        lv = int(re.search(r'data-level="(\d)"', tag).group(1))
        tid = re.search(r'id="([^"]+)"', tag).group(1)
        mm = re.search(r'([\d,]+)\s+contribution', tips.get(tid, ""))
        cnt = int(mm.group(1).replace(",", "")) if mm else 0
        day_map[date] = (cnt, lv)
    if not day_map:
        raise RuntimeError("no contribution days parsed")
    dates = sorted(day_map)
    start = dt.date.fromisoformat(dates[0])
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    end = dt.date.fromisoformat(dates[-1])
    weeks, d = [], start
    while d <= end:
        wk = []
        for _ in range(7):
            if d > end:
                break
            c_, lv = day_map.get(d.isoformat(), (0, 0))
            wk.append([d.isoformat(), c_, lv])
            d += dt.timedelta(days=1)
        weeks.append(wk)
    days = [x for wk in weeks for x in wk]
    return dict(contributions=sum(x[1] for x in days), repos=len(own), stars=stars,
                followers=u.get("followers", 0), languages=languages, calendar=weeks,
                updated=dt.date.today().isoformat())


def load_stats(mode):
    snap = json.loads(SNAP_FILE.read_text()) if SNAP_FILE.exists() else {}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if mode == "live":
        try:
            snap = fetch_live(token) if token else fetch_live_rest()
            SNAP_FILE.write_text(json.dumps(snap, separators=(",", ":")))
            print("telemetry: live data fetched" + (" (graphql)" if token else " (rest)"))
        except Exception as e:  # keep the last good snapshot if the API hiccups
            print("telemetry: live fetch failed, using snapshot:", e)
    if mode == "mock":
        rnd = random.Random(7)
        start = dt.date.today() - dt.timedelta(days=364)
        start -= dt.timedelta(days=(start.weekday() + 1) % 7)
        cal, day = [], start
        while day <= dt.date.today():
            wk = []
            for _ in range(7):
                if day > dt.date.today():
                    break
                v = max(0, int(rnd.gauss(1.2, 2.2))) if rnd.random() < .55 else 0
                wk.append([day.isoformat(), v, min(4, (v + 1) // 2) if v else 0])
                day += dt.timedelta(days=1)
            cal.append(wk)
        snap = dict(snap, calendar=cal)
    return snap


def telemetry(c, theme, st):
    W, H = 1200, 440
    defs = grad_defs(c, "kp", 1, 1, c["acc"], c["g1"]) + (
        f'<linearGradient id="sc" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["acc"]}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{c["acc"]}" stop-opacity=".35"/></linearGradient>')
    b = [frame(W, H, c)]
    b.append(f'<circle class="ping" cx="40" cy="38" r="4" fill="{c["acc"]}"/><circle cx="40" cy="38" r="4" fill="{c["acc"]}"/>')
    b.append(T(54, 42.5, "LIVE TELEMETRY", "f-jb700", 11.5, c["ink"], ls=2.4))
    upd = st.get("updated", "")
    b.append(T(W - 32, 42.5, f"SYNCED {upd}  ·  GITHUB DATA  ·  DAILY 03:17 UTC", "f-jb400", 10.5, c["ink3"], "end", 1.8))
    b.append(f'<rect x="0" y="62" width="{W}" height="1" fill="{c["line"]}"/>')
    days = [x for w in (st.get("calendar") or []) for x in w]
    active = sum(1 for x in days if x[1] > 0) if days else None
    kept = [l for l in st.get("languages", []) if l[0] not in DATA.get("exclude_langs", [])]
    ktot = sum(l[1] for l in kept) or 1
    nlangs = len([l for l in kept if l[1] * 100 / ktot >= 0.5])
    kpis = [(st.get("contributions"), "CONTRIBUTIONS", "LAST 12 MONTHS"), (active, "ACTIVE DAYS", "LAST 12 MONTHS"),
            (st.get("repos"), "PUBLIC REPOS", "OWNED, NO FORKS"), (nlangs, "LANGUAGES", "IN SHIPPED CODE")]
    kw = W / 4
    for i, (v, lbl, sub) in enumerate(kpis):
        x = i * kw
        if i:
            b.append(f'<rect x="{x:.1f}" y="62" width="1" height="122" fill="{c["line"]}"/>')
        b.append(f'<g class="up" style="animation-delay:{.1+i*.08:.2f}s">'
                 + T(x + 32, 92, f"0{i+1}", "f-jb400", 10, c["ink3"], ls=1)
                 + T(x + 32, 144, "—" if v is None else f"{v:,}", "f-sg700", 50, "url(#kp)", ls=-1.5)
                 + T(x + 32, 168, f"{lbl}  ·  {sub}", "f-jb400", 9.5, c["ink2"], ls=1.6) + '</g>')
    b.append(f'<rect x="0" y="184" width="{W}" height="1" fill="{c["line"]}"/>')
    # languages
    langs = [[l[0], l[1] * 100 / ktot] for l in kept]
    lx, ly, lw = 0, 184, 420
    b.append(T(32, ly + 38, "LANGUAGES  ·  BY CODE SIZE", "f-jb700", 10.5, c["ink"], ls=2))
    ops = [1, .72, .5, .34, .24]
    for i, (nm, pct) in enumerate(langs[:5]):
        y = ly + 72 + i * 31
        b.append(T(32, y + 5, nm, "f-sg500", 14.5, c["ink"]))
        b.append(T(lw - 30, y + 5, f"{pct:4.1f}%", "f-jb400", 11.5, c["ink2"], "end"))
        bx, bwid = 148, lw - 148 - 92
        for k in range(24):
            seg = bwid / 24
            b.append(f'<rect x="{bx + k*seg:.1f}" y="{y-3}" width="{seg-2:.1f}" height="8" rx="1" fill="{c["ink4"]}"/>')
        on = max(1, round(24 * pct / 100))
        for k in range(on):
            seg = bwid / 24
            b.append(f'<rect x="{bx + k*seg:.1f}" y="{y-3}" width="{seg-2:.1f}" height="8" rx="1" fill="{c["acc"]}" opacity="0">'
                     f'<set attributeName="opacity" to="{ops[i]}" begin="{.3 + i*.12 + k*.035:.2f}s" fill="freeze"/></rect>')
    b.append(f'<rect x="{lw}" y="{ly}" width="1" height="{H-ly}" fill="{c["line"]}"/>')
    # heatmap
    hx = lw + 32
    hw = W - 32 - hx
    b.append(T(hx, ly + 38, "CONTRIBUTION MATRIX  ·  PAST YEAR", "f-jb700", 10.5, c["ink"], ls=2))
    cal = st.get("calendar") or []
    weeks = 53
    gx0, gy0 = hx, ly + 80
    cell = hw / weeks
    sq = cell - 2.4
    if not cal:
        cal = [[["", 0, 0]] * 7 for _ in range(weeks)]
    cal = cal[-weeks:]
    seen = set()
    for wi, wk in enumerate(cal):
        for di, (date, cnt, lv) in enumerate(wk):
            b.append(f'<rect x="{gx0 + wi*cell:.1f}" y="{gy0 + di*cell:.1f}" width="{sq:.1f}" height="{sq:.1f}" rx="1.6" fill="{c["heat"][lv]}"/>')
        if wk and wk[0][0]:
            m_ = wk[0][0][:7]
            if m_ not in seen and int(wk[0][0][8:10]) <= 7 and wi < weeks - 2:
                seen.add(m_)
                b.append(T(gx0 + wi * cell, gy0 - 12, dt.date.fromisoformat(wk[0][0]).strftime("%b").upper(), "f-jb400", 9, c["ink3"], ls=1))
    gh = 7 * cell
    b.append(f'<clipPath id="hmc"><rect x="{gx0-2}" y="{gy0-2}" width="{hw+4}" height="{gh+4}"/></clipPath>')
    b.append(f'<rect class="sweep" x="{gx0-50}" y="{gy0-3}" width="50" height="{gh+4:.1f}" fill="url(#sc)" clip-path="url(#hmc)"/>')
    ly2 = gy0 + gh + 34
    b.append(T(gx0, ly2, f"{st.get('contributions', 0):,} contributions in the last year", "f-sg500", 14, c["ink"]))
    lgx = hx + hw
    b.append(T(lgx, ly2, "MORE", "f-jb400", 9.5, c["ink3"], "end", 1.4))
    lgx -= tw("MORE", "JB", 400, 9.5, 1.4) + 8
    for lv in range(4, -1, -1):
        lgx -= 11
        b.append(f'<rect x="{lgx:.1f}" y="{ly2-9.5}" width="9" height="9" rx="1.5" fill="{c["heat"][lv]}"/>')
        lgx -= 3
    b.append(T(lgx - 6, ly2, "LESS", "f-jb400", 9.5, c["ink3"], "end", 1.4))
    css = FADEUP + PING + (
        f"@keyframes sw{{0%{{transform:translateX(0);opacity:0}}8%{{opacity:1}}92%{{opacity:1}}100%{{transform:translateX({hw+50:.0f}px);opacity:0}}}}"
        f".sweep{{animation:sw 6s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, f"Live GitHub telemetry: {st.get('contributions', 0)} contributions in the last year", defs)


# --------------------------------------------------------------------------- timeline
def timeline(c, theme):
    W, H = 1200, 350
    ev = DATA["timeline"]
    n = len(ev)
    x0, x1, ty = 160, W - 160, 176
    L = x1 - x0
    defs = (f'<linearGradient id="tr" x1="{x0}" y1="0" x2="{x1}" y2="0" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{c["ink3"]}"/><stop offset="1" stop-color="{c["acc"]}"/></linearGradient>')
    b = [frame(W, H, c), f'<rect x="{x0}" y="{ty-.5}" width="{L}" height="1" fill="{c["line2"]}"/>']
    for k in range(0, 41):
        tx = x0 + L * k / 40
        b.append(f'<rect x="{tx:.1f}" y="{ty+6}" width="1" height="{5 if k%5 else 9}" fill="{c["ink4"]}"/>')
    b.append(f'<path d="M{x0} {ty} H{x1}" stroke="url(#tr)" stroke-width="2" stroke-dasharray="{L}" stroke-dashoffset="{L}">'
             f'<animate attributeName="stroke-dashoffset" from="{L}" to="0" dur="2.6s" begin=".2s" fill="freeze" calcMode="spline" keySplines=".22 1 .36 1" keyTimes="0;1"/></path>')
    for i, (date, title, sub) in enumerate(ev):
        x = x0 + L * i / (n - 1)
        last = i == n - 1
        dl = .2 + 2.6 * i / (n - 1)
        up = i % 2 == 0
        b.append(f'<g class="up" style="animation-delay:{dl:.2f}s">')
        b.append(f'<line x1="{x}" y1="{ty}" x2="{x}" y2="{ty-30 if up else ty+30}" stroke="{c["ink3"]}" stroke-dasharray="2 3"/>')
        if last:
            b.append(f'<circle class="ping" cx="{x}" cy="{ty}" r="6" fill="{c["acc"]}"/><circle cx="{x}" cy="{ty}" r="6" fill="{c["acc"]}"/>')
        else:
            b.append(f'<rect x="{x-5}" y="{ty-5}" width="10" height="10" fill="{c["bg"]}" stroke="{c["acc"]}" stroke-width="1.6" transform="rotate(45 {x} {ty})"/>')
        yy = (ty - 100, ty - 74, ty - 52) if up else (ty + 62, ty + 88, ty + 110)
        b.append(T(x, yy[0], date, "f-jb400", 10.5, c["acc"] if last else c["ink3"], "middle", 2))
        b.append(T(x, yy[1], title, "f-sg700", 18, c["ink"], "middle"))
        b.append(T(x, yy[2], sub, "f-sg500", 13, c["ink2"], "middle"))
        b.append('</g>')
    b.append(T(32, 38, "T/LINE", "f-jb700", 10.5, c["acc"], ls=2))
    b.append(T(W - 32, H - 26, "TO BE CONTINUED", "f-jb400", 10, c["ink3"], "end", 2.4))
    return finalize(W, H, "".join(b), FADEUP + PING, "Milestones: " + "; ".join(f"{d} {t} {s}" for d, t, s in ev), defs)


# --------------------------------------------------------------------------- footer
def footer(c, theme):
    W, H = 1200, 330
    defs = (
        f'<clipPath id="fc"><rect width="{W}" height="{H}" rx="22"/></clipPath>'
        f'<linearGradient id="gf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["ink"]}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{c["ink"]}" stop-opacity="{.10 if theme=="dark" else .08}"/></linearGradient>'
        f'<radialGradient id="fh" cx="600" cy="140" r="360" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{c["acc"]}" stop-opacity="{.12 if theme=="dark" else .08}"/>'
        f'<stop offset="1" stop-color="{c["acc"]}" stop-opacity="0"/></radialGradient>')
    b = ['<g clip-path="url(#fc)">', f'<rect width="{W}" height="{H}" fill="{c["bg"]}"/>',
         f'<rect width="{W}" height="{H}" fill="url(#fh)"/>',
         stars(c, 240, (0, 0, W, H), 31, r_max=1.1),
         T(W / 2, H + 40, "0xr", "f-sg700", 250, "url(#gf)", "middle", -6),
         T(W / 2, H + 40, "0xr", "f-sg700", 250, "none", "middle", -6, f'stroke="{c["ink"]}" stroke-opacity=".10" stroke-width="1"')]
    b.append(T(W / 2, 62, "[ EOF  ·  0xr1ck0m3nd3r ]", "f-jb400", 11, c["ink3"], "middle", 2.4))
    b.append(T(W / 2, 122, "Follow the", "f-sg700", 44, c["ink"], "middle", -1))
    b.append(T(W / 2, 172, "evidence.", "f-sg700", 44, c["acc"], "middle", -1))
    bw = tw("Let's talk", "SG", 500, 16) + 46
    b.append(f'<rect x="{W/2-bw/2:.1f}" y="200" width="{bw:.1f}" height="40" rx="20" fill="{c["ink"]}"/>')
    b.append(T(W / 2, 225.5, "Let's talk", "f-sg500", 16, c["inv"], "middle"))
    b.append(T(32, H - 26, "PAULA MAGED  ·  0xr1ck0m3nd3r", "f-jb400", 10, c["ink3"], ls=2))
    b.append(T(W - 32, H - 26, "SOC  ·  BLUE TEAM  ·  IR", "f-jb400", 10, c["ink3"], "end", 2))
    b.append('</g>')
    b.append(f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="22" stroke="{c["line"]}" stroke-width="1.5"/>')
    return finalize(W, H, "".join(b), TWINKLE, "Follow the evidence. Let's talk.", defs)


# --------------------------------------------------------------------------- social pills
GH_PATH = ("M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04"
           "-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 "
           "1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22"
           "-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23"
           ".645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 "
           "0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12")


def pill(c, theme, key, label):
    H = 46
    W = int(20 + 19 + 11 + tw(label, "SG", 500, 15) + 22)
    b = [f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="{H/2-1}" fill="{c["s1"]}" stroke="{c["line2"]}" stroke-width="1.5"/>']
    ix, iy = 20, 13.5
    col = c["ink"]
    if key == "github":
        b.append(f'<path transform="translate({ix} {iy}) scale({19/24:.4f})" d="{GH_PATH}" fill="{col}"/>')
    elif key == "linkedin":
        b.append(f'<rect x="{ix}" y="{iy}" width="19" height="19" rx="4" fill="{col}"/>'
                 f'<g fill="{c["inv"]}"><rect x="{ix+3.8}" y="{iy+7.6}" width="2.9" height="8" rx=".5"/><circle cx="{ix+5.25}" cy="{iy+4.8}" r="1.7"/>'
                 f'<path d="M{ix+8.6} {iy+7.6} h2.7 v1.2 c.6-.9 1.5-1.4 2.8-1.4 2 0 2.9 1.2 2.9 3.4 v4.8 h-2.9 v-4.3 c0-1-.4-1.6-1.2-1.6 -1 0-1.4.7-1.4 1.7 v4.2 h-2.9z"/></g>')
    elif key == "portfolio":
        b.append(f'<g stroke="{col}" stroke-width="1.6" fill="none"><circle cx="{ix+9.5}" cy="{iy+9.5}" r="8.5"/>'
                 f'<ellipse cx="{ix+9.5}" cy="{iy+9.5}" rx="3.8" ry="8.5"/><path d="M{ix+1} {iy+9.5} H{ix+18}"/></g>'
                 f'<circle cx="{ix+9.5}" cy="{iy+9.5}" r="1.5" fill="{c["acc"]}"/>')
    elif key == "email":
        b.append(f'<g stroke="{col}" stroke-width="1.6" fill="none"><rect x="{ix}" y="{iy+2.5}" width="19" height="14" rx="2"/>'
                 f'<path d="M{ix+1} {iy+4} l8.5 6.3 8.5-6.3"/></g>'
                 f'<circle cx="{ix+9.5}" cy="{iy+10.3}" r="1.4" fill="{c["acc"]}"/>')
    elif key == "resume":
        b.append(f'<g stroke="{col}" stroke-width="1.6" fill="none" stroke-linejoin="round"><path d="M{ix+3} {iy} h9 l5 5 v14 H{ix+3} z"/>'
                 f'<path d="M{ix+12} {iy} v5 h5"/><path d="M{ix+6} {iy+12.5} h7M{ix+6} {iy+16} h4.5" stroke="{c["acc"]}"/></g>')
    b.append(T(ix + 30, 28.5, label, "f-sg500", 15, c["ink"]))
    return finalize(W, H, "".join(b), "", label), W


# --------------------------------------------------------------------------- README
def _v(theme, name):
    """Content hash appended to every image URL so browsers and GitHub's image
    proxy never serve a stale copy after a redesign or a telemetry refresh."""
    h = hashlib.sha1((OUT / theme / f"{name}.svg").read_bytes()).hexdigest()[:10]
    return f"assets/{theme}/{name}.svg?v={h}"


def pic(name, alt, width=None, height=None, href=None):
    wh = (f' width="{width}"' if width else "") + (f' height="{height}"' if height else "")
    p = (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{_v("dark", name)}">'
         f'<source media="(prefers-color-scheme: light)" srcset="{_v("light", name)}">'
         f'<img alt="{esc(alt)}" src="{_v("dark", name)}"{wh}></picture>')
    return f'<a href="{esc(href)}">{p}</a>' if href else p


def readme():
    d = DATA
    P = lambda inner: f'<p align="center">\n  {inner}\n</p>\n'
    out = ["<!--",
           "  Generated by scripts/build.py from data/profile.json. Edit the data, not this file.",
           "  Visuals live in assets/{dark,light}/ and are re-rendered daily by .github/workflows/profile.yml.",
           "  Brand system: 0xr brand kit (soc / light palettes, 0xr1ck0m3nd3r chip + pixel flask marks).",
           "-->", ""]
    out.append(P(pic("hero", d["hero_alt"], width="100%", href=d["site"])))
    out.append(P("\n  ".join(pic(f"s-{s['key']}", s["label"], height="38", href=s["url"]) for s in d["socials"])))
    out.append(P("SOC Analyst · Blue Team Operations · Detection Engineering · Incident Response<br/>\n"
                 "  <sub>Open to SOC / Blue Team / Security Engineering roles · Egypt · <b>0xr1ck0m3nd3r</b></sub>"))
    out.append("<br/>\n")
    out.append(P(pic("whoami", "whoami terminal: Paula Maged (0xr1ck0m3nd3r), SOC Analyst, blue team operator and builder", width="100%")))
    out.append(P(pic("method", "Method: " + " → ".join(d["method"]), width="100%")))
    out.append(P(pic("sec-profile", "01 Operating profile: how I approach defense", width="100%")))
    caps = d["capabilities"]
    for i in range(0, len(caps), 2):
        out.append(P("\n  ".join(pic(f"cap-{x['key']}", f"{x['title']}: {x['line1']} {x['line2']}", width="49%")
                                 for x in caps[i:i + 2])))
    out.append(P(pic("sec-builds", "02 Selected builds: shipped, open source and research", width="100%")))
    pr = d["projects"]
    for i in range(0, len(pr), 2):
        out.append(P("\n  ".join(pic(f"p-{x['key']}", f"{x['title']}: {' '.join(x['desc'])}", width="49%", href=x["url"])
                                 for x in pr[i:i + 2])))
    out.append(P(pic("sec-arsenal", "03 Arsenal: tools I work with", width="100%")))
    out.append(P(pic("stack", "Arsenal: Wazuh, Splunk, Suricata, Wireshark, Arkime, Velociraptor, Sysmon, Volatility, TheHive, Cortex, MISP, Python, SQL, Bash, Java, C++, JavaScript, PHP, Docker, Ansible, Linux, Active Directory, MITRE ATT&CK, NIST IR, Cyber Kill Chain, Scikit-learn, Pandas, LLMs and ML pipelines", width="100%")))
    out.append(P(pic("sec-evidence", "04 Evidence room: investigations, detections and lab notes", width="100%")))
    cs = d["cases"]
    for i in range(0, len(cs), 2):
        out.append(P("\n  ".join(pic(f"case-{x['key']}", f"{x['title']}: {' '.join(x['desc'])}", width="49%", href=x["url"])
                                 for x in cs[i:i + 2])))
    note = d["lab_note"]
    out.append(P(pic("lab-note", f"{note['title']}: {note['desc']}", width="100%", href=note["url"])))
    out.append(P(pic("sec-telemetry", "05 Telemetry: live from GitHub", width="100%")))
    out.append(P(pic("telemetry", "Live GitHub telemetry: contributions, active days, public repositories, languages and contribution heatmap", width="100%")))
    out.append(P(pic("sec-trajectory", "06 Trajectory: education, experience and milestones", width="100%")))
    out.append(P(pic("timeline", "Timeline: " + "; ".join(f"{a} {b} — {c}" for a, b, c in d["timeline"]), width="100%")))
    out.append("<br/>\n")
    out.append(P(pic("footer", "Follow the evidence. Let's talk.", width="100%", href=f"mailto:{d['email']}")))
    out.append(P(f'<a href="{d["site"]}"><b>pm-cybersec.github.io</b></a> &nbsp;·&nbsp; '
                 f'<a href="mailto:{d["email"]}"><b>{d["email"]}</b></a> &nbsp;·&nbsp; '
                 f'<a href="https://github.com/{d["login"]}"><b>@{d["login"]}</b></a>'))
    out += ["<br/>", "", "<details>", "<summary><b>How this profile is built</b></summary>", "", "<br/>", "",
            "No third-party widgets and no hotlinked stat cards. Every visual above is a hand-built SVG:", "",
            "- **`scripts/build.py`** renders each card in dark and light themes from `data/profile.json`, animated with CSS and SMIL, with subset-embedded fonts (Space Grotesk, JetBrains Mono) so it looks identical on every device.",
            "- **Brand system:** the `0xr` brand kit — the `soc` palette in dark mode (`#00ffcc` on `#0b1426`) and the light palette (`#0891b2` on `#f2f4f6`) — plus the `0xr1ck0m3nd3r` chip mark and pixel flask.",
            "- **Live telemetry** comes from the GitHub API and is re-rendered daily by **GitHub Actions** (`.github/workflows/profile.yml`).",
            "- `<picture>` with `prefers-color-scheme` switches between the dark and light sets automatically.", "", "</details>", ""]
    (ROOT / "README.md").write_text("\n".join(out), encoding="utf-8")


# --------------------------------------------------------------------------- main
def main():
    mode = "offline" if "--offline" in sys.argv else ("mock" if "--mock" in sys.argv else "live")
    st = load_stats(mode)
    for theme, c in THEMES.items():
        o = OUT / theme
        o.mkdir(parents=True, exist_ok=True)
        files = {
            "hero": hero(c, theme), "whoami": terminal(c, theme), "method": method(c, theme),
            "stack": stack(c, theme), "telemetry": telemetry(c, theme, st), "timeline": timeline(c, theme),
            "footer": footer(c, theme),
            "sec-profile": section(c, theme, "01", "OPERATING PROFILE", "HOW I APPROACH DEFENSE"),
            "sec-builds": section(c, theme, "02", "SELECTED BUILDS", "SHIPPED · OPEN SOURCE · RESEARCH"),
            "sec-arsenal": section(c, theme, "03", "ARSENAL", "TOOLS I WORK WITH"),
            "sec-evidence": section(c, theme, "04", "EVIDENCE ROOM", "INVESTIGATIONS · DETECTIONS · LAB NOTES"),
            "sec-telemetry": section(c, theme, "05", "TELEMETRY", "LIVE FROM GITHUB"),
            "sec-trajectory": section(c, theme, "06", "TRAJECTORY", "EDUCATION · EXPERIENCE · MILESTONES"),
        }
        for i, cap in enumerate(DATA["capabilities"]):
            files[f"cap-{cap['key']}"] = capability(c, theme, cap, i)
        for i, p in enumerate(DATA["projects"]):
            files[f"p-{p['key']}"] = project(c, theme, p, i)
        for i, case in enumerate(DATA["cases"]):
            files[f"case-{case['key']}"] = case_card(c, theme, case, i)
        files["lab-note"] = lab_note(c, theme, DATA["lab_note"])
        for s in DATA["socials"]:
            files[f"s-{s['key']}"], _ = pill(c, theme, s["key"], s["label"])
        for name, svg in files.items():
            (o / f"{name}.svg").write_text(svg, encoding="utf-8")
    readme()
    print(f"built {len(files)*2} svgs · mode={mode}")


if __name__ == "__main__":
    main()
