"""Draw chart.svg: questions that hold their source before and after the upgrade. Standard library only.
usage: python chart.py"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
# lowest and highest of five builds in 0.8.7, the same in 1.0.0, and exact search. From count.py.
ROWS = [("IVFFlat, 100 lists", None), ("No filter", (142, 169, 215, 217, 230)), ("Filter that keeps 1 in 10", (163, 190, 253, 259, 276)), ("Filter that keeps 1 in 100", (164, 193, 262, 270, 293)),
        ("HNSW", None), ("No filter", (227, 230, 227, 230, 230)), ("Filter that keeps 1 in 10", (268, 271, 269, 272, 276)), ("Filter that keeps 1 in 100", (270, 273, 283, 285, 293))]
W, L, R, T, STEP = 880, 220, 40, 128, 44
H = T + STEP * len(ROWS) + 44
x = lambda v: L + (W - L - R) * (v - 100) / 200
o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">',
     '<title id="t">Same index, same questions, one upgrade</title>',
     '<desc id="d">Questions out of 300 with their source in the first five results, lowest and highest of five builds. IVFFlat with 100 lists: 142 to 169 in pgvector 0.8.7 and 215 to 217 in 1.0.0 with no filter; 163 to 190 and 253 to 259 with a filter that keeps one paragraph in ten; 164 to 193 and 262 to 270 with one in a hundred. HNSW: 227 to 230 in both with no filter; 268 to 271 and 269 to 272; 270 to 273 and 283 to 285. Exact search finds 230, 276 and 293.</desc>',
     '<style>.bg{fill:#fff}.ink{fill:#1f2328}.soft{fill:#59636e}.grid{stroke:#d1d9e0}.old{fill:#818b98}.new{fill:#0969da}.exact{stroke:#1f2328}.halo{fill:#fff;stroke:#fff;stroke-width:4px}@media (prefers-color-scheme:dark){.bg{fill:#0d1117}.ink{fill:#f0f6fc}.soft{fill:#9198a1}.grid{stroke:#3d444d}.old{fill:#9198a1}.new{fill:#4493f8}.exact{stroke:#f0f6fc}.halo{fill:#0d1117;stroke:#0d1117}}</style>',
     f'<rect class="bg" width="{W}" height="{H}"/>',
     '<text class="ink" x="24" y="36" font-size="20" font-weight="600">Same index, same questions, one upgrade</text>',
     '<text class="soft" x="24" y="62" font-size="14">Questions, out of 300, with their source in the first five results. Lowest to highest of five builds, default settings.</text>',
     '<rect class="old" x="24" y="82" width="22" height="10" rx="5"/><text class="soft" x="54" y="92" font-size="14">pgvector 0.8.7</text>',
     '<rect class="new" x="176" y="82" width="22" height="10" rx="5"/><text class="soft" x="206" y="92" font-size="14">1.0.0, same index</text>',
     '<line class="exact" x1="354" x2="354" y1="78" y2="96" stroke-width="2"/><text class="soft" x="364" y="92" font-size="14">exact search, no index</text>']
bottom = T + STEP * len(ROWS)
for v in (100, 150, 200, 250, 300):
    o.append(f'<line class="grid" x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{T - 8}" y2="{bottom}"/><text class="soft" x="{x(v):.1f}" y="{bottom + 20}" font-size="12" text-anchor="middle">{v}</text>')
def bar(kind, a, b, y): return f'<rect class="{kind}" x="{x(a) - 5:.1f}" y="{y:.1f}" width="{x(b) - x(a) + 10:.1f}" height="10" rx="5"/>'
for n, (name, v) in enumerate(ROWS):
    y = T + STEP * n + STEP / 2
    if v is None:
        o.append(f'<text class="ink" x="24" y="{y + 9:.1f}" font-size="15" font-weight="600">{name}</text>'); continue
    a, b, c, d, e = v
    o.append(f'<text class="ink" x="24" y="{y + 5:.1f}" font-size="14">{name}</text>')
    o += [bar("old", a, b, y - 12), bar("new", c, d, y + 2), f'<line class="exact" x1="{x(e):.1f}" x2="{x(e):.1f}" y1="{y - 16:.1f}" y2="{y + 16:.1f}" stroke-width="2"/>']
    for at, up, words, look in ((a, 3, f"{a} to {b}", 'class="soft"'), (c, -11, f"{c} to {d}", 'class="ink" font-weight="600"')):
        for kind in (look.replace("soft", "halo").replace("ink", "halo"), look):   # a line of background under the words, so the grid does not cross them
            o.append(f'<text {kind} x="{x(at) - 12:.1f}" y="{y - up:.1f}" font-size="12" text-anchor="end">{words}</text>')
(HERE / "chart.svg").write_text("\n".join(o) + "\n</svg>\n", encoding="utf-8")
