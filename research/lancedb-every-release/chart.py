"""Draw chart.svg: questions that hold their source in each LanceDB release. Standard library only.
usage: python chart.py"""
import datetime as dt
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOT_RUN = {"0.17.1"}
CHANGES = {"0.17.0": 278, "0.22.1": 253, "0.24.0": 146, "0.25.0": 231, "0.25.3": 277, "0.36.0": 281, "0.41.0": 282}  # from count.py
rows, value = [], None
for line in (HERE / "versions.txt").read_text().splitlines():
    version, released = line.split()
    value = CHANGES.get(version, value)
    if version not in NOT_RUN: rows.append((version, dt.date.fromisoformat(released[:10]), value))
W, H, L, R, T, B = 880, 440, 56, 40, 104, 48
first, last = rows[0][1], rows[-1][1]
x = lambda day: L + (W - L - R) * (day - first).days / (last - first).days
y = lambda v: T + (H - T - B) * (1 - v / 300)
path = f"M{x(first):.1f} {y(rows[0][2]):.1f}" + "".join(f"H{x(d):.1f}V{y(v):.1f}" for _, d, v in rows[1:])
o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">',
     '<title id="t">The first and last release look alike. The ones in between do not.</title>',
     '<desc id="d">Questions out of 300 with their source in the first five results, for 39 LanceDB releases from December 2024 to November 2026: 278 at first, 253 from 0.22.1, 146 from 0.24.0, 231 from 0.25.0, 277 from 0.25.3 and 282 in the last one.</desc>',
     '<style>.bg{fill:#fff}.ink{fill:#1f2328}.soft{fill:#59636e}.grid{stroke:#d1d9e0}.line{stroke:#0969da}.dot{fill:#0969da;stroke:#fff}@media (prefers-color-scheme:dark){.bg{fill:#0d1117}.ink{fill:#f0f6fc}.soft{fill:#9198a1}.grid{stroke:#3d444d}.line{stroke:#4493f8}.dot{fill:#4493f8;stroke:#0d1117}}</style>',
     f'<rect class="bg" width="{W}" height="{H}"/>',
     f'<text class="ink" x="{L}" y="36" font-size="20" font-weight="600">The first and last release look alike. The ones in between do not.</text>',
     f'<text class="soft" x="{L}" y="62" font-size="14">Questions, out of 300, with their source in the first five results. LanceDB full-text search, default settings.</text>']
for v in (0, 100, 200, 300):
    o.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/><text class="soft" x="{L - 10}" y="{y(v) + 4:.1f}" font-size="12" text-anchor="end">{v}</text>')
for day, name in ((dt.date(2025, 1, 1), "Jan 2025"), (dt.date(2025, 7, 1), "Jul 2025"), (dt.date(2026, 1, 1), "Jan 2026"), (dt.date(2026, 7, 1), "Jul 2026")):
    o.append(f'<text class="soft" x="{x(day):.1f}" y="{H - 20}" font-size="12" text-anchor="middle">{name}</text>')
o.append(f'<path class="line" d="{path}" fill="none" stroke-width="2"/>')
o += [f'<circle class="dot" cx="{x(d):.1f}" cy="{y(v):.1f}" r="4" stroke-width="1.5"/>' for _, d, v in rows]
at = {v: (x(d), y(n), n) for v, d, n in rows}
for v, dx, dy in (("0.17.0", 0, 24), ("0.22.1", -90, 5), ("0.24.0", -90, 5), ("0.25.0", 8, 24), ("0.25.3", 4, 24), ("0.42.1", -78, 24)):
    px, py, n = at[v]
    o.append(f'<text class="ink" x="{px + dx:.1f}" y="{py + dy:.1f}" font-size="14" font-weight="600">{n}</text><text class="soft" x="{px + dx + 32:.1f}" y="{py + dy:.1f}" font-size="14">{v}</text>')
(HERE / "chart.svg").write_text("\n".join(o) + "\n</svg>\n", encoding="utf-8")
