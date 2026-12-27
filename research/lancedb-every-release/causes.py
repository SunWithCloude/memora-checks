"""Two checks on the releases in the middle. usage: python causes.py WORK   (after every_release.py)

1. BM25 written here from its formula, with no search library, against each release's own text engine
   (stemming, stop words and accent folding off, so both sides read the same words).
2. The same query asking for every paragraph instead of ten. Nothing can be skipped, so the first five should not move."""
import json, math, re, subprocess, sys, tempfile
from collections import Counter, defaultdict
from pathlib import Path

VERSIONS = ["0.22.1", "0.23.0", "0.24.0", "0.24.3", "0.25.0", "0.25.2", "0.25.3", "0.42.1"]
PLAIN = {"use_tantivy": False, "stem": False, "remove_stop_words": False, "ascii_folding": False}
load = lambda path: [json.loads(line) for line in open(path, encoding="utf-8")]
data = Path(sys.argv[1]).resolve() / "built/squad-en"
docs, questions = load(data / "docs.jsonl"), load(data / "questions.jsonl")

if len(sys.argv) > 2:  # runs inside one release's environment
    import lancedb
    def top5(options, limit):
        table = lancedb.connect(tempfile.mkdtemp()).create_table("docs", [{"id": d["id"], "text": d["text"]} for d in docs])
        table.create_fts_index("text", **options)
        return [[h["id"] for h in table.search(q["question"], query_type="fts").limit(limit).to_list()[:5]] for q in questions]
    own = {**PLAIN, "stem": True, "remove_stop_words": True, "ascii_folding": True}
    print(json.dumps([top5(PLAIN, 10), top5(own, 10), top5(own, len(docs))]))
    sys.exit()

words = lambda text: re.findall(r"[^\W_]+", text.lower())
counts = [Counter(words(d["text"])) for d in docs]
length = [sum(c.values()) for c in counts]
average, postings = sum(length) / len(docs), defaultdict(list)
for i, c in enumerate(counts):
    for word, n in c.items(): postings[word].append((i, n))
def bm25(question):
    score = defaultdict(float)
    for word in words(question):
        found = postings.get(word, [])
        idf = math.log((len(docs) - len(found) + .5) / (len(found) + .5) + 1)
        for i, n in found: score[i] += idf * n * 2.2 / (n + 1.2 * (.25 + .75 * length[i] / average))
    return {docs[i]["id"] for i in sorted(score, key=score.get, reverse=True)[:5]}
truth = [bm25(q["question"]) for q in questions]
hits = lambda lists: sum(q["relevant"][0] in ids for q, ids in zip(questions, lists))
print("formula alone:", hits(truth), "of 300 hold their source")
for v in VERSIONS:
    python = Path(sys.argv[1]).resolve() / "env" / v / "bin/python"
    plain, ten, everything = json.loads(subprocess.run([python, "-W", "ignore", __file__, sys.argv[1], "inside"], capture_output=True, text=True, check=True).stdout.splitlines()[-1])
    same = sum(set(a) == b for a, b in zip(plain, truth))
    print(f"{v:>7}  same first five as the formula: {same:>3} of 300   source held asking for 10: {hits(ten)}, for all {len(docs)}: {hits(everything)}")
