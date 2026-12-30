# SPDX-License-Identifier: Apache-2.0
"""Check which page revision each saved search hit came from.

Takes two files: the passages recorded at indexing time, and the ranked hits.
A hit the record cannot explain is incomplete evidence, never a pass.
Works offline with any search index. Python 3.10+, standard library only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "dify"))
from memora_dify.policy import evaluate  # the comparison you already ran, unchanged

EXIT = {"PASS": 0, "BLOCK": 1, "INVALID": 2}


class Stop(Exception):
    """The files cannot support a verdict. Exit 2, never a pass."""


def unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise Stop("A JSON object repeats a field.")
    return out


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (OSError, ValueError) as error:
        raise Stop(f"Cannot read {path}: {error}") from None


def text(value, name):
    if type(value) is not str or not value.strip():
        raise Stop(f"{name} must be text.")
    return value


def names(value, name):
    if type(value) is not list or not value:
        raise Stop(f"{name} must be a list with at least one item.")
    return [text(item, name) for item in value]


def load_record(data):
    """({page: current revision}, {passage ID: [records]})"""
    current = {text(page, "page"): text(revision, "current revision") for page, revision in data["current"].items()}
    if any("@" in page for page in current):
        raise Stop("Use page names without @.")
    passages = {}
    for row in data["passages"]:
        key, page, revision = (text(row[name], name) for name in ("id", "page", "revision"))
        if page not in current:
            raise Stop(f"{page} has passages but no current revision.")
        records = passages.setdefault(key, [])
        if records and records[0]["page"] != page:
            raise Stop(f"Passage {key} is recorded for two pages.")
        records.append({"page": page, "revision": revision, "hash": row.get("text_sha256")})
    return current, passages


def identify(hit, current, passages):
    """Which revision was this hit indexed from? Only the record may answer."""
    if hit is None:
        return {"state": "unknown", "why": "the hit has no passage ID"}
    if type(hit) is str:
        hit = {"id": hit}
    out, seen = {"passage": text(hit["id"], "hit ID")}, hit.get("text_sha256")
    records = passages.get(out["passage"])
    if not records:
        return {**out, "state": "unknown", "why": "the passage is not in the indexing record"}
    if seen:
        records = [row for row in records if row["hash"] in (None, seen)]
        if not records:
            return {**out, "state": "unknown", "why": "its text is not the text that was recorded"}
    page, revisions = records[0]["page"], {row["revision"] for row in records}
    hashes = {row["hash"] for row in records}
    # One ID under two revisions only counts when the text is known to be the same.
    if len(revisions) > 1 and (None in hashes or len(hashes) > 1):
        return {**out, "state": "unknown", "why": "the same ID is recorded for more than one revision"}
    if current[page] in revisions:
        return {**out, "state": "current", "page": page, "revision": current[page]}
    return {**out, "state": "retired", "page": page, "revision": records[-1]["revision"]}


def check(record, saved):
    try:
        current, passages = load_record(record)
        k, questions, rows, review = saved["k"], saved["questions"], [], []
        for question in questions:
            pages = names(question["pages"], "pages")
            if not set(pages) <= current.keys():
                raise Stop(f"{question['id']} asks for a page with no current revision.")
            hits = [identify(hit, current, passages) for hit in question["hits"]]
            for rank, hit in enumerate(hits[:k], 1):
                if hit["state"] != "current":
                    review.append({"question": question["id"], "rank": rank, **hit})
            sources = [hit["page"] if hit["state"] == "current" else
                       f"{hit['page']}@{hit['revision']}" if hit["state"] == "retired" else None for hit in hits]
            rows.append({"id": question["id"], "relevant": pages, "abstain": False, "retrieved": sources,
                         # The rule is fixed: every retired revision is forbidden.
                         "forbidden": sorted({source for source, hit in zip(sources, hits, strict=True)
                                              if hit["state"] == "retired"})})
    except (KeyError, TypeError, AttributeError) as error:
        raise Stop(f"A file has a missing or misplaced field ({error}).") from None
    run = json.dumps(rows)
    decision = evaluate(run, run, k, require_known_sources=True)
    return {"verdict": decision["verdict"], "error": decision["error"], "current": current, "hits_to_review": review,
            "missing": [{"question": row["id"], "pages": row["missing"]} for row in decision["findings"] if row["missing"]]}


def show(report):
    print(report["verdict"])
    if report["error"] and not report["hits_to_review"]:
        print(f"  {report['error']}")
    for hit in report["hits_to_review"]:
        where = f"  {hit['question']}: rank {hit['rank']}, "
        if hit["state"] == "retired":
            now = report["current"][hit["page"]]
            print(f"{where}{hit['passage']} is from {hit['page']}@{hit['revision']}, retired. Current is {now}")
        else:
            print(f"{where}{hit.get('passage', 'no ID')}: revision unknown, {hit['why']}")
    for row in report["missing"]:
        print(f"  {row['question']}: no current passage from {', '.join(row['pages'])}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("indexed", help="passages recorded at indexing time")
    parser.add_argument("hits", help="ranked hits, saved after the update")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = check(read(args.indexed), read(args.hits))
    except Stop as error:
        print(f"INVALID: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2)) if args.json else show(report)
    return EXIT[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
