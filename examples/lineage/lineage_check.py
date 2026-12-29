"""Did an index update lose evidence, once old chunk IDs are mapped to new ones?

    pip install memora-checks
    python lineage_check.py gold.json before.json after.json --lineage lineage.json --k 5
    python lineage_check.py gold.json before.json after.json --lineage lineage.json --reloaded reloaded.json --k 5

gold.json      {"q1": [["c1", "c7"], ["c4"]]}     every inner list is one piece of evidence the answer needs;
                                                  any chunk in it is enough. IDs are the ones before the update.
before.json    {"q1": ["c1", "c9", ...]}          ranked chunk IDs per query. Same for after.json and reloaded.json.
lineage.json   {"c1": {"c1a": "verified", "c1b": "inferred"}}   new IDs per old ID. An old ID mapped to {} is gone.
                                                  "verified" = someone or something checked it against the original span.

Exit 0: nothing lost. 1: evidence lost. 2: the files do not fit together. 3: nothing lost, but only if inferred
mappings are right, so those need a review before you trust the result.
"""
import argparse
import json
import sys

from memora_checks.ranked import compare


def load(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def check(gold, runs, lineage):
    problems = []
    for name, run in runs.items():
        for query in sorted(set(gold) ^ set(run)):
            problems.append(f"{name}: query {query!r} is in {'gold' if query in gold else 'the run'} only")
        for query, ids in run.items():
            if len(set(ids)) != len(ids):
                problems.append(f"{name}: query {query!r} repeats a chunk ID")
    for query, pieces in gold.items():
        if not pieces or not all(pieces):
            problems.append(f"gold: query {query!r} has no evidence, or an empty piece")
    for old, new in lineage.items():
        for chunk, status in new.items():
            if status not in ("verified", "inferred"):
                problems.append(f"lineage: {old!r} -> {chunk!r} has status {status!r}")
    return problems


def after_ids(piece, lineage, statuses):
    """IDs that carry this piece of evidence after the update. An ID with no lineage line keeps its name."""
    found = set()
    for old in piece:
        found |= {new for new, status in lineage[old].items() if status in statuses} if old in lineage else {old}
    return found


def rows(gold, run, carriers):
    """One case per piece of evidence. The first chunk that carries it stands for the piece, at its own rank."""
    out = {}
    for query, pieces in gold.items():
        for number, piece in enumerate(pieces, 1):
            name, wanted, seen, ranked = " or ".join(piece), carriers(piece), False, []
            for chunk in run[query]:
                hit = chunk in wanted and not seen
                ranked.append(name if hit else f"chunk {chunk}")
                seen = seen or hit
            out[f"{query} / evidence {number}"] = ([name], ranked, False, query)
    return out


def lost(old, new, k):
    return {row["id"]: row["lost"][0] for row in compare(old, new, k)["worse"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("gold", "before", "after"):
        parser.add_argument(name)
    parser.add_argument("--lineage")
    parser.add_argument("--reloaded", help="the updated index again, after saving it and loading it back")
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args(argv)
    gold, lineage = load(args.gold), load(args.lineage) if args.lineage else {}
    runs = {"before": load(args.before), "after": load(args.after)}
    if args.reloaded:
        runs["reloaded"] = load(args.reloaded)
    problems = check(gold, runs, lineage)
    if problems:
        print("The files do not fit together:", *problems, sep="\n  ")
        return 2

    pieces = [piece for query in gold.values() for piece in query]
    kept = sorted({old for piece in pieces for old in piece if old not in lineage})
    print(f"{len(gold)} queries, {len(pieces)} pieces of evidence, first {args.k} results")
    if lineage and kept:
        more = f" and {len(kept) - 5} more" if len(kept) > 5 else ""
        print(f"No lineage line, so taken as unchanged: {', '.join(kept[:5])}{more}")

    base = rows(gold, runs["before"], set)
    absent = [key for key, (name, ranked, *_) in base.items() if name[0] not in ranked[: args.k]]
    if absent:
        print(f"Already missing before the update: {', '.join(absent)}")
    status = 0
    for name in list(runs)[1:]:
        strict = lost(base, rows(gold, runs[name], lambda p: after_ids(p, lineage, ("verified",))), args.k)
        loose = lost(base, rows(gold, runs[name], lambda p: after_ids(p, lineage, ("verified", "inferred"))), args.k)
        review = [key for key in strict if key not in loose]
        print(f"\n{name}: {len(loose)} lost, {len(review)} kept only through an inferred mapping")
        for key, piece in loose.items():
            print(f"  LOST   {key}: {piece['source']}, rank {piece['before']} -> {piece['after'] or 'not returned'}")
        for key in review:
            print(f"  REVIEW {key}: check its inferred mapping against the original span")
        status = 1 if loose else status or (3 if review else 0)
    return status


if __name__ == "__main__":
    sys.exit(main())
