"""Count what each release lost and found, and what the first and last release alone show.
usage: python count.py            the six files in runs/, enough for every number in the README's table
       python count.py WORK/out   every release run by every_release.py"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
order = [line.split()[0] for line in (HERE / "versions.txt").read_text().splitlines()]
folder = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "runs"

def held(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {r.get("question") or r["id"] for r in rows if set(r["relevant"]) & set(r["retrieved"][:5])}, len(rows)

has = {}
for v in order:
    files = sorted((folder / v).glob("*.jsonl")) if (folder / v).is_dir() else [folder / f"{v}.jsonl"]
    if files and files[0].exists():
        runs = [held(f) for f in files]
        if any(r != runs[0] for r in runs): sys.exit(f"{v}: the runs disagree on which questions hold their source")
        has[v], total = runs[0]
kept = list(has)
lost, back, again = set(), set(), set()
print(f"{kept[0]:>8}  {len(has[kept[0]])} of {total}")
for a, b in zip(kept, kept[1:]):
    down, up = has[a] - has[b], has[b] - has[a]
    again |= down & lost; back |= up & lost; lost |= down
    if down or up: print(f"{b:>8}  {len(has[b])} of {total}   lost {len(down):>3}   found {len(up):>3}")
first, last = has[kept[0]], has[kept[-1]]
print(f"\nfirst against last only: {len(first - last)} lost, {len(last - first)} found")
print(f"release by release: {len(lost)} lost at some point; {len(lost & last)} of them hold their source in {kept[-1]}; {len(again)} were lost more than once")
