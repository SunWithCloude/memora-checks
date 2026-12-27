"""Every distinct paragraph of SQuAD 1.1 (dev and train) with its article, and the 300 questions of the two-year report.
usage: python3 make_corpus.py DATA BUILT OUT     DATA/squad holds dev-v1.1.json and train-v1.1.json; BUILT/squad-en comes from make_data.py"""
import hashlib, json, sys
from pathlib import Path

data, built, out = map(Path, sys.argv[1:4])
SHA = {"dev": "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9", "train": "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955"}
docs = {}
for part, sha in SHA.items():
    raw = (data / "squad" / f"{part}-v1.1.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == sha, f"{part} is not the file this study used"
    for article in json.loads(raw)["data"]:
        for p in article["paragraphs"]:
            docs.setdefault(p["context"], (f"{article['title']}#{len(docs)}", article["title"]))

def bucket(doc_id, buckets):  # a group that has nothing to do with the text: a customer, a language, a department
    return int(hashlib.sha256(doc_id.encode()).hexdigest(), 16) % buckets

rows = [{"id": i, "article": a, "half": bucket(i, 2), "tenth": bucket(i, 10), "hundredth": bucket(i, 100), "text": t} for t, (i, a) in docs.items()]
by_id = {r["id"]: r for r in rows}
questions = [json.loads(line) for line in open(built / "squad-en/questions.jsonl", encoding="utf-8")]
first = [json.loads(line)["id"] for line in open(built / "squad-en/docs.jsonl", encoding="utf-8")]
assert first == [r["id"] for r in rows[:len(first)]], "the dev paragraphs must keep the names of the earlier report"
for q in questions:
    q.pop("answer"), q.pop("window")
    q.update({k: by_id[q["relevant"][0]][k] for k in ("article", "half", "tenth", "hundredth")})
out.mkdir(parents=True, exist_ok=True)
for name, items in (("docs.jsonl", rows), ("questions.jsonl", questions)):
    (out / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
print(len(rows), "paragraphs,", len(questions), "questions;", len(first), "paragraphs are from dev")
