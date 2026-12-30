"""memora-checks radar, and the action in radar/ that runs it on each change and every week."""
import contextlib
import copy
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from memora_checks import radar

KNOWN = radar.read_list(radar.LIST.read_text(encoding="utf8"))
SCRIPT = Path(__file__).resolve().parent.parent / "radar" / "run.py"
KEEPS = 'import lancedb\n\ndef open_table(db):\n    table = db.open_table("docs")\n    try:\n        table.create_fts_index("text"%s)\n    except Exception:\n        pass\n'
LOCK = 'version = 1\n\n[[package]]\nname = "lancedb"\nversion = "%s"\nsource = { registry = "https://pypi.org/simple" }\n'
TOML = '[project]\nname = "app"\ndependencies = [\n    "lancedb%s",\n]\n'
OLD, WORDS = "lancedb-old-text-index", "lancedb-common-words"


class Project(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.at = Path(place.name) / "app"
        self.at.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        told = ["git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false", *args]
        return subprocess.run(told, cwd=self.at, env=self.env, check=True, capture_output=True, text=True).stdout

    def save(self, **files):
        for name, text in files.items():
            path = self.at / {"lock": "uv.lock", "toml": "pyproject.toml", "code": "store.py", "npm": "package.json", "ts": "store.ts"}.get(name, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "change")

    def states(self, since=""):
        return {x["id"]: x for x in radar.look(self.at, KNOWN, since)["results"]}

    def state(self, since=""):
        return self.states(since)[OLD]["state"]


class Versions(unittest.TestCase):
    def test_lock_files(self):
        cases = [
            ("uv.lock", LOCK % "0.41.0", "pypi:lancedb", "0.41.0"),
            ("poetry.lock", '[[package]]\nname = "lancedb"\nversion = "0.41.0"\n', "pypi:lancedb", "0.41.0"),
            ("pylock.toml", '[[packages]]\nname = "lancedb"\nversion = "0.41.0"\n', "pypi:lancedb", "0.41.0"),
            ("Pipfile.lock", '"lancedb": {\n  "hashes": [\n "sha256:1"],\n "version": "==0.41.0"\n}', "pypi:lancedb", "0.41.0"),
            ("package-lock.json", '"node_modules/@lancedb/lancedb": {\n      "version": "0.39.0",', "npm:@lancedb/lancedb", "0.39.0"),
            ("pnpm-lock.yaml", "packages:\n\n  '@lancedb/lancedb@0.39.0(apache-arrow@18.1.0)':\n    resolution: {}\n", "npm:@lancedb/lancedb", "0.39.0"),
            ("yarn.lock", '"@lancedb/lancedb@npm:^0.39.0":\n  version: 0.39.0\n', "npm:@lancedb/lancedb", "0.39.0"),
            ("yarn.lock", '"@lancedb/lancedb@^0.39.0":\n  version "0.39.0"\n', "npm:@lancedb/lancedb", "0.39.0"),
            ("bun.lock", '"@lancedb/lancedb": ["@lancedb/lancedb@0.39.0", "", {}]', "npm:@lancedb/lancedb", "0.39.0"),
        ]
        for name, text, package, version in cases:
            self.assertEqual(radar.versions_in(name, text, package), [(version, True)], name)

    def test_ranges(self):
        cases = [
            ("requirements.txt", "numpy\nlancedb[embeddings]>=0.30,<0.40  # search\n", ">=0.30,<0.40"),
            ("requirements.txt", "lancedb==0.41.0 ; python_version > '3.9' \\\n    --hash=sha256:1\n", "==0.41.0"),
            ("requirements.txt", "lancedb\n", ""),
            ("requirements.txt", "lancedb==0.41.0 --hash=sha256:1\n", "==0.41.0"),
            ("environment.yml", "  - lancedb=0.41.0=pypi_0\n", "==0.41.0"),
            ("pyproject.toml", TOML % ">=0.30", ">=0.30"),
            ("pyproject.toml", '[tool.poetry.dependencies]\nlancedb = "^0.30"\n', "^0.30"),
            ("pyproject.toml", '[tool.poetry.dependencies]\nlancedb = { version = "^0.30", optional = true }\n', "^0.30"),
            ("setup.py", "install_requires=['lancedb>=0.30', 'x']", ">=0.30"),
            ("environment.yml", "  - pip:\n    - lancedb==0.41.0\n", "==0.41.0"),
            ("package.json", '{"dependencies": {\n "@lancedb/lancedb": "^0.39.0",\n', "^0.39.0"),
        ]
        for name, text, spec in cases:
            package = "npm:@lancedb/lancedb" if name == "package.json" else "pypi:lancedb"
            self.assertEqual(radar.versions_in(name, text, package), [(spec, False)], name)
        self.assertEqual(radar.versions_in("pyproject.toml", '"llama-index-vector-stores-lancedb>=1",\n# "lancedb>=1",\n', "pypi:lancedb"), [])
        self.assertEqual(radar.versions_in("pyproject.toml", '[project.entry-points."x"]\nlancedb = "ours.store:LanceStore"\n', "pypi:lancedb"), [])
        self.assertEqual(radar.versions_in("requirements.txt", "langchain-lancedb==1.0\nlancedb-x==2\n", "pypi:lancedb"), [])

    def test_what_a_range_allows(self):
        for spec, yes, no in [(">=0.30,<0.40", "0.39.0", "0.40.0"), ("^0.39.0", "0.39.2", "0.40.0"), ("~0.39.0", "0.39.9", "0.40.0"), ("^1.2", "1.9.0", "2.0.0"),
                              ("~=0.39.0", "0.39.5", "0.40.0"), ("~=0.39", "0.42.0", "1.0.0"), ("==0.39.*", "0.39.1", "0.40.0"), ("", "9.0.0", None),
                              ("0.39.x", "0.39.4", "0.38.0"), (">=0.20 <0.30 || ^0.39.0", "0.39.0", "0.31.0"), ("!=0.38.0,>=0.30", "0.39.0", "0.38.0"), ("0.39.0", "0.39.0", "0.39.1")]:
            self.assertIs(radar._allows(spec, yes), True, spec)
            if no:
                self.assertIs(radar._allows(spec, no), False, spec)
        for spec in ("workspace:*", "git+https://example.com/x.git", "file:../x", "@ https://x/y.whl"):
            self.assertIsNone(radar._allows(spec, "0.39.0"), spec)


class States(Project):
    def test_an_index_that_may_be_older(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % ">=0.30", code=KEEPS % "")
        self.assertEqual(self.state(), "fine")
        self.assertIn("When you move to 0.38.0", self.states()[OLD]["why"])
        self.save(lock=LOCK % "0.41.0")
        item = self.states()[OLD]
        self.assertEqual(item["state"], "check")
        self.assertIn("moved from 0.37.1 to 0.41.0", item["why"])
        self.assertIn("store.py:6", item["why"])
        self.assertEqual(self.states()[WORDS]["state"], "note")

    def test_reasons_that_make_it_fine(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % ">=0.30", code=KEEPS % ", stem=False, remove_stop_words=False")
        self.save(lock=LOCK % "0.41.0")
        self.assertEqual({x["state"] for x in self.states().values()}, {"fine"})
        for options, state in [(', language="Spanish"', "fine"), (', language="Tamil"', "unknown"), (', language="German"', "check"), (", replace=True", "again")]:
            self.save(code=KEEPS % options)
            self.assertEqual(self.state(), state, options)
        self.save(code="import lancedb\n# table.create_fts_index('text')\ndb.open_table('docs').search([1, 2])\n")
        self.assertEqual({x["state"] for x in self.states().values()}, {"fine"})

    def test_new_project_or_new_index_is_not_older(self):
        self.save(lock=LOCK % "0.38.0", toml=TOML % ">=0.38", code=KEEPS % "")
        self.save(lock=LOCK % "0.41.0")
        self.assertEqual(self.state(), "fine")
        self.git("checkout", "-q", "--orphan", "other")
        self.save(lock=LOCK % "0.30.2", toml=TOML % "", code="import lancedb\n")
        self.save(lock=LOCK % "0.41.0")
        self.save(code=KEEPS % "")
        self.assertIn("did not make a text index while it used 0.30.2", self.states()[OLD]["why"])

    def test_a_version_too_old_to_shorten_words(self):
        self.save(lock=LOCK % "0.22.1", toml=TOML % "", code=KEEPS % "")
        self.git("checkout", "-q", "-b", "change")
        self.save(lock=LOCK % "0.41.0")
        self.assertIn("keeps whole words", self.states()[OLD]["why"])
        self.assertEqual(self.state("main"), "fine")
        self.save(code=KEEPS % ", stem=True")
        self.assertEqual(self.state(), "check")

    def test_it_says_when_it_cannot_tell(self):
        self.save(toml=TOML % " @ git+https://example.com/x.git", code=KEEPS % "")
        self.assertEqual({x["state"] for x in self.states().values()} or {"unknown"}, {"unknown"})
        self.save(lock=LOCK % "0.41.0", toml='[project]\nname = "app"\ndependencies = ["agno"]\n', code="import agno\n")
        self.assertEqual(self.state(), "unknown")
        self.save(toml=TOML % "", code=KEEPS % "")
        with tempfile.TemporaryDirectory() as copied:
            subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{self.at}", copied], env=self.env, check=True)
            item = {x["id"]: x for x in radar.look(Path(copied), KNOWN)["results"]}[OLD]
        self.assertEqual(item["state"], "check")
        self.assertIn("does not have its history", item["why"])

    def test_a_library_whose_range_allows_both(self):
        self.save(toml=TOML % ">=0.30", code=KEEPS % "")
        self.assertIn("after 0.38.0 came out", self.states()[OLD]["why"])
        self.env |= {"GIT_COMMITTER_DATE": "2026-06-01T00:00:00Z", "GIT_AUTHOR_DATE": "2026-06-01T00:00:00Z"}
        self.git("commit", "-q", "--amend", "-m", "older")
        self.assertIn("allows versions before and after 0.38.0", self.states()[OLD]["why"])
        self.assertEqual(self.state(), "check")
        self.save(toml=TOML % ">=0.30,<0.38")
        self.assertEqual(self.state(), "fine")

    def test_typescript(self):
        code = ('import * as lancedb from "@lancedb/lancedb";\nconst indices = await table.listIndices();\nif (!indices.some((i) => i.columns.includes("text")))\n'
                '  await table.createIndex("text", { config: lancedb.Index.fts(%s) });\n')
        self.save(npm='{"dependencies": {\n"@lancedb/lancedb": "0.26.2"\n}}\n', ts=code % "")
        self.save(npm='{"dependencies": {\n"@lancedb/lancedb": "0.33.0"\n}}\n')
        self.assertEqual((self.state(), self.states()[WORDS]["state"]), ("fine", "note"))
        self.save(npm='{"dependencies": {\n"@lancedb/lancedb": "0.39.0"\n}}\n')
        self.assertEqual(self.state(), "check")
        self.assertIn("createIndex", self.states()[OLD]["fix"])
        self.save(ts=code % "{ stem: false, removeStopWords: false }")
        self.assertEqual({x["state"] for x in self.states().values()}, {"fine"})
        self.save(ts=(code % "").replace("listIndices", "schema"))
        self.assertEqual(self.state(), "check")
        self.save(ts=(code % "").replace("listIndices", "schema").replace("fts()", "fts(), replace: true"))
        self.assertEqual(self.state(), "again")

    def test_other_engines_are_not_this_one(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % "", code='import lancedb\n')
        self.save(lock=LOCK % "0.41.0", **{"duck.py": 'import duckdb\ncon.execute("PRAGMA create_fts_index(\'docs\', \'id\', \'text\')")\n',
                                          "tests/test_store.py": KEEPS % ""})
        self.assertEqual(self.state(), "fine")

    def test_only_what_a_change_brings(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % ">=0.30", code=KEEPS % "")
        self.git("checkout", "-q", "-b", "upgrade")
        self.save(lock=LOCK % "0.41.0")
        item = self.states("main")[OLD]
        self.assertEqual((item["state"], item["new"]), ("check", True))
        self.assertIn("This change moves it from 0.37.1 to 0.41.0", item["why"])
        self.git("checkout", "-q", "-b", "other")
        self.save(readme="x")
        item = self.states("upgrade")[OLD]
        self.assertEqual((item["state"], item["new"]), ("check", False))

    def test_two_folders_with_different_versions(self):
        self.save(code=KEEPS % "", **{"a/uv.lock": LOCK % "0.41.0", "b/uv.lock": LOCK % "0.37.1"})
        self.git("checkout", "-q", "-b", "other")
        self.save(readme="x")
        self.assertFalse(self.states("main")[OLD]["new"])
        self.save(**{"b/uv.lock": LOCK % "0.42.1"})
        self.assertTrue(self.states("main")[OLD]["new"])


class More(Project):
    """The faults that are found by what the code calls."""

    def more(self, since=""):
        return {x["id"]: x for x in radar.look(self.at, KNOWN, since)["results"] if x.get("more")}

    def said(self, wanted, *cases, **files):
        for code, state in cases:
            self.save(code=code, **files)
            self.assertEqual(self.more()[wanted]["state"], state, code)

    def test_the_list_is_whole(self):
        raw = json.loads(radar.LIST.read_text(encoding="utf8"))["more"]["faults"]
        self.assertEqual([x["id"] for x in raw], [x["id"] for x in KNOWN["more"]["faults"]])  # None was left out for being written wrong.
        self.assertEqual(len({x["id"] for x in [*raw, *KNOWN["faults"]]}), len(raw) + len(KNOWN["faults"]))

    def test_the_part_that_fails_has_to_be_used(self):
        self.said("haystack-word-review",
                  ("from haystack.components.converters import DOCXToDocument\nc = DOCXToDocument()\n", "check"),
                  ("from haystack.components import converters as c\nBY_TYPE = {'.docx': c.DOCXToDocument}\n", "check"),
                  ("from haystack.components.converters import DOCXToDocument\n", "fine"),
                  ("from haystack.components.converters import DOCXToDocument\ndef f(x: DOCXToDocument): return isinstance(x, DOCXToDocument)\n", "fine"),
                  ("from ours import DOCXToDocument\nimport haystack\nc = DOCXToDocument()\n", "fine"),
                  ("import haystack\n# c = DOCXToDocument()\ntext = 'DOCXToDocument()'\n", "fine"),
                  toml='dependencies = ["haystack-ai==2.9.0"]\n')

    def test_the_version_has_to_be_one_with_the_fault(self):
        code = "from haystack.components.converters import DOCXToDocument\nc = DOCXToDocument()\n"
        for spec, review, blocks in [("==2.9.0", "check", "check"), (">=2.0", "fine", "check"), (">=2.0,<3", "check", "check"), ("==2.2.0", "fine", "fine"), ("==3.5.0", "fine", "check")]:
            self.save(toml=f'dependencies = ["haystack-ai{spec}"]\n', code=code)
            found = self.more()
            self.assertEqual((found["haystack-word-review"]["state"], found["haystack-word-blocks"]["state"]), (review, blocks), spec)

    def test_options(self):
        call = "from trafilatura import extract\n"
        self.said("trafilatura-headings",
                  (call + "extract(x, include_links=True)\n", "check"),
                  (call + "extract(x, include_links=False)\n", "fine"),
                  (call + "extract(x)\n", "fine"),
                  (call + "LINKS = True\nextract(x, include_links=LINKS)\n", "check"),
                  (call + "OPTIONS = {'include_links': True}\nextract(x, **OPTIONS)\n", "check"),
                  (call + "OPTIONS = dict(include_tables=True)\nextract(x, **OPTIONS)\n", "fine"),
                  (call + "def get(x, links=True): return extract(x, include_links=links)\n", "check"),
                  (call + "def get(x, links=False): return extract(x, include_links=links)\n", "unknown"),
                  (call + "def get(x, **more): return extract(x, **more)\n", "unknown"),
                  toml='dependencies = ["trafilatura==2.3.1"]\n')

    def test_the_kind_of_file(self):
        self.said("markitdown-csv", ("from markitdown import MarkItDown\nTYPES = ['.csv', '.pdf']\nmd = MarkItDown()\n", "unknown"), toml='dependencies = ["markitdown==0.1.5"]\n')
        self.said("docling-tables",
                  ("from docling.document_converter import DocumentConverter\nc = DocumentConverter(allowed_formats=[InputFormat.PDF])\n", "unknown"),
                  ("from docling.document_converter import DocumentConverter\nc = DocumentConverter(allowed_formats=[InputFormat.PDF, InputFormat.DOCX])\n", "check"),
                  toml='dependencies = ["docling==2.100.0"]\n')
        self.said("pypdf-old-value",
                  ("from pypdf import PdfReader\ntext = PdfReader(x).pages[0].extract_text()\n", "check"),
                  ("from pypdf import PdfReader\nassert len(PdfReader(x).pages) == 4\n", "fine"),
                  toml='dependencies = ["pypdf==6.9.2"]\n')

    def test_chroma(self):
        self.said("chroma-recall",
                  ("import chromadb\nc = chromadb.PersistentClient(path='x')\n", "check"),
                  ("import chromadb\nc = chromadb.PersistentClient(path='x').create_collection('a', metadata={'hnsw:search_ef': 100})\n", "fine"),
                  ("import chromadb\nc = chromadb.HttpClient()\n", "unknown"),
                  ("import chromadb\nc = chromadb.Client(chromadb.Settings(chroma_api_impl='rest', chroma_server_host='x'))\n", "unknown"),
                  toml='dependencies = ["chromadb==0.5.23"]\n')

    def test_small_ones_never_fail_and_need_no_version(self):
        self.save(readme="x", code="from langchain_text_splitters import MarkdownHeaderTextSplitter\ns = MarkdownHeaderTextSplitter([])\n")
        found = radar.look(self.at, KNOWN)
        self.assertEqual([(x["id"], x["state"]) for x in found["results"] if x["state"] != "fine"], [("langchain-tabs", "note")])
        self.assertIn("every published version", radar.report(found, KNOWN))
        self.assertIn("no file here says which version", radar.report(found, KNOWN))
        self.save(code="from langchain_text_splitters import TokenTextSplitter\ns = TokenTextSplitter()\n")
        self.assertNotIn("langchain-letters", {k for k, x in self.more().items() if x["state"] != "fine"})
        self.save(code="from langchain_text_splitters import TokenTextSplitter\ns = TokenTextSplitter()\n# " + "返品は三十日以内にご連絡ください。" * 3)
        self.assertEqual(self.more()["langchain-letters"]["state"], "note")

    def test_lancedb_text_rank(self):
        self.save(lock=LOCK % "0.24.3", toml=TOML % ">=0.20", code=KEEPS % "")
        self.assertEqual(self.more()["lancedb-text-rank"]["state"], "check")
        for tantivy, state in [("True", "fine"), ("self.tantivy", "fine"), ("False", "check")]:
            self.save(code=KEEPS % f", use_tantivy={tantivy}")
            self.assertEqual(self.more()["lancedb-text-rank"]["state"], state, tantivy)
        self.save(lock=LOCK % "0.25.3", code=KEEPS % "")
        self.assertEqual(self.more()["lancedb-text-rank"]["state"], "fine")

    def test_the_library_itself_and_its_copies(self):
        inside = {"haystack/__init__.py": "", "haystack/components/converters/multi.py": "from haystack.components.converters import DOCXToDocument\nc = DOCXToDocument()\n"}
        self.save(toml='[project]\nname = "x"\ndependencies = ["haystack-ai==2.9.0"]\n', **inside)
        self.assertEqual(self.more()["haystack-word-review"]["state"], "fine")
        self.save(**{"app/__init__.py": "", "app/haystack/__init__.py": "", "app/haystack/read.py": inside["haystack/components/converters/multi.py"]})
        self.assertEqual(self.more()["haystack-word-review"]["state"], "check")

    def test_each_file_with_the_version_of_its_folder(self):
        code = "import chromadb\nc = chromadb.PersistentClient(path='x')\n"
        self.save(**{"a/requirements.txt": "chromadb==0.5.23\n", "b/requirements.txt": "chromadb==1.5.0\n", "b/store.py": code})
        self.assertEqual(self.more()["chroma-recall"]["state"], "fine")
        self.save(**{"a/store.py": code})
        self.assertIn("a/store.py:2", self.more()["chroma-recall"]["why"])

    def test_only_what_a_change_brings(self):
        code = "from haystack.components.converters import DOCXToDocument\nc = DOCXToDocument()\n"
        self.save(toml='dependencies = ["haystack-ai==2.9.0"]\n', code=code)
        self.git("checkout", "-q", "-b", "other")
        self.save(readme="x")
        item = self.more("main")["haystack-word-review"]
        self.assertEqual((item["state"], item["new"]), ("check", False))
        self.git("checkout", "-q", "--orphan", "start")
        self.save(toml='dependencies = ["haystack-ai==2.9.0"]\n', code="import haystack\n")
        self.git("checkout", "-q", "-b", "uses")
        self.save(code=code)
        self.assertTrue(self.more("start")["haystack-word-review"]["new"])
        self.git("checkout", "-q", "--orphan", "good")
        self.save(toml='dependencies = ["chromadb==0.6.3"]\n', code="import chromadb\nc = chromadb.PersistentClient()\n")
        self.git("checkout", "-q", "-b", "back")
        self.save(toml='dependencies = ["chromadb==0.6.2"]\n')
        self.assertTrue(self.more("good")["chroma-recall"]["new"])

    def test_what_people_read(self):
        self.save(toml='dependencies = ["haystack-ai==2.9.0"]\n', code="from haystack.components.converters import DOCXToDocument\nc = DOCXToDocument()\n")
        found = radar.look(self.at, KNOWN)
        text = radar.report(found, KNOWN)
        self.assertIn("CHECK  Haystack: Word files lose what was added in review", text)
        self.assertIn("store.py:2 uses DOCXToDocument, and haystack-ai 2.9.0 has this fault.", text)
        self.assertNotIn("CSVDocumentCleaner", text)
        self.assertIn("more known faults of these libraries", text)
        self.assertIn("**Haystack: Word files lose", radar.markdown(found, KNOWN))

    def test_a_list_that_grows_stops_nobody(self):
        data = json.loads(radar.LIST.read_text(encoding="utf8"))
        many = len(data["more"]["faults"])
        data["more"]["faults"][0]["kind_of_tomorrow"] = 1
        data["more"]["faults"][1]["what"] = "<img src=x>"
        data["more"]["faults"][2]["calls"] = {"os.system": []}
        self.assertEqual(len(radar.read_list(json.dumps(data))["more"]["faults"]), many - 3)
        data["more"] = "x"
        self.assertEqual(radar.read_list(json.dumps(data))["more"]["faults"], [])
        del data["more"]
        self.assertEqual(radar.read_list(json.dumps(data))["more"]["faults"], [])


class Command(Project):
    def run_it(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = radar.main([str(self.at), *args])
        return code, out.getvalue(), err.getvalue()

    def test_exit_codes_and_text(self):
        self.save(readme="nothing")
        self.assertEqual(self.run_it()[0], 0)
        self.save(lock=LOCK % "0.37.1", code=KEEPS % "", toml=TOML % "")
        self.assertEqual(self.run_it()[0], 0)
        self.save(lock=LOCK % "0.42.1")
        code, out, _ = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("CHECK  A text index made before LanceDB 0.38.0 stops finding some words", out)
        self.assertNotIn("{since}", out)
        self.assertEqual(json.loads(self.run_it("--json")[1])["results"][0]["state"], "check")
        self.assertEqual(self.run_it("--since", "nowhere")[0], 2)
        self.assertEqual(self.run_it("--since", "HEAD")[0], 0)

    def test_a_version_that_was_not_tested_is_never_fine(self):
        cases = [("==0.3.86", "has not tested this version, only 1.4.9 to 1.9.7"), ("==99.0.0", "has not tested this version"), ("<1.0", "has not tested this version"),
                 ("==1.4.9", ": tested, no fault found"), ("==1.4.9.1", "the Radar tested 1.4.9 to 1.9.7, no fault found"), (">=0.3", "the Radar tested 1.4.9 to 1.9.7, no fault found")]
        for spec, words in cases:
            self.save(toml=f'dependencies = ["langchain-core{spec}"]\n')
            code, out, _ = self.run_it()
            self.assertEqual(code, 0)
            self.assertIn(words, out, spec)
            told = json.loads(self.run_it("--json")[1])["uses"][0]["untested"]
            page = radar.markdown(radar.look(self.at, KNOWN), KNOWN)
            if "not tested" in words:
                self.assertNotIn("no fault found", out, spec)
                self.assertEqual(len(told), 1)
                self.assertIn("### Memora Radar: nothing to fix in what the Radar has tested\n", page)
                self.assertIn("has not tested this version", page)
            else:
                self.assertEqual(told, [])
                self.assertIn("### Memora Radar: nothing to fix\n", page)

    def test_only_some_of_the_versions_were_tested(self):
        self.save(**{"a/requirements.txt": "langchain-core==0.3.86\n", "b/requirements.txt": "langchain-core==1.9.7\n"})
        out = self.run_it()[1]
        self.assertIn("the Radar has not tested 0.3.86, only 1.4.9 to 1.9.7", out)
        self.assertNotIn("no fault found", out)
        self.save(**{"b/requirements.txt": "langchain-core==0.3.80\n"})
        self.assertIn("the Radar has not tested these versions, only", self.run_it()[1])

    def test_a_list_from_the_network_is_checked(self):
        for change in (lambda x: x["faults"][0].update(what="<img src=x>"), lambda x: x["faults"][0].update(proof="https://example.com/x"),
                       lambda x: x["faults"][0].update(id="../x"), lambda x: x.update(format="other"), lambda x: x["faults"][0].update(title="see [this](x)"),
                       lambda x: x["faults"][0]["packages"]["pypi:lancedb"].update(since="x"), lambda x: x["faults"][0].pop("what")):
            data = copy.deepcopy(KNOWN)
            change(data)
            with self.assertRaises((ValueError, KeyError, TypeError)):
                radar.read_list(json.dumps(data))

    def test_names_of_files_cannot_write_in_the_page(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % "", **{"a`@x[y](z)<b>.py": KEEPS % ""})
        self.save(lock=LOCK % "0.42.1")
        text = radar.markdown(radar.look(self.at, KNOWN), KNOWN)
        self.assertNotRegex(text, r"@x|\[y\]|<b>")


@unittest.skipUnless(SCRIPT.exists(), "only in the repository")
class Action(Project):
    def setUp(self):
        super().setUp()
        self.issues, self.refuse, self.served = [], 0, None
        test = self

        class Fake(http.server.BaseHTTPRequestHandler):
            def answer(self, code, body):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                if self.path == "/radar.json":
                    return self.answer(200, test.served) if test.served else self.answer(404, {})
                self.answer(200, test.issues)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if test.refuse:
                    return self.answer(test.refuse, {})
                test.issues.append({**body, "html_url": f"https://github.com/a/b/issues/{len(test.issues) + 1}"})
                self.answer(201, test.issues[-1])

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def run_it(self, event, **more):
        summary = self.at.parent / "summary"
        summary.unlink(missing_ok=True)
        env = {k: v for k, v in self.env.items() if not k.startswith(("GITHUB_", "RADAR_")) and not k.lower().endswith("_proxy")}
        env |= {"GITHUB_EVENT_NAME": event, "GITHUB_API_URL": self.url, "GITHUB_REPOSITORY": "a/b", "GITHUB_TOKEN": "t", "RADAR_LIST": f"{self.url}/radar.json",
                "GITHUB_STEP_SUMMARY": str(summary), **more}
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "look"], cwd=self.at, env=env, capture_output=True, text=True, encoding="utf8")
        return done.returncode, done.stdout + done.stderr, summary.read_text(encoding="utf8") if summary.exists() else ""

    def pull(self, **files):
        self.git("checkout", "-q", "-B", "change", "main")
        self.save(**files)
        self.git("checkout", "-q", "-B", "merge", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "change")

    def test_a_pull_request(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % ">=0.30", code=KEEPS % "")
        self.pull(readme="other")
        code, out, _ = self.run_it("pull_request")
        self.assertEqual(code, 0, out)
        self.pull(lock=LOCK % "0.41.0")
        code, out, summary = self.run_it("pull_request")
        self.assertEqual(code, 1, out)
        self.assertIn("::error file=uv.lock,title=Memora Radar::", out)
        self.assertIn("### Memora Radar: this change needs one more step", summary)
        code, out, _ = self.run_it("pull_request", RADAR_REPORT_ONLY="true")
        self.assertEqual(code, 0)
        self.assertIn("::warning file=uv.lock", out)
        self.assertEqual(self.issues, [])
        self.git("branch", "-f", "main", "merge")
        self.pull(readme="after")
        self.assertEqual(self.run_it("pull_request")[0], 0)

    def test_every_week_one_issue_for_each_fault(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % ">=0.30", code=KEEPS % "")
        self.save(lock=LOCK % "0.41.0")
        self.assertEqual(self.run_it("schedule")[0], 0)
        self.assertEqual(len(self.issues), 1)
        self.assertIn("a text index made before LanceDB 0.38.0", self.issues[0]["title"])
        self.assertIn("](https://redirect.github.com/lancedb/", self.issues[0]["body"])  # A direct link would leave a mark in LanceDB's own issue.
        self.assertNotIn("](https://github.com/", self.issues[0]["body"])
        self.assertEqual(self.run_it("schedule")[0], 0)
        self.assertEqual(len(self.issues), 1)
        self.served = copy.deepcopy(KNOWN)  # Another fault is added to the public list, with no new version of this action.
        self.served["updated"] = "2027-02-01"
        self.served["faults"].append({**self.served["faults"][0], "id": "made-up-fault", "title": "A made-up fault since {since}"})
        self.assertEqual(self.run_it("schedule")[0], 0)
        self.assertEqual([x["title"] for x in self.issues][1:], ["Memora Radar: a made-up fault since 0.38.0"])

    def test_several_on_the_same_day_share_one_issue(self):
        self.save(toml='dependencies = ["haystack-ai==2.9.0"]\n', code="from haystack.components.converters import DOCXToDocument\nc = DOCXToDocument()\n")
        self.assertEqual(self.run_it("schedule")[0], 0)
        self.assertEqual([x["title"] for x in self.issues], ["Memora Radar: 2 known faults to check"])
        self.assertIn("<!-- memora-radar:haystack-word-review -->", self.issues[0]["body"])
        self.assertEqual(self.run_it("schedule")[0], 0)
        self.assertEqual(len(self.issues), 1)

    def test_a_pull_request_that_starts_to_use_the_part_that_fails(self):
        self.save(toml='dependencies = ["trafilatura==2.3.1"]\n', code="from trafilatura import extract\nt = extract(x)\n")
        self.pull(code="from trafilatura import extract\nt = extract(x, include_links=True)\n")
        code, out, summary = self.run_it("pull_request")
        self.assertEqual(code, 1, out)
        self.assertIn("::error file=pyproject.toml,title=Memora Radar::Trafilatura: web pages lose their headings", out)
        self.assertIn("This change brings it.", summary)

    def test_when_it_cannot_write_or_download(self):
        self.save(lock=LOCK % "0.37.1", toml=TOML % ">=0.30", code=KEEPS % "")
        self.save(lock=LOCK % "0.41.0")
        self.refuse = 403
        code, out, _ = self.run_it("schedule")
        self.assertEqual(code, 1)
        self.assertIn("issues: write", out)
        self.assertIn("could not download today's list", out)
        self.assertEqual(self.run_it("schedule", RADAR_ISSUES="false")[0], 0)

    def test_the_command_connects_only_when_asked(self):
        self.save(readme="x")
        self.served = {**copy.deepcopy(KNOWN), "updated": "2027-02-01"}
        env = {k: v for k, v in self.env.items() if not k.lower().endswith("_proxy")} | {"RADAR_LIST": f"{self.url}/radar.json"}
        run = lambda *args: subprocess.run([sys.executable, "-m", "memora_checks", "radar", str(self.at), *args], cwd=SCRIPT.parent.parent / "python",
                                           env=env, capture_output=True, text=True, encoding="utf8")
        self.assertIn("up to 2027-02-01", run("--latest").stdout)
        self.assertIn("up to " + KNOWN["updated"], run().stdout)
        self.served = None
        self.assertIn("could not download", run("--latest").stderr)


if __name__ == "__main__":
    unittest.main()
