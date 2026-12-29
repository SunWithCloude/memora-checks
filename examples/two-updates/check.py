# SPDX-License-Identifier: Apache-2.0
"""Keep the offline example aligned with the public Checks parser and comparator."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAMES = ["baseline", "index-1", "index-2"]
FILES = [HERE / (name + ".jsonl") for name in NAMES]


def bundle():
    src = (ROOT / "javascript/src/ranked.js").read_text(encoding="utf-8")

    def block(start, stop):
        left = src.index(start)
        return src[left:src.index(stop, left)].strip().replace("export function ", "function ")

    engine = "\n\n".join([block("const KINDS", "/**"), block("function ids(", "const read ="),
                           block("// Four decimals", "/** Keep the questions")])
    fixtures = json.dumps([path.read_text(encoding="utf-8") for path in FILES]).replace("<", r"\u003c")
    return ("// BEGIN bundled sources\nconst checks = (() => {\n" + engine
            + "\nreturn {parse, compare};\n})();\nconst sample = " + fixtures + ";\n// END bundled sources")


def main():
    page = HERE / "review.html"
    html = page.read_text(encoding="utf-8")
    start = html.index("// BEGIN bundled sources")
    end = html.index("// END bundled sources") + len("// END bundled sources")
    output = html[:start] + bundle() + html[end:]
    public_page = ROOT / "docs" / "try" / "index.html"
    if sys.argv[1:] == ["--sync"]:
        public_page.parent.mkdir(parents=True, exist_ok=True)
        public_page.write_text(output, encoding="utf-8")
        page.write_text(output, encoding="utf-8")
    elif output != html or not public_page.exists() or public_page.read_text(encoding="utf-8") != html:
        raise SystemExit("Run python3 check.py --sync and review the diff")
    for a, b, metrics, ids in [
        (0, 1, [0.6, 0.6], [["booking-es"], ["hours"], ["location"]]),
        (1, 2, [0.6, 0.8], [[], ["booking-es"], []]),
        (0, 2, [0.6, 0.8], [[], ["hours"], ["location"]]),
    ]:
        pair = [str(FILES[a]), str(FILES[b]), "--k", "3", "--json"]
        reports = []
        for cmd in [[sys.executable, "examples/ranked/ranked_diff.py"], ["node", "javascript/cli/check.js"]]:
            proc = subprocess.run(cmd + pair, cwd=ROOT, stdout=subprocess.PIPE)
            if proc.returncode != int(bool(ids[0])):
                raise SystemExit(f"Unexpected exit code {proc.returncode} for {cmd}")
            reports.append(json.loads(proc.stdout))
        r = reports[0]
        if (r != reports[1] or r["mixed"] or [r["recall_before"], r["recall_after"]] != metrics
                or r["scored"] != 5 or r["abstentions"] != 1
                or [[x["id"] for x in r[k]] for k in ("worse", "better", "lower")] != ids):
            raise SystemExit(f"Unexpected results for {NAMES[a]} and {NAMES[b]}")
        print(f"{NAMES[a]} -> {NAMES[b]} OK")
    for path, rank in zip(FILES, [1, 4, 1]):
        rows = {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
        expected = rows["booking-es"]
        if (expected["relevant"] != ["policy-es-v2"] or expected["retrieved"].index("policy-es-v2") + 1 != rank
                or rows["booking-en"]["retrieved"][0] != "policy-en-v2" or rows["invoice"]["retrieved"]
                or rows["unlisted"]["retrieved"] or not rows["unlisted"]["abstain"]):
            raise SystemExit(f"Fixture changed in {path.name}")


if __name__ == "__main__":
    main()
