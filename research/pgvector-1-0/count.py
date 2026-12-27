"""Count what the upgrade lost and found, and check the cause. usage: python3 count.py OUT [INDEX ...]     (OUT is WORK/out, or the unpacked runs)"""
import json, math, statistics, sys
from pathlib import Path

out, only = Path(sys.argv[1]), sys.argv[2:]
FILTERS = ["none", "half", "tenth", "hundredth", "article"]

def load(folder): return {f.stem: [json.loads(l) for l in open(f, encoding="utf-8")] for f in sorted(folder.glob("*.jsonl"))}
def held(rows, k): return {r["id"] for r in rows if set(r["relevant"]) & set(r["retrieved"][:k])}
def sign(a, b): return min(1, 2 * sum(math.comb(a + b, i) for i in range(min(a, b) + 1)) / 2 ** (a + b))
def span(x): return str(min(x)) if min(x) == max(x) else f"{min(x)} to {max(x)}"

for index in only or [p.name for p in sorted(out.iterdir()) if p.is_dir()]:
    root = out / index
    print(f"\n## {index}\n| Search | 0.8.7 | 1.0.0, same index | Lost | Found | p | 1.0.0, rebuilt | Exact | Under 10 rows, 0.8.7 | 1.0.0 |\n|" + "---|" * 10)
    for f in FILTERS + ["none-limit100"]:
        k = 100 if "limit" in f else 5
        old, new, again, exact = (load(root / s / f) for s in ("0.8.7", "1.0.0", "1.0.0-rebuilt", "1.0.0-exact"))
        a, b = [held(r, k) for r in old.values()], [held(r, k) for r in new.values()]
        lost, found = set.intersection(*a) - set.union(*b), set.intersection(*b) - set.union(*a)
        limit = 100 if k == 100 else 10
        short = [[sum(len(r["retrieved"]) < limit for r in rows) for rows in runs.values()] for runs in (old, new)]
        print(f"| {f} | {span([len(x) for x in a])} | {span([len(x) for x in b])} | {len(lost)} | {len(found)} | {sign(len(lost), len(found)):.2g} | "
              + (span([len(held(r, k)) for r in again.values()]) if again else "") + " | " + (span([len(held(r, k)) for r in exact.values()]) if exact else "") + f" | {span(short[0])} | {span(short[1])} |")
        if lost: print("  lost:", sorted(lost))
    rank = lambda r: next((n for n, d in enumerate(r["retrieved"], 1) if d in r["relevant"]), 99)
    for f in FILTERS:
        old, new = load(root / "0.8.7" / f), load(root / "1.0.0" / f)
        exact = {r["id"]: rank(r) for r in load(root / "1.0.0-exact" / f)["1"]}
        gone = [held(old[b], 5) - held(new[b], 5) for b in old]
        came = [held(new[b], 5) - held(old[b], 5) for b in old]
        at = [exact[i] for g in gone for i in g]
        closest = {i for i, r in exact.items() if r == 1}
        absent = lambda runs: [sum(rank(r) == 99 for r in rows if r["id"] in closest) for rows in runs.values()]
        size = [len(r["retrieved"]) for rows in old.values() for r in rows]
        print(f"{f:>10}: index by index, lost {span([len(g) for g in gone])}, found {span([len(c) for c in came])}; best exact rank of a lost source {min(at) if at else '-'}; "
              f"rows returned by 0.8.7, median {statistics.median(size):g}; source closest of all in {len(closest)}, absent from the ten rows: {span(absent(old))} then {span(absent(new))}")
    lists = lambda s, f: {b: [r["retrieved"] for r in rows] for b, rows in load(root / s / f).items()}
    for f in FILTERS:
        same = lambda x, y: sum(p == q for b in x for p, q in zip(x[b], y[b]))
        o, n, os_, ns = (lists(s, f) for s in ("0.8.7", "1.0.0", "0.8.7-switched", "1.0.0-switched"))
        total = sum(map(len, o.values()))
        print(f"{f:>10}: same ten in the same order, of {total}: upgrade {same(o, n)}; 1.0.0 with the old setting = 0.8.7: {same(ns, o)}; 0.8.7 with the new setting = 1.0.0: {same(os_, n)}")
    said = [json.loads(p.read_text()) for p in sorted(root.glob("summary-*.json"))]
    for s in ("0.8.7", "1.0.0", "0.8.7-btree", "1.0.0-btree"):
        for f in FILTERS:
            if f"{s}/{f}" in said[0]: print(f"plans {s:>12} {f:>10}: ", "; ".join(sorted({json.dumps(x[f'{s}/{f}']['plans']) for x in said})), " hits", span([x[f"{s}/{f}"]["hit"] for x in said]))
