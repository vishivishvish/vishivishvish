#!/usr/bin/env python3
"""Generate a commit-reactive animated pixel-art GitHub profile banner.

All art and code here are 100% original. Python 3 standard library only.
"""

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

USER = "vishivishvish"
GRAPHQL_URL = "https://api.github.com/graphql"
OUT_SVG = "banner.svg"
WIDTH, HEIGHT = 860, 250

BG = "#0b1020"
PANEL = "#111936"
BORDER = "#2a3a5e"
CYAN = "#22d3ee"
CRIMSON = "#ef4444"
GOLD = "#fbbf24"
INK = "#e2e8f0"
MUTED = "#94a3b8"
ROBE = "#f8fafc"
SKIN_SHADOW = "#0b1020"
ARM = "#cbd5e1"
DESK = "#1e293b"


def get_github_token():
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    try:
        out = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True, text=True, timeout=15,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return None


def graphql_query(token, query, variables=None):
    payload = {"query": query}
    if variables:
        payload["variables"] = variables
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL, data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "vanya-banner-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_stats():
    """Return a dict of stats. Never raises."""
    stats = {
        "week": 0,
        "streak": 0,
        "year": 0,
        "repos": 0,
        "calendar": [],
    }
    token = get_github_token()
    if not token:
        return stats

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
              }
            }
          }
        }
        repositories(privacy: PUBLIC, ownerAffiliations: OWNER, first: 1) {
          totalCount
        }
      }
    }
    """
    try:
        result = graphql_query(token, query, {"login": USER})
        user = result.get("data", {}).get("user")
        if not user:
            return stats
        cc = user.get("contributionsCollection", {})
        cal = cc.get("contributionCalendar", {})
        stats["year"] = cal.get("totalContributions", 0)
        stats["repos"] = user.get("repositories", {}).get("totalCount", 0)
        calendar = []
        weeks = cal.get("weeks", [])
        week_total = 0
        for w in weeks:
            for d in w.get("contributionDays", []):
                calendar.append((d.get("date"), d.get("contributionCount", 0)))
        if weeks:
            week_total = sum(
                d.get("contributionCount", 0) for d in weeks[-1].get("contributionDays", [])
            )
        # past 7 days (rolling), not just the current calendar week
        stats["week"] = sum(c for _, c in calendar[-7:]) if calendar else week_total
        stats["calendar"] = calendar
        stats["streak"] = compute_streak(calendar)
    except Exception as exc:  # noqa: BLE001
        print(f"warning: GraphQL fetch failed ({exc}); using fallbacks", file=sys.stderr)
        fallback_stats(stats)
    return stats


def compute_streak(calendar):
    """Consecutive-day contribution streak ending today (count days with count>0)."""
    if not calendar:
        return 0
    today = datetime.now(timezone.utc).date()
    streak = 0
    day = today
    cal_map = {}
    for date_str, count in calendar:
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            continue
        cal_map[d] = count
    while cal_map.get(day, 0) > 0:
        streak += 1
        day -= timedelta(days=1)
    return streak


def fallback_stats(stats):
    """Fallback via public REST endpoints (no token)."""
    def get(url):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "vanya-banner-generator"}
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    user = get(f"https://api.github.com/users/{USER}")
    if user:
        stats["repos"] = user.get("public_repos", 0)
    events = get(f"https://api.github.com/users/{USER}/events/public?per_page=100")
    if events:
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        cnt = 0
        for ev in events:
            try:
                created = datetime.strptime(
                    ev.get("created_at", ""), "%Y-%m-%dT%H:%M:%SZ"
                ).replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                continue
            if created >= week_ago and ev.get("type") in (
                "PushEvent", "PullRequestEvent", "IssuesEvent", "CreateEvent",
            ):
                cnt += ev.get("payload", {}).get("size", 1) if ev.get("type") == "PushEvent" else 1
        stats["week"] = cnt
        stats["streak"] = min(cnt // 2, 30) if cnt else 0


def mood_for(week):
    if week >= 30:
        return "SYNCHRONIZED"
    if week >= 12:
        return "LOCKED IN"
    if week >= 3:
        return "BUILDING"
    return "STEALTH MODE"


def escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def rect(x, y, w, h, fill, opacity=None):
    op = f' opacity="{opacity}"' if opacity is not None else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"{op} shape-rendering="crispEdges" />'


def text(x, y, content, fill=INK, size=13, anchor="start", klass="text", style=""):
    return (
        f'<text x="{x}" y="{y}" class="{klass}" fill="{fill}" font-size="{size}" '
        f'font-family="Courier New, Courier, monospace" text-anchor="{anchor}" style="{style}">{escape(content)}</text>'
    )


def build_svg(stats):
    week = stats["week"]
    streak = stats["streak"]
    year = stats["year"]
    repos = stats["repos"]
    mood = mood_for(week)

    sync_pct = min(100, week * 5)
    segments = 12
    filled = max(0, min(segments, round(sync_pct / 100 * segments)))

    svg = []
    svg.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
               f'width="{WIDTH}" height="{HEIGHT}" role="img" '
               f'aria-label="Commit-reactive animated pixel banner for vishivishvish">')
    svg.append(f'<title>Animus Terminal // Vishnu - commit-reactive pixel banner</title>')
    svg.append('<defs>')
    svg.append('<style type="text/css"><![CDATA[')
    svg.append(f'  .text {{ fill: {INK}; font-family: "Courier New", Courier, monospace; }}')
    svg.append(f'  .muted {{ fill: {MUTED}; font-family: "Courier New", Courier, monospace; }}')
    svg.append('  @keyframes speechCycle {')
    svg.append('    0%, 48% { opacity: 1; }')
    svg.append('    52%, 100% { opacity: 0; }')
    svg.append('  }')
    svg.append('  @keyframes speechCycleB {')
    svg.append('    0%, 48% { opacity: 0; }')
    svg.append('    52%, 100% { opacity: 1; }')
    svg.append('  }')
    svg.append('  @keyframes typePulse {')
    svg.append('    0%, 50% { opacity: 1; }')
    svg.append('    51%, 100% { opacity: 0.35; }')
    svg.append('  }')
    svg.append('  @keyframes packetBob {')
    svg.append('    0%, 100% { transform: translateY(0); }')
    svg.append('    50% { transform: translateY(-6px); }')
    svg.append('  }')
    svg.append('  @keyframes glowPulse {')
    svg.append('    0%, 100% { opacity: 0.55; filter: brightness(1); }')
    svg.append('    50% { opacity: 0.9; filter: brightness(1.4); }')
    svg.append('  }')
    svg.append(']]></style>')
    svg.append('</defs>')

    # Background
    svg.append(rect(0, 0, WIDTH, HEIGHT, BG))

    # Outer pixel border card
    svg.append(rect(8, 8, WIDTH - 16, HEIGHT - 16, PANEL))
    svg.append(f'<rect x="8" y="8" width="{WIDTH-16}" height="{HEIGHT-16}" fill="none" '
               f'stroke="{BORDER}" stroke-width="4" shape-rendering="crispEdges" />')
    svg.append(f'<rect x="12" y="12" width="{WIDTH-24}" height="3" fill="{CYAN}" opacity="0.35" />')
    svg.append(f'<rect x="12" y="{HEIGHT-15}" width="{WIDTH-24}" height="3" fill="{CRIMSON}" opacity="0.35" />')

    # ===== HEADER TITLE (one clean line across the top) =====
    svg.append(text(100, 30, "ANIMUS TERMINAL // VISHNU", fill=INK, size=20, klass="text"))

    # ===== LEFT SCENE: speech bubble + hooded coder + desk + monitor =====
    # Speech bubble (top-left, clear of title, character head, and desk)
    bx, by = 40, 46
    bw, bh = 230, 56
    svg.append(rect(bx, by, bw, bh, "#0f172a"))
    svg.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="none" '
               f'stroke="{CRIMSON}" stroke-width="3" shape-rendering="crispEdges" />')
    # bubble tail
    svg.append(f'<polygon points="{bx+200},{by+bh} {bx+220},{by+bh} {bx+210},{by+bh+12}" '
               f'fill="#0f172a" stroke="{CRIMSON}" stroke-width="3" stroke-linejoin="round" />')
    bcx = bx + bw / 2
    svg.append(text(bcx, by + 20, "hi, i'm vishnu", size=13, anchor="middle",
                    style="animation: speechCycle 6s infinite;"))
    svg.append(text(bcx, by + 20, "ai products @ great learning", size=13, anchor="middle",
                    style="animation: speechCycleB 6s infinite;"))
    svg.append(text(bcx, by + 42, escape(mood), fill=MUTED, size=10, anchor="middle",
                    style="animation: speechCycle 6s infinite;"))
    svg.append(text(bcx, by + 42, "animus sync active", fill=MUTED, size=10, anchor="middle",
                    style="animation: speechCycleB 6s infinite;"))

    # Hooded assassin/coder pixel sprite (origin ox, oy)
    ox, oy = 290, 100
    # Pointed hood (cream/white)
    svg.append(f'<polygon points="{ox+22},{oy-6} {ox+60},{oy+14} {ox+4},{oy+14}" fill="{ROBE}" />')
    svg.append(rect(ox + 4, oy + 14, 56, 22, ROBE))
    svg.append(rect(ox + 14, oy + 6, 36, 12, ROBE))
    # Shadowed face opening + two glowing cyan eyes
    svg.append(rect(ox + 14, oy + 22, 36, 14, SKIN_SHADOW))
    svg.append(rect(ox + 18, oy + 26, 4, 4, CYAN))
    svg.append(rect(ox + 34, oy + 26, 4, 4, CYAN))
    # Shoulders/robe
    svg.append(rect(ox, oy + 42, 60, 44, ROBE))
    # Red sash accent
    svg.append(rect(ox + 10, oy + 62, 40, 6, CRIMSON))
    svg.append(rect(ox + 24, oy + 64, 12, 2, GOLD))
    # Arms reaching to keyboard
    svg.append(rect(ox - 10, oy + 50, 14, 24, ARM))
    svg.append(rect(ox + 56, oy + 50, 14, 24, ARM))
    # Animated typing hands
    svg.append(f'<g class="type-hands" style="animation: typePulse 1.2s infinite;">')
    svg.append(rect(ox - 10, oy + 72, 10, 10, CYAN))
    svg.append(rect(ox + 52, oy + 72, 10, 10, CYAN))
    svg.append('</g>')
    # Legs (seated)
    svg.append(rect(ox + 14, oy + 82, 14, 20, SKIN_SHADOW))
    svg.append(rect(ox + 32, oy + 82, 14, 20, SKIN_SHADOW))
    # Desk
    svg.append(rect(ox - 28, oy + 90, 198, 12, DESK))
    svg.append(rect(ox - 28, oy + 90, 198, 3, "#475569"))

    # Glowing cyan monitor with code, to the right of the coder
    mx, my = ox + 62, oy + 12
    svg.append(rect(mx - 6, my - 6, 82, 74, CYAN, opacity=0.10))
    svg.append(rect(mx, my, 70, 62, SKIN_SHADOW))
    svg.append(rect(mx, my, 70, 4, DESK))
    svg.append(rect(mx + 28, my + 60, 14, 10, DESK))
    svg.append(rect(mx + 22, my + 68, 26, 4, DESK))
    svg.append(text(mx + 6, my + 14, "// animus://sync", fill=CYAN, size=7))
    svg.append(text(mx + 6, my + 24, "git commit -m 'feat'", fill=CYAN, size=7))
    svg.append(text(mx + 6, my + 34, "[ok] deployed", fill=CYAN, size=7))

    # Falling/pulsing glowing commit packet (cyan/gold diamond) near the monitor
    pkx, pky = mx + 50, my - 14
    svg.append(f'<g style="animation: packetBob 2s infinite ease-in-out;">')
    svg.append(rect(pkx - 10, pky - 10, 20, 20, CYAN, opacity=0.2))
    svg.append(f'<polygon points="{pkx},{pky-7} {pkx+7},{pky} {pkx},{pky+7} {pkx-7},{pky}" '
               f'fill="{CYAN}" />')
    svg.append(rect(pkx - 2, pky - 7, 4, 3, GOLD))
    svg.append('</g>')

    # ===== RIGHT HUD PANEL (even spacing, fits y=40..232) =====
    px0, py0 = 540, 40
    pw = 300
    panel_h = 180
    svg.append(rect(px0, py0, pw, panel_h, PANEL))
    svg.append(f'<rect x="{px0}" y="{py0}" width="{pw}" height="{panel_h}" fill="none" '
               f'stroke="{BORDER}" stroke-width="3" shape-rendering="crispEdges" />')
    svg.append(f'<rect x="{px0+6}" y="{py0+6}" width="{pw-12}" height="3" fill="{CYAN}" opacity="0.5" />')

    # Two-column rows: label left, value right-aligned
    val_x = px0 + pw - 12
    rows = [
        ("MOOD", escape(mood), CRIMSON if week == 0 else (CYAN if week >= 12 else GOLD)),
        ("THIS WEEK", f"{week} commits", CYAN),
        ("STREAK", f"{streak} days", GOLD),
        ("REPOS", f"{repos} public", CYAN),
        ("YEAR", f"{year} contributions", MUTED),
    ]
    yy = py0 + 16
    for label, value, color in rows:
        svg.append(text(px0 + 14, yy, label, fill=MUTED, size=12, klass="label"))
        svg.append(text(val_x, yy, value, fill=color, size=16, anchor="end", klass="value"))
        yy += 26

    # ANIMUS SYNC segmented bar
    bar_label_y = py0 + 150
    bar_top = bar_label_y + 14
    bar_x = px0 + 14
    bar_w = pw - 28
    bar_h = 12
    svg.append(text(px0 + 14, bar_label_y, "ANIMUS SYNC", fill=MUTED, size=12, klass="label"))
    svg.append(rect(bar_x, bar_top, bar_w, bar_h, "#0f172a"))
    svg.append(f'<rect x="{bar_x}" y="{bar_top}" width="{bar_w}" height="{bar_h}" fill="none" '
               f'stroke="{BORDER}" stroke-width="2" shape-rendering="crispEdges" />')
    seg_w = (bar_w - 2) / segments
    for i in range(segments):
        fill = CYAN if i < filled else "#1e293b"
        sx_seg = bar_x + 1 + i * seg_w
        svg.append(f'<rect x="{sx_seg:.1f}" y="{bar_top+1}" width="{seg_w-1:.1f}" height="{bar_h-2}" '
                   f'fill="{fill}" shape-rendering="crispEdges" />')
    svg.append(text(px0 + pw - 14, bar_label_y, f"{sync_pct}%", fill=CYAN, size=12, anchor="end", klass="value"))

    svg.append('</svg>')
    return "\n".join(svg)


def main():
    stats = fetch_stats()
    print(f"week={stats['week']} streak={stats['streak']} year={stats['year']} repos={stats['repos']} mood={mood_for(stats['week'])}")
    svg = build_svg(stats)
    with open(OUT_SVG, "w") as f:
        f.write(svg)
    print(f"wrote {OUT_SVG}")


if __name__ == "__main__":
    main()
