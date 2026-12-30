# SPDX-License-Identifier: Apache-2.0
"""memora-checks init on projects whose search only their own tests know how to build, and the install step tried from zero."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from memora_checks import borrow, start

HERE = Path(__file__).resolve().parent
# A library: nothing in its own code builds the search, and its math looks like one.
LIBRARY = {
    "lib/__init__.py": "",
    "lib/maths.py": "import numpy as np\ndef cosine_similarity(query: np.ndarray, vectors: np.ndarray) -> np.ndarray: return vectors @ query\n"
                    "def best_scores(query, matrices): return [1.0]\n",
    "lib/store.py": '''
import re, uuid
class Doc:
    def __init__(self, text, id=None): self.text, self.id = text, id or uuid.uuid4().hex
def words(text): return set(re.findall(r"[a-z]+", text.lower()))
class Store:
    def __init__(self, mode): self.mode, self.docs = mode, []
    def write(self, docs): self.docs += docs
    def search_text(self, query, top_k=5):
        ranked = sorted(((len(words(query) & words(d.text)), d) for d in self.docs), key=lambda pair: -pair[0])
        return [d for n, d in ranked[:top_k] if n]
    async def search_text_async(self, query, top_k=5): return self.search_text(query, top_k)
    def search_text_with_scores(self, query, top_k=5): return [(d, 1.0) for d in self.search_text(query, top_k)]
class Many:
    def __init__(self, corpus: list[str]): self.corpus = corpus
    def search(self, queries: list[str], k: int = 5):
        return [[{"id": i, "document": t} for i, t in enumerate(self.corpus) if words(q) & words(t)][:k] for q in queries]
''',
    "tests/conftest.py": "import pytest\nfrom lib.store import Store\n@pytest.fixture\ndef empty():\n    store = Store('plain')\n    yield store\n    store.docs.clear()\n",
    "tests/test_store.py": '''
import pytest
from lib.store import Doc, Store
@pytest.fixture
def docs():
    return [Doc("java is a language"), Doc("python is a snake"), Doc("ruby is a stone")]
class TestStore:
    def test_finds(self, empty, docs):
        empty.write(docs)
        result = empty.search_text(query="python", top_k=1)
        assert len(result) == 1
        assert result[0].text == "python is a snake"
        result = empty.search_text(query="stone", top_k=1)
        assert result[0].text == "ruby is a stone"
    @pytest.mark.parametrize("query, wanted", [("java language", "java is a language"), ("whale", "java is a language")])
    def test_through_something_else(self, query, wanted):
        assert run_it(query)[0].text == wanted
''',
}


class Case(unittest.TestCase):
    def setUp(self):
        self.place = tempfile.TemporaryDirectory()
        self.addCleanup(self.place.cleanup)
        self.root = Path(self.place.name).resolve() / "app"

    def make(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf8")
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)

    def go(self, *args, code=0, **env):
        clean = {name: value for name, value in os.environ.items() if name != "GITHUB_ACTIONS"}
        done = subprocess.run([sys.executable, "-m", "memora_checks", *args], cwd=self.root, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env={**clean, "PYTHONPATH": str(HERE), **env})
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, code, said)
        return said

    def read(self, name):
        return (self.root / name).read_text(encoding="utf8")

    def questions(self):
        return {item["question"]: item for item in json.loads(self.read("retrieval-check/questions.json"))["questions"]}

    def found(self, sets=()):
        return [start._label(item) for item in start.find_searches(self.root, start._files(self.root), sets=sets) if item["score"] > 0]


class Find(Case):
    def test_maths_and_twins_are_not_choices(self):
        self.make(LIBRARY)
        # One option for the store, though it can be asked in three ways, and none for the formulas.
        self.assertEqual(sorted(self.found()), ["lib.store:Many.search", "lib.store:Store.search_text"])

    def test_an_async_class_next_to_the_plain_one(self):
        code = "class {0}Client:\n    {1}def query_points(self, query: str, limit=3): return []\n"
        self.make({"db/__init__.py": "", "db/plain.py": code.format("", ""), "db/waits.py": code.format("Async", "async ")})
        self.assertEqual(self.found(), ["db.plain:Client.query_points"])

    def test_two_classes_with_the_same_name_are_two(self):
        code = "class Adapter:\n    def search(self, query): return []\n"
        self.make({"one.py": code, "two.py": code})
        self.assertEqual(len(self.found()), 2)

    def test_a_query_of_numbers_can_still_be_named(self):
        self.make(LIBRARY)
        named = start.find_searches(self.root, start._files(self.root), "cosine_similarity")
        self.assertEqual([start._label(item) for item in named], ["lib.maths:cosine_similarity"])

    def test_the_method_that_a_framework_calls(self):
        self.make({"mine.py": "class MyRetriever(BaseRetriever):\n    def _get_relevant_documents(self, query, *, run_manager): return []\n"})
        self.assertEqual(self.found(), ["mine:MyRetriever.invoke"])


class Borrow(Case):
    def test_it_starts_from_a_test_with_the_sources_that_it_asserts(self):
        self.make(LIBRARY)
        said = self.go("init")
        self.assertIn("Starting from your own test tests/test_store.py:8 (TestStore.test_finds)", said)
        code = self.read("retrieval-check/search.py")
        self.assertIn("empty.write(docs)", code)
        self.assertNotIn("clear()", code)  # What the fixture does after the test.
        self.assertIn("K = 1 ", code)
        asked = self.questions()
        # The third one is of another test. Its source holds here. The one of the whale does not, so it is left out.
        self.assertEqual({text: item["expected"] for text, item in asked.items()},
                         {"python": ["python is a snake"], "stone": ["ruby is a stone"], "java language": ["java is a language"]})
        self.assertFalse(any(item.get("draft") for item in asked.values()))
        self.assertIn("confirmed  python  ->  python is a snake", said)

        # Their tests say it, so losing it fails.
        path = self.root / "lib/store.py"
        path.write_text(path.read_text(encoding="utf8").replace("ranked[:top_k]", "ranked[1:top_k]"), encoding="utf8")
        self.assertIn("WORSE python: lost python is a snake", self.go("run", code=1))

    def test_a_question_without_an_answer_in_the_test_is_a_draft(self):
        files = {**LIBRARY, "tests/test_store.py": "from lib.store import Doc, Store\ndef test_it():\n    store = Store('x')\n"
                 "    store.write([Doc('blue whale'), Doc('red fox')])\n    assert len(store.search_text('red whale')) == 2\n"}
        self.make(files)
        said = self.go("init")
        item = self.questions()["red whale"]
        self.assertTrue(item["draft"])
        # Its documents get a new id every time, so they are named by what they say.
        self.assertEqual(item["expected"], ["blue whale"])
        self.assertIn("draft      red whale", said)

    def test_a_search_that_takes_a_list_of_questions(self):
        self.make({**LIBRARY, "tests/test_store.py": '''
import json, os, tempfile, unittest
from lib.store import Many
class T(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "c.json")
        with open(self.path, "w") as f:
            for part in ['["a grey whale", ', '"a red fox"]']:
                f.write(part)
    def test_many(self):
        with open(self.path) as f:
            corpus = json.load(f)
        many = Many(corpus)
        results = many.search(["fox"], k=1)
        self.assertIn("fox", results[0][0]["document"])
        self.assertEqual(many.search(["whale"], k=1)[0][0]["document"], "a grey whale")
'''})
        self.go("init")
        self.assertIn("many.search([question], k=10)", self.read("retrieval-check/search.py"))
        self.assertEqual({text: item["expected"] for text, item in self.questions().items()}, {"fox": ["a red fox"], "whale": ["a grey whale"]})

    def test_a_search_that_refuses_more_results_than_the_test_has_documents(self):
        strict = LIBRARY["lib/store.py"].replace("        ranked =", "        if top_k > len(self.docs): raise ValueError('too many')\n        ranked =")
        self.make({**LIBRARY, "lib/store.py": strict})
        self.go("init")
        self.assertIn("top_k=1)", self.read("retrieval-check/search.py"))
        self.assertEqual(self.questions()["python"]["expected"], ["python is a snake"])

    def test_an_async_test(self):
        self.make({**LIBRARY, "lib/store.py": LIBRARY["lib/store.py"].replace("def write(self", "async def fill(self"),
                   "tests/test_store.py": "from lib.store import Doc, Store\nasync def test_it():\n    store = Store('x')\n"
                   "    await store.fill([Doc('blue whale'), Doc('red fox')])\n    found = await store.search_text_async('fox')\n"
                   "    assert [doc.text for doc in found] == ['red fox']\n"})
        self.go("init")
        self.assertIn("asyncio.run(store.search_text_async(question))", self.read("retrieval-check/search.py"))
        self.assertEqual(self.questions()["fox"]["expected"], ["red fox"])

    def test_what_a_test_pretends_or_asks_something_else_is_left_alone(self):
        self.make({**LIBRARY, "tests/test_store.py": '''
from unittest.mock import Mock, patch
from lib.store import Doc, Store
def test_pretend():
    store = Mock()
    assert store.search_text("fox")[0].text == "red fox"
def test_other():
    store = Store("x")
    store.lookup_owner = lambda name: [Doc(name)]
    assert store.lookup_owner("fox")[0].text == "fox"
'''})
        said = self.go("init", code=2)
        self.assertIn("Nothing has been run yet", said)
        self.assertFalse((self.root / "retrieval-check").exists())

    def test_the_only_search_that_reads_files_still_goes_first(self):
        self.make({"find.py": "from pathlib import Path\ndef search(query):\n    return [{'source': p.name} for p in sorted(Path('docs').glob('*.md')) if query.split()[-1] in p.read_text()]\n",
                   "docs/a.md": "# Alpha\n\n## About foxes\nfoxes\n", "docs/b.md": "# Beta\n\n## About whales\nwhales\n",
                   "tests/test_find.py": "from find import search\ndef test(): assert search('x') == []\n"})
        self.assertIn("One function looks like your search: find:search", self.go("init", "--no-baseline"))

    def test_the_named_class_is_built_as_the_test_does(self):
        self.make(LIBRARY)
        self.go("init", "--search", "lib.store:Store.search_text")  # It needs mode, and only the test says which.
        self.assertIn("Store('plain')", self.read("retrieval-check/search.py"))


class Guard(Case):
    """What a test tries is refused, and then nothing is written and init asks as before."""

    def trap(self, line, **env):
        self.make({**LIBRARY, "lib/store.py": LIBRARY["lib/store.py"].replace("        ranked =", f"        {line}\n        ranked =")})
        said = self.go("init", code=2, **env)
        self.assertFalse((self.root / "retrieval-check").exists())
        self.assertIn("None of these has been run yet", said)
        return said

    def test_no_network(self):
        self.assertIn("did not let it reach 127.0.0.1:9", self.trap("import socket; socket.create_connection(('127.0.0.1', 9))"))

    def test_no_other_program(self):
        self.assertIn("start another program", self.trap("import subprocess, sys; subprocess.run([sys.executable, '-V'], check=True)"))

    def test_nothing_is_written_or_deleted(self):
        self.assertIn("did not let it write", self.trap("open('ran.txt', 'w').close()"))
        self.assertFalse((self.root / "ran.txt").exists())
        self.trap("import os; os.remove('lib/maths.py')")
        self.assertTrue((self.root / "lib/maths.py").exists())

    def test_no_keys(self):
        said = self.trap("import os; os.environ['SHOP_API_KEY']", SHOP_API_KEY="very-secret-value")
        self.assertNotIn("very-secret-value", said)
        self.assertIn("KeyError", said)


class Rehearsal(Case):
    """The install step of the workflow, in a new environment. The packages are files of the project, so nothing is downloaded."""

    FILES = {"find.py": "import tiny\nfrom pathlib import Path\nDOCS = sorted((Path(__file__).parent / 'docs').glob('*.md'))\n"
                        "def search(query): return [{'source': p.name} for p in DOCS if tiny.has(p.read_text(), query)]\n",
             "docs/a.md": "# Alpha\n\n## About foxes\nAbout foxes.\n", "docs/b.md": "# Beta\n\n## About whales\nAbout whales.\n"}

    def wheel(self, folder="."):
        """A package of one file, installed here only through PYTHONPATH."""
        path = self.root / folder / "tiny-1.0-py3-none-any.whl"
        path.parent.mkdir(parents=True, exist_ok=True)
        code = "def has(text, query): return query.split(': ')[-1].lower() in text.lower()\n"
        with zipfile.ZipFile(path, "w") as file:
            file.writestr("tiny.py", code)
            file.writestr("tiny-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: tiny\nVersion: 1.0\n")
            file.writestr("tiny-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: x\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            file.writestr("tiny-1.0.dist-info/RECORD", "")
        here = Path(self.place.name) / "here"
        here.mkdir(exist_ok=True)
        (here / "tiny.py").write_text(code, encoding="utf8")
        return {"PYTHONPATH": f"{HERE}{os.pathsep}{here}"}

    def init(self, *args, code=0, **env):
        return self.go("init", "--search", "find:search", *args, code=code, **{**self.wheel(), **env})

    def test_the_proxy_of_this_machine_reaches_the_install_step(self):
        code = "import os; from memora_checks import guard; guard.start(); print(os.environ.get('HTTPS_PROXY'), os.environ.get('MY_KEY'), guard.way_out())"
        done = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True, env={"PATH": os.environ["PATH"], "HTTPS_PROXY": "http://proxy:1", "MY_KEY": "k"})
        self.assertEqual("None None {'HTTPS_PROXY': 'http://proxy:1'}", done.stdout.strip(), done.stderr)

    def test_it_says_what_the_installer_could_not_get(self):
        uv = ("  × Failed to build `app @ file:///tmp/x`\n  ├─▶ No solution found when resolving: `hatchling`\n"
              "  ├─▶ Request failed after 3 retries\n  ├─▶ Failed to fetch: `https://packages.example/hatchling/`\n  ╰─▶ tunnel error: unsuccessful\n")
        self.assertEqual("Failed to fetch: `https://packages.example/hatchling/`", start._why(uv))
        self.assertEqual("ERROR: something else", start._why("one\nERROR: something else\ntwo"))
        self.assertEqual("", start._why("\n"))

    def test_a_project_that_waits_some_days_for_each_release(self):
        uv = ("error: No solution found when resolving `--with` dependencies\nhint: `memora-checks` was filtered by `exclude-newer` to only include packages "
              "uploaded before 2026-12-27T20:14:36.0Z. The requested version, v0.1.24, was published at 2026-12-30T18:19:42.017Z. Consider using x")
        self.assertRegex(start._too_new(uv), r"before 2026-12-27, by the exclude-newer rule of your project, and memora-checks \S+ is from 2026-12-30$")
        self.assertEqual("", start._too_new("Because there is no version of memora-checks==9.9.9"))

    def test_it_works_there_too(self):
        self.make({**self.FILES, "requirements.txt": "./tiny-1.0-py3-none-any.whl\n"})
        self.assertIn("it works there too", self.init())
        self.assertIn("pip install -r requirements.txt memora-checks==", self.read(".github/workflows/retrieval-check.yml"))

    def test_what_the_install_step_does_not_bring(self):
        self.make({**self.FILES, "requirements.txt": ""})
        said = self.init(code=1)
        self.assertIn("it works there, with the packages of this machine", said)
        self.assertIn("it does not work there:\n    retrieval-check/search.py could not start: ModuleNotFoundError: No module named 'tiny'", said)
        self.assertFalse((self.root / ".github").exists())
        self.assertIn("it works there too", self.go("init", "--install", "pip install ./tiny-1.0-py3-none-any.whl", **self.wheel()))
        self.assertIn("pip install ./tiny-1.0-py3-none-any.whl\n          pip install memora-checks==", self.read(".github/workflows/retrieval-check.yml"))

    def test_what_it_could_not_find_out_is_said(self):
        self.make({**self.FILES, "requirements.txt": "./not-there.whl\n"})
        said = self.init()
        self.assertIn("NOT CHECKED: the install step did not finish here", said)
        self.assertIn("NOT CHECKED: whether GitHub can install and run this", said)
        self.assertNotIn("it works there too", said)
        self.assertTrue((self.root / ".github/workflows/retrieval-check.yml").exists())
        for path in (self.root / ".github/workflows").glob("*"):
            path.unlink()
        self.assertIn("NOT CHECKED: you passed --no-rehearsal", self.go("init", "--no-rehearsal", **self.wheel()))

    def test_a_key_is_not_used_there_and_a_switch_is_no_secret(self):
        code = "import os\nos.environ['SHOP_API_KEY']\nos.environ.get('SHOP_TELEMETRY_ENABLED'); os.environ.get('SHOP_PIN')\n"
        self.make({**self.FILES, "find.py": code + self.FILES["find.py"], "requirements.txt": "./tiny-1.0-py3-none-any.whl\n"})
        said = self.init(SHOP_API_KEY="very-secret-value", SHOP_TELEMETRY_ENABLED="False", SHOP_PIN="0")
        self.assertIn("NOT CHECKED", said)
        self.assertIn("I did not use your SHOP_API_KEY, SHOP_PIN there", said)
        flow = self.read(".github/workflows/retrieval-check.yml")
        self.assertIn('SHOP_TELEMETRY_ENABLED: "False"', flow)
        self.assertIn("SHOP_API_KEY: ${{ secrets.SHOP_API_KEY }}", flow)
        self.assertIn("SHOP_PIN: ${{ secrets.SHOP_PIN }}", flow)
        self.assertNotIn("very-secret-value", said + flow)

    def test_the_dependency_file_of_the_part_where_the_search_is(self):
        self.make({**{f"libs/core/{name}": text for name, text in self.FILES.items()}, "libs/core/requirements.txt": "./libs/core/tiny-1.0-py3-none-any.whl\n",
                   "libs/other/pyproject.toml": "[project]\nname = 'other'\nversion = '1'\n"})
        self.assertIn("it works there too", self.init(**self.wheel("libs/core")))
        self.assertIn("pip install -r libs/core/requirements.txt", self.read(".github/workflows/retrieval-check.yml"))

    def test_the_command_for_each_kind_of_project(self):
        self.make({"libs/core/pyproject.toml": "[project]\nname = 'core'\n", "libs/core/uv.lock": "", "one/pyproject.toml": "", "one/poetry.lock": "",
                   "member/pyproject.toml": "[project]\nname = 'member'\n"})
        of = lambda folder: start._install(self.root, self.root, self.root / folder)  # noqa: E731
        self.assertIn("uv sync --frozen --all-extras --project libs/core", of("libs/core")[0])
        self.assertTrue(of("libs/core")[1].startswith("uv run --project libs/core --with memora-checks=="))
        self.assertIn("poetry --project one install", of("one")[0])
        self.assertTrue(of("member")[0].startswith("pip install -e member/ "))
        (self.root / "uv.lock").write_text("")
        (self.root / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers = ['member']\n")
        self.assertIn("uv sync --frozen --all-extras --project member", of("member")[0])

    def test_the_extra_that_has_what_is_missing(self):
        said = "ModuleNotFoundError: No module named 'rank_bm25' (find.py:2)"
        self.make({"a/pyproject.toml": '[project]\nname = "x"\n[project.optional-dependencies]\ndocs = ["sphinx"]\nfast = [\n  "rank-bm25>=0.2",\n]\n[tool.x]\n',
                   "b/setup.py": 'extras = {\n    "docs": ["sphinx"],\n    "core": ["orjson", "rank-bm25"],\n}\n'})
        self.assertEqual([start._extra(self.root / name, said) for name in "ab"], ["fast", "core"])
        self.assertEqual(start._extra(self.root / "a", "KeyError: 'x'"), "")


class Read(unittest.TestCase):
    def test_a_test_that_nobody_can_finish_reading_does_not_stop_init(self):
        with tempfile.TemporaryDirectory() as place, mock.patch.object(borrow, "SECONDS", -1):
            root = Path(place).resolve()
            (root / "tests").mkdir()
            (root / "tests/test_x.py").write_text("def test(store): store.search('fox')\n", encoding="utf8")
            self.assertEqual(borrow.recipes(root, start._files(root), set()), [])


if __name__ == "__main__":
    unittest.main()
