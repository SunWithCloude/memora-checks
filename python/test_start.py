# SPDX-License-Identifier: Apache-2.0
"""memora-checks init and run, from zero, on small invented repositories."""

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memora_checks import comment
from memora_checks.start import _accepted, _belongs, _name, at_most, read_ids, read_sources

HERE = Path(__file__).resolve().parent
SEARCH = """
import re
from pathlib import Path
def words(text): return set(re.findall(r"[a-z]+", text.lower()))
def search(query, top_k=3):
    hits = [(len(words(query) & words(p.read_text())), p) for p in sorted(Path("docs").glob("*.md"))]
    return [{"text": p.read_text(), "source": p.as_posix()} for n, p in sorted(hits, key=lambda h: (-h[0], h[1]))[:top_k] if n]
"""
DOCS = {
    "docs/returns.md": "# Returns\n\n## Refund window\nThirty days.\n\n## Damaged items\nSend a photo.\n",
    "docs/billing.md": "# Billing\n\n## Download an invoice\nOpen settings.\n",
    "docs/shipping.md": "# Shipping\n\n## Delivery times\nThree to five days.\n",
}
# A library whose search is a method, with the documents and the questions of its own test in one file.
OWN_SET = {
    "engine.py": """
import re
from dataclasses import dataclass
@dataclass
class Note:
    id: str
    text: str
    source: str = ""
def words(text): return set(re.findall(r"[a-z]+", text.lower()))
class Index:
    def __init__(self, notes: list[Note]):
        self.notes = notes
    def pick(self, query: str | None = None, *, top_k: int = 2):
        ranked = sorted(((len(words(query) & words(note.text)), note) for note in self.notes), key=lambda pair: (-pair[0], pair[1].id))
        return {"status": "ok", "kept": [{"id": note.id, "text": note.text, "source": note.source} for n, note in ranked[:top_k] if n]}
""",
    "bench/set.json": json.dumps({
        "schema": "v1",
        "notes": [{"id": "ret", "text": "refund window thirty days", "source": "made-up"}, {"id": "bill", "text": "download an invoice", "source": "made-up"},
                  {"id": "ship", "text": "delivery times by country", "source": "made-up"}],
        "cases": [{"query": "refund window", "expected": ["ret"]}, {"query": "download invoice", "expected": ["bill"]},
                  {"query": "delivery times", "expected": ["ship"]}, {"query": "quantum whale", "expected": []}],
    }),
    "bench/compare.py": "import json\nfrom engine import Index, Note\ndata = json.load(open('bench/set.json'))\n"
                        "index = Index([Note(**note) for note in data['notes']])\nfor case in data['cases']:\n    print(index.pick(case['query']))\n",
}


class Start(unittest.TestCase):
    def setUp(self):
        self.place = tempfile.TemporaryDirectory()
        self.addCleanup(self.place.cleanup)
        self.root = Path(self.place.name).resolve() / "app"

    def make(self, files, git=True):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf8")
        if git:
            subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)

    def go(self, *args, code=0, **env):
        done = subprocess.run([sys.executable, "-m", "memora_checks", *args], cwd=self.root, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": str(HERE), **env})
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, code, said)
        return said

    def init(self, *args, code=0, **env):
        """What a script or a coding agent does: ask first and, when it does not go on alone, name the function."""
        done = subprocess.run([sys.executable, "-m", "memora_checks", "init", *args], cwd=self.root, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": str(HERE), **env})
        said = done.stdout + done.stderr
        if "Nothing has been run yet" not in said:
            self.assertEqual(done.returncode, code, said)
            return said
        self.assertEqual(done.returncode, 2, said)
        self.assertFalse((self.root / "retrieval-check/search.py").exists())
        return self.go("init", "--search", said.split("--search ")[1].split()[0], *args, code=code, **env)

    def questions(self):
        return json.loads((self.root / "retrieval-check/questions.json").read_text(encoding="utf8"))["questions"]

    def test_from_zero_to_a_named_question(self):
        self.make({"shop/find.py": SEARCH, "main.py": "from shop.find import search\n", **DOCS})
        self.init()
        drafts = self.questions()
        self.assertTrue(all(item["draft"] for item in drafts))
        self.assertIn(["docs/returns.md"], [item["expected"] for item in drafts])
        flow = (self.root / ".github/workflows/retrieval-check.yml").read_text(encoding="utf8")
        self.assertIn("pull_request:", flow)
        self.assertIn("memora-checks run", flow)
        self.go("run")

        # A draft that loses its source is named and does not fail. Checked, it fails.
        (self.root / "docs/returns.md").write_text("Moved.\n", encoding="utf8")
        self.assertIn("WORSE Returns: Refund window: lost docs/returns.md", self.go("run"))
        path = self.root / "retrieval-check/questions.json"
        path.write_text(path.read_text(encoding="utf8").replace('"draft": true', '"draft": false'), encoding="utf8")
        self.go("run", code=1)
        self.go("run", "--max-lost", "9")
        self.go("run", "--accept")
        said = self.go("run")
        self.assertIn("0 worse", said)

    def test_never_replaces_a_file(self):
        mine = {"retrieval-check/questions.json": '{"questions": [{"question": "refund window", "expected": ["docs/returns.md"]}]}',
                ".github/workflows/retrieval-check.yml": "name: mine\n"}
        self.make({"find.py": SEARCH, **DOCS, **mine})
        self.init()
        for name, text in mine.items():
            self.assertEqual((self.root / name).read_text(encoding="utf8"), text)
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file() and ".git/" not in str(path)}
        self.init()
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content, path)
        self.assertIn("already there", self.go("init", "--search", "find:search", code=2))

    def test_no_search_function(self):
        self.make({"app.py": "store = object()\ndef main():\n    r = store.as_retriever()\n", **DOCS})
        said = self.go("init", code=2)
        self.assertIn("app.py:3", said)
        self.assertIn("Nothing was written", said)
        self.assertFalse((self.root / "retrieval-check").exists())

    def test_a_class_that_needs_documents(self):
        code = SEARCH.replace("def search(query, top_k=3)", "class Index:\n  def __init__(self, folder): self.folder = folder\n  def search(self, query, top_k=3)")
        code = code.replace("\n    hits", "\n      hits").replace("\n    return [{", "\n      return [{").replace('Path("docs")', "self.folder")
        code = code.replace("p.as_posix()", "str(p)")  # This test exercises native absolute paths.
        self.make({"find.py": code, "main.py": "from find import Index\nindex = Index('docs')\n", **DOCS})
        said = self.init(code=1)
        self.assertIn("needs folder", said)
        self.assertIn("main.py:2   index = Index('docs')", said)
        self.assertIn("still has ... on line", self.init(code=2))
        path = self.root / "retrieval-check/search.py"
        path.write_text(path.read_text(encoding="utf8").replace("folder=...", 'folder=ROOT / "docs"'), encoding="utf8")
        self.init()
        # Paths of this machine do not reach the files that are committed.
        self.assertNotIn(str(self.root), (self.root / "retrieval-check/baseline.jsonl").read_text(encoding="utf8"))

    def test_index_that_git_does_not_keep(self):
        self.make({"find.py": SEARCH.replace('"docs"', '"index"'), "build.py": "import shutil\nshutil.copytree('docs', 'index')\n",
                   ".gitignore": "index/\n", **DOCS})
        subprocess.run([sys.executable, "build.py"], cwd=self.root, check=True)
        self.assertIn("--build", self.init("--ask", "refund window", code=1))
        self.assertFalse((self.root / ".github").exists())
        command = [sys.executable, "build.py"]
        build = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
        self.init("--build", build)
        self.assertIn(f"run: |\n          {build}", (self.root / ".github/workflows/retrieval-check.yml").read_text(encoding="utf8"))

    def test_key_becomes_a_secret_and_never_its_value(self):
        code = "import os\nKEY = os.environ['SHOP_API_KEY']\nHOME = os.environ.get('SHOP_UNSET')\n" + SEARCH
        self.make({"find.py": code, **DOCS})
        said = self.init(SHOP_API_KEY="very-secret-value")
        flow = (self.root / ".github/workflows/retrieval-check.yml").read_text(encoding="utf8")
        self.assertIn("SHOP_API_KEY: ${{ secrets.SHOP_API_KEY }}", flow)
        self.assertNotIn("SHOP_UNSET", flow)
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"very-secret-value", path.read_bytes())
        self.assertNotIn("very-secret-value", said)

    def test_service_on_this_machine_gets_no_workflow(self):
        self.make({"find.py": "import os\nURL = os.environ['DATABASE_URL']\n" + SEARCH, **DOCS})
        said = self.init(code=1, DATABASE_URL="postgres://localhost/shop")
        self.assertIn("DATABASE_URL, which points at this machine", said)
        self.assertFalse((self.root / ".github").exists())

    def test_app_in_a_subfolder(self):
        self.make({"backend/shop/find.py": SEARCH, "backend/requirements.txt": "", **{f"backend/{name}": text for name, text in DOCS.items()}})
        top, self.root = self.root, self.root / "backend"
        self.init()
        flow = (top / ".github/workflows/retrieval-check.yml").read_text(encoding="utf8")
        self.assertIn('working-directory: "backend"', flow)
        self.assertIn("pip install -r requirements.txt", flow)

    def test_questions_and_sources_already_in_the_repository(self):
        gold = [{"query": "refund window", "relevant": ["docs/returns.md"]}, {"query": "download invoice", "relevant": ["docs/billing.md"]},
                {"query": "delivery times", "relevant": ["docs/shipping.md"]}]
        self.make({"find.py": SEARCH, "eval/gold.json": json.dumps(gold), **DOCS})
        self.init()
        self.assertEqual([item["expected"] for item in self.questions()], [row["relevant"] for row in gold])
        self.assertFalse(any(item.get("draft") for item in self.questions()))  # They wrote them, so nobody has to confirm them again.

    def test_a_class_filled_with_the_documents_of_their_own_test_set(self):
        self.make(OWN_SET)
        self.init("--no-baseline", "--ask", "x" * 9, code=2)  # Asks of the person come before the test set, and nothing answers this one.
        for path in (self.root / "retrieval-check").glob("*"):
            path.unlink()
        self.assertIn("engine:Index.pick   engine.py", self.go("init", "--no-baseline"))  # No verb of searching in its name: the test that reads the questions calls it.
        for path in [*(self.root / "retrieval-check").glob("*"), *(self.root / ".github/workflows").glob("*")]:
            path.unlink()
        said = self.go("init", "--no-baseline", "--search", "engine:Index.pick")
        self.assertIn("4 from bench/set.json, with the sources they name. 1 should find nothing", said)
        code = (self.root / "retrieval-check/search.py").read_text(encoding="utf8")
        self.assertIn('hit["id"]', code)  # Each result also has a source, but the labels are ids.
        self.assertIn("K = 2 ", code)  # What the function gives when nobody says.
        self.assertIn("[Note(**document) for document in DOCUMENTS]", code)
        self.assertEqual([item["expected"] for item in self.questions()], [["ret"], ["bill"], ["ship"], []])
        self.assertTrue(self.questions()[3]["abstain"])
        for name in ("retrieval-check", "memora-comment"):  # Those documents are part of the test.
            self.assertIn("--tests bench/set.json", (self.root / f".github/workflows/{name}.yml").read_text(encoding="utf8"))

        # A question that should find nothing and now finds something is a loss too.
        self.go("run", "--accept")
        path = self.root / "engine.py"
        path.write_text(path.read_text(encoding="utf8").replace("if n]", "]"), encoding="utf8")
        self.assertIn("WORSE quantum whale: should abstain", self.go("run", "--pr-comment", str(self.root / "c.json"), code=1))
        report = json.loads((self.root / "c.json").read_text(encoding="utf8"))
        self.assertEqual((report["counts"]["broken"], report["counts"]["right"]), (1, 3))

    def test_documents_and_questions_in_two_files(self):
        files = {name: text for name, text in OWN_SET.items() if name != "bench/set.json"}
        data = json.loads(OWN_SET["bench/set.json"])
        lines = lambda rows: "".join(json.dumps(row) + "\n" for row in rows)  # noqa: E731
        files["bench/corpus.jsonl"] = lines([{**row, "text": row["text"] + "\u2028"} for row in data["notes"]])
        files["bench/queries.jsonl"] = lines([{"prompt": row["query"], "expected": (row["expected"] or [""])[0]} for row in data["cases"][:3]])
        files["engine.py"] = OWN_SET["engine.py"].replace("def __init__(self, notes: list[Note]):\n        self.notes = notes",
                                                         "def __init__(self):\n        self.notes = []\n    def add(self, note_id: str, text: str):\n        self.notes.append(Note(note_id, text, 'x'))")
        files["engine.py"] = files["engine.py"].replace("def pick(", "def search(")
        self.make(files)
        self.init()
        code = (self.root / "retrieval-check/search.py").read_text(encoding="utf8")
        self.assertIn('for document in DOCUMENTS:\n    searcher.add(note_id=document["id"], text=document["text"])', code)
        self.assertEqual([item["expected"] for item in self.questions()], [["ret"], ["bill"], ["ship"]])

    def test_results_of_a_run_are_not_what_a_person_wrote(self):
        rows = [{"query": text, "expected": [name], "retrieved": [name]} for text, name in
                (("refund window", "docs/returns.md"), ("download invoice", "docs/billing.md"), ("delivery times", "docs/shipping.md"))]
        self.make({"find.py": SEARCH, "eval/results-1.json": json.dumps(rows), **DOCS})
        self.init()
        self.assertTrue(all(item["draft"] for item in self.questions()))

    def test_labels_that_name_something_else(self):
        rows = [{"question": text, "expected": "Yes, within thirty days of the purchase."} for text in ("refund window", "download invoice", "delivery times")]
        self.make({"find.py": SEARCH, "eval/answers_wanted.json": json.dumps(rows), "eval/faq.json": json.dumps(rows), **DOCS})
        self.init()
        self.assertTrue(all(item["expected"][0].startswith("docs/") for item in self.questions()))

    def test_a_folder_that_an_argument_names(self):
        code = SEARCH.replace("def search(query, top_k=3)", "class Rules:\n  def __init__(self, docs_dir): self.docs = docs_dir\n  def search(self, query, top_k=3)")
        code = code.replace("\n    hits", "\n      hits").replace("\n    return [{", "\n      return [{").replace('Path("docs")', "self.docs")
        self.make({"find.py": code.replace("p.as_posix()", "str(p)"), **DOCS})
        self.init()
        self.assertIn('Rules(docs_dir=ROOT / "docs")', (self.root / "retrieval-check/search.py").read_text(encoding="utf8"))

    @unittest.skipUnless(importlib.util.find_spec("langchain_core"), "needs langchain-core")
    def test_langchain_retriever(self):
        self.make({"rag.py": """
from pathlib import Path
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore
def get_retriever():
    store = InMemoryVectorStore(DeterministicFakeEmbedding(size=32))
    store.add_documents([Document(page_content=p.read_text(), metadata={"source": p.as_posix()}) for p in sorted(Path("docs").glob("*.md"))])
    return store.as_retriever()
""", **DOCS})
        # No file of this project says that it needs langchain-core, so GitHub would not have it.
        said = self.init("--ask", "refund window", code=1)
        self.assertIn("it works there, with the packages of this machine", said)
        self.assertIn("No module named 'langchain_core'", said)
        self.assertFalse((self.root / ".github").exists())
        self.assertIn("searcher.invoke(question)", (self.root / "retrieval-check/search.py").read_text(encoding="utf8"))
        self.assertTrue(self.questions()[0]["expected"][0].startswith("docs/"))

    def test_nothing_of_theirs_runs_before_they_choose(self):
        trap = "from pathlib import Path\nPath('ran.txt').write_text('x')\n"
        self.make({"find.py": trap + SEARCH, "queue.py": trap, "json.py": trap, **DOCS})
        # As the installed command starts: without the current folder on the path, which python -m would add.
        code = f"import sys; sys.path.insert(0, {str(HERE)!r}); from memora_checks.__main__ import main; sys.exit(main(['init']))"
        done = subprocess.run([sys.executable, "-I", "-c", code], cwd=self.root, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("--search find:search", done.stderr)
        self.assertFalse((self.root / "ran.txt").exists())
        self.assertFalse((self.root / "retrieval-check").exists())

    def test_the_only_search_runs_without_asking_when_it_only_reads_files(self):
        self.make({"shop/find.py": "from .words import split\n" + SEARCH, "shop/words.py": "import os\nimport re\nsplit = re.compile(' ').split\n"
                   "HOME = os.environ.get('SHOP_FOLDER')\nos.close(os.open(os.path.dirname(__file__), os.O_RDONLY))\nopen(__file__, encoding='utf8').close()\n",
                   "main.py": "import openai\nfrom shop.find import search\n", **DOCS})  # Only what the search imports counts.
        said = self.go("init", "--no-baseline")
        self.assertIn("no network, no model, nothing that is billed. I will call it up to 80 times", said)
        self.assertIn("never stops a change, so for now the check only watches", said)
        self.assertTrue((self.root / ".github/workflows/retrieval-check.yml").exists())

    def test_it_asks_first_when_a_search_could_cost_or_change_something(self):
        reasons = {
            "from openai import OpenAI": "shop/words.py uses openai", "import urllib.request": "uses urllib", "import subprocess": "uses subprocess",
            "import os\nos.system('ls')": "shop/words.py:2 calls system", "from pathlib import Path\ndef keep(): Path('x').write_text('')": "calls write_text",
            "def keep(): open('x', mode='a')": "calls open", "import os\nKEY = os.environ.get('SHOP_API_KEY')": "reads the setting SHOP_API_KEY",
            "import os\nKEY = os.getenv('SHOP_TOKEN')": "reads the setting SHOP_TOKEN", "exec('1')": "calls exec", "import importlib": "uses importlib",
            "from os import system": "uses os.system", "import os as o\no.system('ls')": "uses os.*", "from json import dump\ndump([], None)": "calls dump",
            "import os\nos.open('x', os.O_WRONLY)": "calls open", "import os\nos.fdopen(1, 'w')": "calls fdopen",
            "from .deep import model": "shop/deep.py uses torch"}
        self.make({"shop/find.py": "import shop.words\n" + SEARCH, "shop/deep.py": "import torch as model\n", **DOCS})
        for code, why in reasons.items():
            (self.root / "shop/words.py").write_text(code + "\n", encoding="utf8")
            said = self.go("init", "--no-baseline", "--ask", "refund window?", code=2)
            self.assertIn("Nothing has been run yet. I will call it up to 80 times. If it uses a paid model, each call is billed.", said)
            self.assertIn(why, said)
            # What was typed is still there, ready to paste.
            self.assertIn("memora-checks init --search shop.find:search --no-baseline --ask 'refund window?'", said)
            self.assertFalse((self.root / "retrieval-check").exists())

    def test_a_search_that_refuses_more_results_than_it_has_documents(self):
        strict = SEARCH.replace("    hits =", "    if top_k > len(list(Path('docs').glob('*.md'))): raise ValueError(f'{top_k} is too many')\n    hits =")
        self.make({"find.py": strict, **DOCS})
        self.assertIn("asked for more than 3 results, it fails, so I ask for the most that it accepts", self.go("init", "--k", "1"))
        wrote = (self.root / "retrieval-check/search.py").read_text(encoding="utf8")
        self.assertIn("K = 1 ", wrote)
        self.assertIn("at_most(max(K, 10), lambda most: your_search(query=question, top_k=most))", wrote)
        self.go("run")
        # With one document less the search accepts less, and what is said is which source was lost.
        page = self.root / "docs/returns.md"
        text = page.read_text(encoding="utf8")
        page.unlink()
        self.assertIn("lost docs/returns.md", self.go("run"))
        page.write_text(text, encoding="utf8")
        for number in range(12):
            (self.root / f"docs/more{number}.md").write_text(f"# More {number}\n", encoding="utf8")
        self.assertIn("0 worse", self.go("run"))
        # With ten documents or more, the file is the one that it always was.
        shutil.rmtree(self.root / "retrieval-check")
        self.assertNotIn("it fails", self.go("init"))
        self.assertIn("your_search(query=question, top_k=max(K, 10))\n", (self.root / "retrieval-check/search.py").read_text(encoding="utf8"))

    def test_the_number_of_results_is_not_blamed_for_another_failure(self):
        for limit in range(1, 13):
            asked = []

            def ask(most, limit=limit, asked=asked):
                asked.append(most)
                if most > limit:
                    raise ValueError("too many")
                return most

            _accepted.clear()
            self.addCleanup(_accepted.clear)
            self.assertEqual(at_most(12, ask), limit)
            self.assertLessEqual(len(asked), 6)
            del asked[:]
            self.assertEqual(at_most(12, ask), limit)
            self.assertEqual(asked, [limit])  # It is found once.
        self.make({"find.py": "from pathlib import Path\ndef search(query, top_k=3):\n    print('called')\n    raise RuntimeError(f'no index for {top_k}')\n", **DOCS})
        said = self.go("init", "--no-baseline", code=2)
        self.assertIn("RuntimeError: no index for 10", said)
        self.assertEqual(said.count("called"), 2)
        self.assertFalse((self.root / "retrieval-check").exists())

    def test_with_two_searches_it_asks_which(self):
        self.make({"find.py": SEARCH + "def _search_all(query): return search(query)\n", **DOCS})
        self.assertIn("One function looks like your search: find:search", self.go("init", "--no-baseline"))
        shutil.rmtree(self.root)
        self.make({"find.py": SEARCH, "other.py": SEARCH, **DOCS})
        self.assertIn("Say which one answers your users", self.go("init", code=2))
        self.assertFalse((self.root / "retrieval-check").exists())

    def test_the_last_line_tells_a_draft_from_a_confirmed_question(self):
        self.make({"find.py": SEARCH, **DOCS})
        self.init()
        path = self.root / "retrieval-check/questions.json"
        (self.root / "docs/returns.md").write_text("Moved.\n", encoding="utf8")
        said = self.go("run", GITHUB_ACTIONS="1", GITHUB_STEP_SUMMARY=str(self.root / "page"))
        self.assertIn("4 questions, all drafts: nobody has confirmed one yet.\nNOT STOPPED: 2 drafts got worse", said)
        self.assertIn("lost docs/returns.md (rank 1 -> not returned)   (draft)", said)
        self.assertIn("::warning title=Memora Checks did not stop this change::Lost their source: Returns: Refund window (draft)", said)
        data = json.loads(path.read_text(encoding="utf8"))
        del next(item for item in data["questions"] if item["question"] == "Returns: Refund window")["draft"]
        path.write_text(json.dumps(data), encoding="utf8")
        said = self.go("run", code=1)
        self.assertIn("4 questions: 1 confirmed, 3 drafts.\nFAILED: 1 confirmed question and 1 draft got worse", said)
        self.assertIn("NOT STOPPED: 1 confirmed question and 1 draft got worse", self.go("run", "--report-only"))
        path.write_text(path.read_text(encoding="utf8").replace(', "draft": true', ""), encoding="utf8")
        self.go("run", "--accept")
        self.assertTrue(self.go("run").rstrip().endswith("4 questions, all confirmed."))
        self.assertIn("This check only watches", self.go("run", "--report-only"))

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def pull(self, files, code=0, base="main", *more):
        """The check of a pull request with these files (None deletes one), in the test merge that GitHub makes. Returns its report."""
        self.git("checkout", "-q", "-B", "change", base)
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text, encoding="utf8")
        self.git("add", "-A")
        self.git("commit", "-qm", "change")
        self.git("checkout", "-q", "-B", "merge", base)
        self.git("merge", "-q", "--no-ff", "-m", "merge", "change")
        self.said = self.go("run", "--pr-comment", str(self.root.parent / "report.json"), *more, code=code, GITHUB_BASE_REF="main")
        self.git("checkout", "-q", "main")
        return comment.read(self.root.parent / "report.json")

    def test_what_broke_once_can_be_watched_for_good(self):
        self.make({"find.py": SEARCH, ".gitignore": "__pycache__/\n", **DOCS})
        self.init()
        self.git("add", "-A")
        self.git("commit", "-qm", "app")
        gone = {"docs/returns.md": "Moved.\n"}
        made = self.pull(gone)  # A draft that breaks does not stop the change, and nothing keeps it.
        self.assertEqual((made["passes"], made["why"]), (True, "drafts"))
        offer = next(one for one in made["offers"] if one["question"] == "Returns: Refund window")
        self.assertEqual(offer["state"], "lost")

        name, text = comment.watch_file(offer["question"], offer["expected"], False, "broke", 12, "2027-01-05")
        name = f"retrieval-check/watched/{name}"
        made = self.pull({name: text})  # Watching it changes nothing else.
        self.assertEqual((made["passes"], made["tests"], made["relabeled"], made["watched"], made["counts"]["broken"]), (True, "same", 0, 1, 0))
        self.git("merge", "-q", "change")
        made = self.pull(gone, code=1)
        self.assertEqual((made["passes"], made["confirmed"], made["broken"][0]["again"]), (False, [1, 1], {"because": "broke", "pull": 12}))
        self.assertIn("(broke before, in pull request 12)", self.said)
        self.assertIn("1 broke once and is watched for good.", self.said)

        made = self.pull({**gone, name: None})  # Taking it out is allowed, and is told.
        self.assertEqual((made["passes"], made["counts"]["accepted"], made["removed"], made["relabeled"]), (True, 1, 1, 0))
        made = self.pull({**gone, name: text.replace("docs/returns.md", "docs/billing.md")})  # So is changing what it expects.
        self.assertEqual((made["counts"]["accepted"], made["relabeled"]), (1, 1))
        self.pull({name: "{}"}, code=2)
        self.assertIn(f"{name} needs", self.said)
        made = self.pull({**gone, "retrieval-check/questions.json": json.dumps({"questions": [{"question": "Delivery times?", "expected": ["docs/shipping.md"]}]})}, code=1)
        self.assertIn(offer["question"], [row["question"] for row in made["broken"]])  # It does not depend on the drafts.
        made = self.pull(gone, 0, "main", "--report-only")
        self.assertEqual((made["passes"], made["offers"]), (True, []))

    def test_with_questions_that_are_not_kept_only_a_watched_one_can_fail(self):
        self.make({"find.py": SEARCH, ".gitignore": "__pycache__/\n", **DOCS})
        self.init()
        name, text = comment.watch_file("Returns: Refund window", ["docs/returns.md"], False, "broke", 3, "2027-01-05")
        self.git("add", "-A")
        self.git("commit", "-qm", "app")
        gone = {"docs/returns.md": "Moved.\n"}
        self.assertEqual(self.pull(gone, 0, "main", "--not-kept")["why"], "told")
        self.make({f"retrieval-check/watched/{name}": text}, git=False)
        self.git("add", "-A")
        self.git("commit", "-qm", "watch")
        made = self.pull(gone, 1, "main", "--not-kept")
        self.assertEqual((made["passes"], made["kept"], made["confirmed"]), (False, False, [1, 1]))
        self.assertIn("4 questions: 1 watched for good, 3 not in the repository yet, so those can't fail this check.\nFAILED: 1 watched and 1 of the others got worse.", self.said)
        self.assertTrue(self.pull({"docs/billing.md": "Moved.\n"}, 0, "main", "--not-kept")["passes"])

    def test_run_watch_keeps_what_got_worse(self):
        self.make({"find.py": SEARCH, **DOCS})
        self.init()
        self.assertIn("Nothing to watch", self.go("run", "--watch"))
        text = (self.root / "docs/returns.md").read_text(encoding="utf8")
        (self.root / "docs/returns.md").write_text("Moved.\n", encoding="utf8")
        self.assertIn("To watch them for good: memora-checks run --watch", self.go("run"))
        self.go("run", "--watch")
        self.assertEqual(len(list((self.root / "retrieval-check/watched").glob("*.json"))), 2)
        self.assertIn("FAILED: 2 confirmed questions got worse", self.go("run", code=1))
        (self.root / "docs/returns.md").write_text(text, encoding="utf8")
        self.assertIn("2 broke once and are watched for good.", self.go("run"))
        shutil.rmtree(self.root / ".github")
        self.go("init")  # The clean copy takes the watched questions too.

    def test_questions_written_in_their_python_tests_or_a_table(self):
        pairs = [("refund window", "docs/returns.md"), ("download an invoice", "docs/billing.md"), ("delivery times", "docs/shipping.md")]
        body = ": assert find.search(query)[0]['source'] == expected\n"
        cases = {
            "tests/test_find.py": f"import find, pytest\n@pytest.mark.parametrize('query, expected', {pairs})\ndef test_it(query, expected){body}",
            "tests/test_named.py": f"import find, pytest\nCASES = [pytest.param(*pair, id='x') for pair in ()] or {pairs}\nCASES = [{', '.join(f'pytest.param{pair}' for pair in pairs)}]\n"
                                   f"@pytest.mark.parametrize(['query', 'expected'], CASES)\ndef test_it(query, expected){body}",
            "test_loop.py": f"import find\nCASES = {dict(pairs)}\ndef test_it():\n    for query, expected in CASES.items(){body}",
            "evals/golden.csv": "question,expected_source\n" + "".join(f"{text},{source}\n" for text, source in pairs),
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.make({"find.py": SEARCH, **DOCS, name: text})
                self.assertIn(f"your own questions: 3 from {name}", self.init("--no-baseline"))
                self.assertEqual([(item["question"], item["expected"][0]) for item in self.questions()], pairs)
                self.assertFalse(any(item.get("draft") for item in self.questions()))
                shutil.rmtree(self.root)

    def test_functions_that_change_things_are_not_offered(self):
        names = ("delete_search", "update_query", "save_search", "run_query", "clear_similar", "send_question_search")
        self.make({"app.py": "".join(f"def {name}(query): return []\n" for name in names)
                   + "def query(query):\n    return db.execute(query)\n", **DOCS})
        self.assertIn("did not find", self.go("init", code=2))

    def test_web_search_is_not_the_first_choice(self):
        self.make({"tools_web.py": "def search(query): return []\n", "find.py": SEARCH, **DOCS})
        self.assertIn("--search find:search", self.go("init", code=2))

    def test_no_terminal_and_no_documents(self):
        self.make({"find.py": "def search(query): return [{'source': 'manual'}]\n"})
        said = self.go("init", "--search", "find:search", code=2)
        self.assertIn("memora-checks init --ask", said)
        self.assertFalse((self.root / "retrieval-check/questions.json").exists())

    def test_errors_do_not_print_keys(self):
        self.make({"find.py": "import os\ndef search(query):\n    raise RuntimeError('bad key ' + os.environ['SHOP_KEY'] + ' at postgres://bob:hunter22@db/x and sk-abcdefghijklmnop1234')\n", **DOCS})
        said = self.init(code=2, SHOP_KEY="zebra-zebra-42")
        for secret in ("zebra-zebra-42", "hunter22", "sk-abcdefghijklmnop1234"):
            self.assertNotIn(secret, said)

    def test_text_in_the_project_stays_text(self):
        evil = 'x"]+[__import__("pathlib").Path("ran.txt").write_text("x")]+["'
        self.assertEqual(read_sources({evil: [{"source": "a"}]}), ["a"])
        self.assertFalse(Path("ran.txt").exists())
        self.make({"find.py": SEARCH.replace("p.as_posix()", 'p.as_posix() + "\\n::error::hello"'), **DOCS})
        self.init("--ask", "refund window")
        self.assertNotIn("\n::error::", self.go("run"))

    def test_logs_of_real_people_are_not_copied(self):
        rows = [{"query": f"private question number {n}"} for n in range(5)]
        self.make({"find.py": SEARCH, "logs/queries.json": json.dumps(rows), **DOCS})
        self.init()
        self.assertFalse(any("private" in item["question"] for item in self.questions()))

    def test_workflow_follows_the_main_branch_and_ordinary_settings_stay_out(self):
        code = "import os\nA = os.getenv('HOME')\nB = os.getenv('SHOP_MODEL')\n" + SEARCH
        self.make({"find.py": code, **DOCS})
        for args in (("add", "."), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"), ("checkout", "-qb", "feature")):
            subprocess.run(["git", "-C", str(self.root), *args], check=True)
        self.init("--build", "echo a: b && echo c", SHOP_MODEL="small")
        flow = (self.root / ".github/workflows/retrieval-check.yml").read_text(encoding="utf8")
        self.assertIn('branches: ["main"]', flow)
        self.assertNotIn("secrets.HOME", flow)
        self.assertIn("SHOP_MODEL", flow)
        self.assertIn("run: |\n          echo a: b && echo c", flow)

    def test_signed_links_and_odd_names(self):
        self.assertEqual(_name("https://b.s3.com/a.pdf?X-Amz-Signature=abc&X-Amz-Expires=9"), "https://b.s3.com/a.pdf")
        self.assertEqual(_name("https://shop.com/help?page=2"), "https://shop.com/help?page=2")
        quoted = "od'd/find.py" if os.name == "nt" else 'od"d/find.py'
        self.make({"my folder/find-it.py": SEARCH, quoted: SEARCH, **DOCS})
        self.init()
        self.go("run")

    def test_a_function_they_name_is_found_in_any_folder(self):
        self.make({"benchmarks/ask.py": SEARCH.replace("def search(", "def run_case("), **DOCS})
        self.assertIn("did not find a function", self.go("init", code=2))
        self.assertIn("No function that takes a question matches", self.go("init", "--search", "benchmarks.ask:other", code=2))
        self.go("init", "--search", "ask:run_case")
        self.assertTrue(self.questions())

    def test_a_workflow_that_is_theirs(self):
        self.make({"find.py": SEARCH, ".github/workflows/retrieval-check.yml": "name: mine\n", **DOCS})
        self.assertIn("does not run this check", self.init())

    def test_shapes(self):
        self.assertEqual(read_ids([({"id": 1, "metadata": {"source": "a"}}, 0.5)])[1], 'hit[0]["metadata"]["source"]')
        chroma = {"ids": [["1", "2"]], "documents": [["text", "more"]], "metadatas": [[{"source": "a"}, {"source": "b"}]]}
        self.assertEqual(read_sources(chroma), ["a", "b"])
        self.assertEqual(read_sources({"chunks": []}), [])
        self.assertIsNone(read_ids("an answer in words"))
        docs = Path("/app/docs/refunds.md")
        for source in ("docs/refunds.md", "/srv/docs/refunds.md", "refunds.md#c0002", "docs/refunds.md:12", "refunds", "Refund policy"):
            self.assertTrue(_belongs(source, docs, Path("/app"), "Refund policy"), source)
        for source in ("billing.md", "about refunds.md and more", "xrefunds.md"):
            self.assertFalse(_belongs(source, docs, Path("/app"), "Refund policy"), source)


if __name__ == "__main__":
    unittest.main()
