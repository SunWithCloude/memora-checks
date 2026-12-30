# SPDX-License-Identifier: Apache-2.0
"""Set up a retrieval check in your own repository, and run it. Standard library only, no network of its own.

memora-checks init finds your search function, writes draft questions and a workflow. It never replaces a file.
memora-checks run asks every question again and names the ones that lost their source since the saved run.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import csv
import gc
import importlib.util
import inspect
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import warnings
from collections import Counter
from datetime import date
from pathlib import Path

from . import __version__, borrow, comment, guard, ranked

FOLDER = "retrieval-check"
WATCHED = "watched"  # Inside FOLDER: one file for each question that broke once and that somebody chose to watch for good.
WORKFLOW = ".github/workflows/retrieval-check.yml"
POSTER = ".github/workflows/memora-comment.yml"
SKIP = {"node_modules", "venv", ".venv", "env", "site-packages", "dist", "build", "__pycache__", ".git", FOLDER}
ASIDE = {"test", "tests", "testing", "eval", "evals", "evaluation", "benchmark", "benchmarks", "examples", "migrations"}
NOT_THE_APP = ASIDE | {"docs", "notebooks"}  # Folders whose code is not what answers people.
VERBS = (("retriev", 5), ("search", 4), ("similar", 4), ("lookup", 2), ("query", 2), ("rank", 2), ("recommend", 2), ("find", 1),
         ("context", 1))
OTHER_JOBS = re.compile(
    r"web|google|tavily|rewrite|expand|build|make|creat|embed|log|format|parse|valid|cache|config|route|index_|stat|count"
    r"|^on_|augment|extract|compile|token|normali|classif|detect|terms|title|url|plugin|stream|multimodal|answer|rerank|^_?(is|has)_"
)
# Names that change something, or that search somewhere else. They are never proposed.
CHANGES = re.compile(
    r"(?:^|_)(delete|remove|drop|clear|purge|reset|insert|update|upsert|save|store|add|set|write|send|post|submit|publish|run|exec"
    r"|execute|sql|crawl|download|scrape|train|sync|mark|record|track|cancel|approve)(?:_|$)"
)
ELSEWHERE = re.compile(r"web|google|bing|tavily|serp|duckduckgo|brave|arxiv|pubmed|wikipedia|youtube|github|jira|slack|libgen|gmail", re.I)
ORDINARY = re.compile(r"(HOME|PATH|USER|LOGNAME|SHELL|TERM|LANG|LC_.*|TMP|TEMP|TMPDIR|PWD|TZ|CI|EDITOR|DISPLAY|HOSTNAME"
                      r"|PYTHON.*|VIRTUAL_ENV|CONDA.*|XDG_.*|GITHUB_.*|RUNNER_.*|MEMORA_.*|UV_.*|PIP_.*|SSL_.*|.*_PROXY)")
LOGS = re.compile(r"log|history|session|feedback|trace|transcript|conversation|user|customer|cache", re.I)
GOLD = ("relevant", "relevant_ids", "relevant_docs", "relevant_doc_ids", "relevant_document_ids", "relevant_documents", "relevant_sources",
        "relevant_chunks", "relevant_chunk_ids", "expected", "expect", "expected_sources", "expected_source", "expected_ids", "expected_id",
        "expected_docs", "expected_doc", "expected_path", "expected_title", "expected_doc_ids", "expected_documents", "expected_document_ids", "expected_files", "expected_file", "gold",
        "gold_ids", "gold_sources", "gold_docs", "gold_doc_ids", "ground_truth", "ground_truth_ids", "supporting_docs", "evidence",
        "sources", "source", "doc_id", "document_id", "documents", "document", "docs", "files", "file")
# What a search that costs nothing is made of: these, and the standard library without what reaches out or runs something else.
LOCAL = {"numpy", "scipy", "sklearn", "rank_bm25", "rapidfuzz", "snowballstemmer", "regex", "yaml", "pydantic", "typing_extensions"}
REACHES = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "imaplib", "poplib", "nntplib", "telnetlib", "xmlrpc", "socketserver", "asyncio",
           "asyncore", "subprocess", "multiprocessing", "ctypes", "importlib", "imp", "runpy", "webbrowser", "sqlite3", "dbm", "shelve", "shutil",
           "pickle", "marshal", "pty", "signal", "code", "codeop", "cgi", "wsgiref", "venv", "ensurepip", "builtins", "posix", "nt", "winreg"}
ACTS = {"write", "writelines", "write_text", "write_bytes", "mkdir", "unlink", "rmdir", "touch", "symlink_to", "hardlink_to", "rename", "dump",
        "execute", "executescript", "executemany", "import_module", "extractall", "save", "savez", "savetxt", "tofile", "FileHandler", "RotatingFileHandler"}
READS = {"getenv", "listdir", "walk", "scandir", "getcwd", "fspath", "cpu_count", "getpid", "fsencode", "fsdecode", "stat", "lstat", "fstat",
         "access", "read", "close", "fdopen", "supports_dir_fd"}  # What os can do and only reads.
KEYED = re.compile(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|URL|URI|HOST|ENDPOINT|DSN")  # A setting that says there is a service behind it.
NUMBERS = re.compile(r"ndarray|NDArray|NumpyArray|Tensor|float|Vector|Embedding|Array")  # A query of numbers is not a question that somebody types.
MATRICES = {"vectors", "vector", "matrix", "matrices", "embeddings", "doc_embeddings", "document_embeddings", "corpus_embeddings", "query_embedding", "candidates_embeddings"}
MATHS = re.compile(r"cosine|euclid|manhattan|jaccard|levenshtein|hamming|dot_?product|distance|similarity(_scores?|_matrix)?$")  # A formula that a search uses.
MANY_ASKED = {"queries", "questions"}  # A search that takes several questions at once is asked one.
HOOKS = {"_retrieve": "retrieve", "_get_relevant_documents": "invoke"}  # LlamaIndex and LangChain.
CLEAR = 7  # The score from which the only function found is taken for the search.
TYPED = ("question", "query", "user_query", "search_query", "prompt", "q")
MADE = re.compile(r"result|report|output|predict|answers|judg|metric|usage|baseline|snapshot|(^|[/_-])runs?([/_.-]|$)", re.I)  # Written by a run, not by a person.
KEYS = ("id", "_id", "doc_id", "document_id", "item_id", "docid", "uid", "key", "record_id", "source", "path", "file", "name")
BODIES = ("text", "content", "body", "page_content", "contents", "document", "passage", "chunk")
OWN = 100  # Questions of the project's own tests that init takes.
MANY = ("documents", "docs", "records", "corpus", "passages", "chunks", "items", "rows", "entries", "texts", "data")
FILLS = re.compile(r"add|index|fit|build|load|ingest|upsert|insert|update|from_")
PLAIN = {"str", "bool", "int", "float", "None", "bytes", "set", "Path"}  # What a search does not return.
ASKED = {"query", "question", "q", "text", "prompt", "query_text", "search_query", "user_query", "query_str", "user_question"}
LIMITS = ("k", "top_k", "topk", "top_n", "topn", "n_results", "limit", "num_results", "max_results", "n", "top", "size")
LISTS = ("results", "hits", "matches", "records", "documents", "docs", "source_documents", "sources", "chunks", "contexts", "nodes",
         "points", "items", "passages", "citations", "data")
INSIDE = ("metadata", "payload", "meta", "node", "document", "chunk", "passage", "entity", "_source")
NAMES = ("source", "file_path", "filepath", "source_file", "path", "file_name", "filename", "file", "url", "source_url",
         "link", "source_id", "doc_id", "document_id", "doc", "title", "heading", "section", "slug", "key", "item_id",
         "article_id", "page_id", "id", "_id", "chunk_id", "name")
NOT_DOCS = {"AGENTS", "CLAUDE", "GEMINI", "CHANGELOG", "CONTRIBUTING", "CODE_OF_CONDUCT", "SECURITY", "LICENSE", "NOTICE"}
PLAIN_HEADINGS = {"introduction", "overview", "installation", "table of contents", "contents", "license", "references",
                  "summary", "conclusion", "getting started", "usage", "requirements", "contributing", "changelog"}


STORES = {"Chroma", "FAISS", "Qdrant", "QdrantVectorStore", "PineconeVectorStore", "Pinecone", "PGVector", "InMemoryVectorStore",
          "Weaviate", "WeaviateVectorStore", "Milvus", "LanceDB", "ElasticsearchStore", "MongoDBAtlasVectorSearch",
          "SupabaseVectorStore", "RedisVectorStore", "OpenSearchVectorSearch"}


class Stop(Exception):
    """A message for the person, not a crash."""


def _safe(text: object) -> str:
    """Text from the project or an error, fit to print: without keys and without control characters."""
    said = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", " ", str(text))
    for name, value in os.environ.items():
        if len(value) >= 8 and re.search(r"KEY|TOKEN|SECRET|PASS|PWD|URL|URI|DSN|CREDENTIAL|AUTH", name) and not ORDINARY.fullmatch(name):
            said = said.replace(value, f"[{name}]")
    said = re.sub(r"(://[^/\s:@]*:)[^@\s]+@", r"\1[hidden]@", said)
    said = re.sub(r"""(?i)((?:key|token|secret|password)\w*["']?\s*[=:]\s*["'])[^"']{6,}""", r"\1[hidden]", said)
    return re.sub(r"\b(?:sk|pk|rk|ghp|gho|ghs|hf|gsk|xox[abps]|AIza|eyJ|pcsk|github_pat)[-_]?[\w-]{12,}(?:\.[\w-]+)*", "[hidden]", said)


# --- Reading the repository -------------------------------------------------------------------------------------------


def _git(folder: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf8")
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def _files(root: Path, links: bool = False) -> list[Path]:
    """What git would commit, or everything outside the usual build folders."""
    listed = _git(root, "ls-files", "-co", "--exclude-standard", "-z")
    if listed is None:
        found = [path for path in root.rglob("*") if path.is_file()]
    else:
        found = [root / name for name in listed.split("\0") if name]
    return sorted(path for path in found if not SKIP & set(path.relative_to(root).parts)
                  and (path.is_file() or links and path.is_symlink()))


def _parsed(path: Path) -> ast.Module | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # About their code, which is not what they asked for.
            return ast.parse(path.read_text(encoding="utf8"))
    except (SyntaxError, ValueError, OSError, RecursionError):
        return None


def _module(path: Path, root: Path, imported: Counter, tops: set[str]) -> tuple[str, Path]:
    """How the repository itself imports this file, and the folder that has to be on the path for that."""
    parts = path.relative_to(root).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    names = [(imported[".".join(parts[at:])], at) for at in range(len(parts))]
    used = [(count, -at) for count, at in names if count and (at < len(parts) - 1 or len(parts) == 1 or count > 1)]
    if used:
        at = -max(used)[1]
    else:
        at = len(parts) - 1
        while at and (root.joinpath(*parts[:at]) / "__init__.py").exists():
            at -= 1
        # Folders without __init__.py are imported from the first one that other files import from.
        at = next((i for i in range(at) if parts[i] in tops), at)
    while at < len(parts) - 1 and not all(part.isidentifier() for part in parts[at:]):
        at += 1
    return ".".join(parts[at:]), root.joinpath(*parts[:at])


def _signature(function: ast.FunctionDef | ast.AsyncFunctionDef, method: bool) -> tuple[str | None, list[str], str | None]:
    """The parameter that takes the question, what else has no default, and the one that limits the results."""
    spec = function.args
    names = [arg.arg for arg in [*spec.posonlyargs, *spec.args]]
    free = names[: len(names) - len(spec.defaults)]
    free += [arg.arg for arg, default in zip(spec.kwonlyargs, spec.kw_defaults) if default is None]
    names += [arg.arg for arg in spec.kwonlyargs]
    if method:
        names, free = names[1:], free[1:]
    asked = next((name for name in names if name in ASKED), None)
    if asked is None and re.search(r"search|retriev", function.name):  # Only where its name says what the questions are for.
        typed = {arg.arg: ast.unparse(arg.annotation) if arg.annotation else "" for arg in [*spec.posonlyargs, *spec.args, *spec.kwonlyargs]}
        asked = next((name for name in names if name in MANY_ASKED and (not typed[name] and function.name in ("search", "retrieve") or re.fullmatch(r"(typing\.)?(list|List|Sequence|Iterable)\[str\]", typed[name]))), None)
    limit = next((name for name in names if name in LIMITS), None)
    return asked, [name for name in free if name not in (asked, limit)], limit


def _is_maths(function: ast.FunctionDef | ast.AsyncFunctionDef, asked: str, needs: list[str]) -> bool:
    """A formula that compares numbers, not a search that takes a question."""
    typed = next((arg.annotation for arg in [*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs] if arg.arg == asked), None)
    said, gives = (ast.unparse(one) if one is not None else "" for one in (typed, function.returns))
    if NUMBERS.search(gives) and not re.search(r"\bstr\b|[Dd]oc|Result|Hit|tuple|Tuple|dict|Dict", gives):  # Only scores come out.
        return True
    numbers = bool(NUMBERS.search(said)) and not re.search(r"\bstr\b|Document|Query|Any", said)
    return numbers or bool(MATRICES & set(needs)) or (
        bool(MATHS.search(function.name.lower())) and not re.search(r"search|retriev|find|top", function.name.lower()))


def _plain_name(name: str) -> str:
    """The same search under another name: with await, for several questions, with scores, or with its vectors."""
    name = re.sub(r"_async$|^async_|_async(?=_)|_batch$|^batch_?", "", name)
    name = re.sub(r"^a(?=similarity|search|query|retrieve|get_|max_marginal|invoke|lookup)", "", name)
    return re.sub(r"_(with|and)_(relevance_)?(scores?|vectors?)$", "", name).replace("max_marginal_relevance_search", "similarity_search")


def _one_of_each(found: list[dict]) -> list[dict]:
    """Without the other ways to call a search that is already there. The plain one that does not need an await stays."""
    bare = lambda item: re.sub(r"^Async|Async$", "", item["owner"] or "")  # noqa: E731
    waits = lambda item: item["wait"] or bare(item) != (item["owner"] or "")  # noqa: E731
    plain = {(item["module"].partition(".")[0], bare(item), _plain_name(item["name"])) for item in found if item["score"] > 0 and not waits(item)}
    best: dict[tuple, dict] = {}
    for item in found:
        name = _plain_name(item["name"])
        if waits(item) and item["owner"] and (item["module"].partition(".")[0], bare(item), name) in plain:
            continue
        key = item["module"], item["owner"], name
        kept = best.get(key)
        rank = lambda one: (one["wait"], one["name"] != name, len(one["name"]))  # noqa: E731, B023
        if kept is None or item["score"] > 0 and rank(item) < rank(kept):
            best[key] = {**item, "score": max(item["score"], kept["score"] if kept else item["score"])}
    return sorted(best.values(), key=lambda item: (-item["score"], item["where"]))


def _default(function: ast.FunctionDef | ast.AsyncFunctionDef, name: str | None) -> int | None:
    """How many results the search gives when nobody says: what its authors chose to use."""
    spec = function.args
    names = [arg.arg for arg in [*spec.posonlyargs, *spec.args]]
    pairs = [*zip(names[len(names) - len(spec.defaults):], spec.defaults), *zip([arg.arg for arg in spec.kwonlyargs], spec.kw_defaults)]
    value = getattr(dict(pairs).get(name), "value", None) if name else None
    return value if type(value) is int and 0 < value <= 50 else None


# --- Filling a search with the documents of the project's own test set ------------------------------------------------


def _fields(owner: ast.ClassDef) -> tuple[list[str], list[str]]:
    """What a class is made from: every name, and the ones without a default."""
    start = next((item for item in owner.body if getattr(item, "name", "") == "__init__"), None)
    if start is not None:
        spec = start.args
        names = [arg.arg for arg in [*spec.posonlyargs, *spec.args]][1:]
        free = names[: len(names) - len(spec.defaults)] if len(spec.defaults) <= len(names) else []
        return names + [arg.arg for arg in spec.kwonlyargs], free + [a.arg for a, d in zip(spec.kwonlyargs, spec.kw_defaults) if d is None]
    typed = [item for item in owner.body if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
             and "ClassVar" not in ast.unparse(item.annotation)]
    return [item.target.id for item in typed], [item.target.id for item in typed if item.value is None]  # type: ignore[union-attr]


def _slots(names: list[str], needed: list[str], corpus: dict) -> str | None:
    """The arguments that a document of the test set gives, or None when one that is needed is not there."""
    pairs = []
    for name in names:
        key = name if name in corpus["fields"] else None
        if key is None and name in needed:
            key = corpus["id"] if name in KEYS or name.endswith("_id") else corpus["body"] if name in BODIES else None
            if key is None:
                return None
        if key is not None:
            pairs.append((name, key))
    if not {corpus["id"], corpus["body"]} <= {key for _, key in pairs}:
        return None
    if [name for name, _ in pairs] == [key for _, key in pairs] and {key for _, key in pairs} == corpus["all"]:
        return "**document"
    return ", ".join(f"{name}=document[{json.dumps(key)}]" for name, key in pairs)


def _given(arg: ast.arg, corpus: dict, classes: dict[str, tuple]) -> tuple[str, tuple | None] | None:
    """The code that turns the documents into what this argument takes, and the class it has to import for that."""
    names = [getattr(node, "id", getattr(node, "attr", "")) for node in ast.walk(arg.annotation)] if arg.annotation else []
    if isinstance(arg.annotation, ast.Constant) and isinstance(arg.annotation.value, str):
        names = re.findall(r"\w+", arg.annotation.value)
    known = next((name for name in names if name in classes), None)
    if known:
        slots = _slots(*_fields(classes[known][0]), corpus)
        return (f"[{known}({slots}) for document in DOCUMENTS]", (known, classes[known][1])) if slots else None
    if arg.arg in MANY and (not names or {"dict", "Dict", "Mapping"} & set(names)):
        return "DOCUMENTS", None
    return None


def _feed(owner: ast.ClassDef, build: list[str], corpora: list[dict], classes: dict[str, tuple]) -> dict | None:
    """How to build this class with the documents that the project's own questions are about."""
    start = next((item for item in owner.body if getattr(item, "name", "") == "__init__"), None)
    for corpus in corpora:
        if len(build) == 1 and start is not None:
            arg = next(arg for arg in [*start.args.posonlyargs, *start.args.args, *start.args.kwonlyargs] if arg.arg == build[0])
            given = _given(arg, corpus, classes)
            if given:
                return {"corpus": corpus, "uses": given[1], "setup": f"searcher = {owner.name}({build[0]}={given[0]})\n"}
        if build:
            continue
        for item in owner.body:  # An empty one, filled with a method of its own.
            if not isinstance(item, ast.FunctionDef) or not FILLS.match(item.name) or item.decorator_list:
                continue
            args = [*item.args.posonlyargs, *item.args.args][1:]
            free = args[: len(args) - len(item.args.defaults)] if len(item.args.defaults) <= len(args) else []
            if len(free) == 1 and (given := _given(free[0], corpus, classes)):
                return {"corpus": corpus, "uses": given[1], "setup": f"searcher = {owner.name}()\nsearcher.{item.name}({given[0]})\n"}
            if slots := _slots([arg.arg for arg in args], [arg.arg for arg in free], corpus):
                return {"corpus": corpus, "uses": None,
                        "setup": f"searcher = {owner.name}()\nfor document in DOCUMENTS:\n    searcher.{item.name}({slots})\n"}
    return None


def _folder(name: str, root: Path) -> str | None:
    """A folder of the repository that an argument names: rules_dir is rules/, when there is one."""
    found = re.fullmatch(r"(\w+?)_(?:dir|directory|path|folder|root)", name)
    return found[1] if found and not SKIP & {found[1]} and (root / found[1]).is_dir() else None


def _is_sql(function: ast.AST, asked: str) -> bool:
    """Whether the question itself would be run as a command by a database."""
    return any(
        isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("execute", "executescript", "executemany", "raw", "read_sql")
        and node.args and getattr(node.args[0], "id", "") == asked
        for node in ast.walk(function)
    )


def _framework(value: ast.AST | None, llama: bool) -> tuple[str, str] | None:
    """The method to ask, and its limit, if this code makes a LangChain or LlamaIndex retriever or a vector store."""
    if not isinstance(value, ast.Call):
        return None
    name = getattr(value.func, "attr", getattr(value.func, "id", ""))
    if name == "as_retriever" or name.endswith("Retriever") and name != "BaseRetriever":
        return ("retrieve" if llama else "invoke"), ""
    if name == "as_query_engine":
        return "query", ""
    of = getattr(getattr(value.func, "value", None), "id", "")
    if name in STORES or of in STORES and name.startswith(("from_", "load_")):
        return "similarity_search", "k"
    return None


def _own(function: ast.AST):
    """What a function does itself, without the functions defined inside it."""
    for node in ast.iter_child_nodes(function):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            yield node
            yield from _own(node)


def _made(tree: ast.Module, llama: bool, theirs: set[str]) -> list[tuple]:
    """Module variables, and functions without arguments, that hold or return a retriever or a vector store."""
    found = []

    def kind_of(value: ast.AST | None) -> tuple[str, str] | None:
        """A class that the project defines itself is not one of the framework, whatever its name."""
        return None if getattr(getattr(value, "func", None), "id", "") in theirs else _framework(value, llama)

    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            kind = kind_of(node.value)
            if kind:
                found.append((node.targets[0].id, False, kind, node.lineno))
        elif isinstance(node, ast.FunctionDef) and node.name != "main" and not any(_signature(node, False)[:2]):
            names = {part.targets[0].id: part.value for part in _own(node)
                     if isinstance(part, ast.Assign) and isinstance(part.targets[0], ast.Name)}
            for part in _own(node):
                if isinstance(part, ast.Return):
                    kind = kind_of(names.get(getattr(part.value, "id", ""), part.value))
                    if kind:
                        found.append((node.name, True, kind, node.lineno))
                        break
    return found


def find_searches(root: Path, files: list[Path], named: str = "", sets: list[dict] | tuple = ()) -> list[dict]:
    """Functions that look like a search, the best one first. Nothing is imported or run.

    named: a function that the person asked for. It is found wherever it is and whatever it is called.
    sets: the project's own questions. The code that reads them shows which function it tests, whatever its name.
    """
    code = [path for path in files if path.suffix == ".py" and path.stem.isidentifier()]
    if len(code) > 1500:
        print(f"Reading {len(code)} Python files. This can take a minute.", flush=True)
    gc.disable()  # Millions of small objects that all stay: looking for garbage among them takes most of the time.
    try:
        return _find_searches(root, {path: tree for path in code if (tree := _parsed(path))}, named, sets)
    finally:
        gc.enable()


def _find_searches(root: Path, trees: dict[Path, ast.Module], named: str, sets: list[dict] | tuple) -> list[dict]:
    imported: Counter = Counter()
    calls: dict[Path, list[ast.Call]] = {}
    for path, tree in trees.items():
        calls[path] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                calls[path].append(node)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                imported[node.module] += 1
                imported.update(f"{node.module}.{name.name}" for name in node.names)
            elif isinstance(node, ast.Import):
                imported.update(name.name for name in node.names)
    tops = {name.partition(".")[0] for name in imported}
    llama = any(name.startswith("llama_index") for name in tops)
    classes = {node.name: (node, path) for path, tree in reversed(trees.items()) for node in tree.body if isinstance(node, ast.ClassDef)
               and not NOT_THE_APP & {part.lower() for part in path.relative_to(root).parts[:-1]}}
    theirs = {node.name for tree in trees.values() for node in tree.body if isinstance(node, ast.ClassDef)}
    corpora = [one["corpus"] for one in sets if one["corpus"]]
    tested: set[str] = set()  # What the code that reads the project's own questions calls.
    marks = {name for one in sets if one["labeled"] for name in one["marks"]}
    for path in trees:
        if marks and (path.name in marks or any(mark in path.read_text(encoding="utf8", errors="ignore") for mark in marks)):
            tested |= {node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                       for node in calls[path] if node.args or node.keywords}
    called: dict[str, set] = {}  # Who calls each name, and where each class is built.
    built_at: dict[str, list[str]] = {}
    makers: dict[str, tuple] = {}
    heirs: dict[str, list[tuple]] = {}
    for path, tree in trees.items():
        if NOT_THE_APP & {part.lower() for part in path.relative_to(root).parts[:-1]} or path.stem.startswith("test_"):
            continue
        for node in calls[path]:
            if getattr(getattr(node.func, "value", None), "id", "") != "re":
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                called.setdefault(name, set()).add(path)
                if name[:1].isupper():
                    built_at.setdefault(name, []).append(f"{path.relative_to(root).as_posix()}:{node.lineno}")
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    heirs.setdefault(getattr(base, "id", getattr(base, "attr", "")), []).append((node, path))
            if {"docs", "scripts", "tools"} & {part.lower() for part in path.relative_to(root).parts[:-1]}:
                continue
            if isinstance(node, ast.FunctionDef) and not _signature(node, False)[1] and not node.args.args[:1]:
                gives = {getattr(node.returns, "id", getattr(node.returns, "value", None))}
                gives |= {getattr(part.value.func, "id", None) for part in _own(node)
                          if isinstance(part, ast.Return) and isinstance(part.value, ast.Call)}
                for name in gives:
                    if isinstance(name, str) and name[:1].isupper():
                        makers.setdefault(name, (path, node.name))
    found = []
    for path, tree in trees.items():
        place = path.relative_to(root)
        if not named and (NOT_THE_APP & {part.lower() for part in place.parts[:-1]} or re.match(r"test_|conftest|setup$|.*_test$", path.stem)):
            continue
        for name, call, (method, limit), line in _made(tree, llama, theirs):
            module, base = _module(path, root, imported, tops)
            found.append({
                "score": 8 + 2 * (method != "similarity_search") + ("ensemble" in name.lower() or "hybrid" in name.lower()),
                "module": module, "base": base, "owner": None, "ready": None, "build": [], "name": name, "asked": "", "needs": [],
                "limit": limit or None, "k": None, "feed": None, "maker": None, "fills": [], "seen": [], "wait": False, "method": method, "call": call,
                "where": f"{place.as_posix()}:{line}",
            })
        built = {
            node.value.func.id: node.targets[0].id
            for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
            and isinstance(node.targets[0], ast.Name)
        }
        for owner in [None, *(node for node in tree.body if isinstance(node, ast.ClassDef))]:
            for node in (tree if owner is None else owner).body:
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                name = node.name.lower()
                asked, needs, limit = _signature(node, owner is not None)
                # What a framework asks its retrievers to write. People call the method of the class that they inherit.
                hook = HOOKS.get(node.name) if owner is not None and any(
                    re.search(r"Retriever$", getattr(base, "id", getattr(base, "attr", ""))) for base in owner.bases) else None
                if hook:
                    name, asked, needs, limit = hook, "", [], None
                points = max((value for verb, value in VERBS if verb in name), default=3 * (node.name in tested and asked not in ("text", "prompt")))
                if hook:
                    points = 1
                elif not asked or name.startswith("__") or (node.name != named if named else not points or OTHER_JOBS.search(name)):
                    continue
                if named and named not in (node.name, hook):
                    continue
                if not named and (CHANGES.search(name) or _is_sql(node, asked) or _is_maths(node, asked, needs)):
                    continue
                gives = ast.unparse(node.returns).strip("'\"") if node.returns else ""
                if named:
                    pass
                elif gives in PLAIN or re.match(r"(list|set|dict|tuple|List|Set)\[str\b", gives) and "query" in name:
                    continue
                ready, build, maker, lives, feed = None, [], None, path, None
                if owner is not None and owner.name not in built_at:
                    # A base class nobody builds: the class that inherits it is the one the app uses.
                    heir = next((pair for pair in heirs.get(owner.name, []) if pair[0].name in built_at), None)
                    if heir:
                        whole, (owner, lives) = owner, heir
                if owner is not None:
                    ready = built.get(owner.name)
                    start = next((item for item in owner.body if getattr(item, "name", "") == "__init__"), None)
                    build = [] if ready or start is None else _signature(start, True)[1]
                    if not ready and start is not None:
                        first = _signature(start, True)[0]
                        build += [first] if first and not start.args.defaults else []
                    maker = None if ready else makers.get(owner.name)
                    build = [] if maker else build
                    feed = None if ready or maker or needs or isinstance(node, ast.AsyncFunctionDef) else _feed(owner, build, corpora, classes)
                    build = [] if feed else build
                    if build and all(_folder(one, root) for one in build):
                        feed = {"corpus": None, "uses": None, "setup": f"searcher = {owner.name}("
                                + ", ".join(f"{one}=ROOT / {json.dumps(_folder(one, root))}" for one in build) + ")\n"}
                        build = []
                    if any(getattr(base, "id", getattr(base, "attr", "")) in ("ABC", "Protocol") for base in owner.bases):
                        continue
                score = points + (3 if not needs else -2 * len(needs)) + (2 if not build else -2 * len(build))
                score -= 2 * name.startswith("_") + 3 * bool(node.decorator_list)
                score += any(re.search(r"rag|search|retriev", part.lower()) for part in place.parts)
                score += 2 * bool(called.get(node.name, set()) - {path}) + 2 * bool(ready or maker or feed)
                score += 4 * (node.name in tested and not name.startswith("_"))
                score -= 2 * (owner is not None and not ready and not maker and not feed)  # An index somebody has to fill first.
                # One part of a search, or a store of something else, rather than what answers people.
                score -= 2 * bool(re.search(r"bm25|tf_?idf|sparse|dense|colpali|cache|keyword|parquet", f"{owner.name if owner else name}".lower()))
                score -= 3 * (asked in ("text", "prompt"))
                score -= 6 * bool(ELSEWHERE.search(f"{path.stem} {owner.name if owner else ''} {name}"))
                score += "hybrid" in f"{place} {owner.name if owner else ''}".lower()
                module, base = _module(lives, root, imported, tops)
                found.append({
                    "score": score, "module": module, "base": base, "owner": owner.name if owner else None, "ready": ready,
                    "build": build, "name": hook or node.name, "asked": asked, "needs": needs, "limit": limit, "k": _default(node, limit),
                    "feed": feed and {**feed, "uses": feed["uses"] and (_module(feed["uses"][1], root, imported, tops)[0], feed["uses"][0])},
                    "maker": maker and (_module(maker[0], root, imported, tops)[0], maker[1]),
                    "fills": [part.name for part in owner.body if isinstance(part, ast.FunctionDef) and FILLS.match(part.name)][:4] if owner else [],
                    "seen": built_at.get(owner.name, [])[:3] if owner else [],
                    "wait": isinstance(node, ast.AsyncFunctionDef), "where": f"{place.as_posix()}:{node.lineno}",
                })
                if lives is not path:
                    owner = whole
    found.sort(key=lambda item: (-item["score"], item["where"]))
    return found if named else _one_of_each(found)


def _label(item: dict) -> str:
    return f"{item['module']}:{item['owner'] + '.' if item['owner'] else ''}{item['name']}"


# --- What a search returns --------------------------------------------------------------------------------------------


def _get(value: object, name: str) -> object:
    if isinstance(value, dict):
        return value.get(name)
    if isinstance(value, (str, int, float, list, tuple)) or value is None:
        return None
    found = getattr(value, name, None)
    return None if callable(found) else found


def _step(value: object, name: str) -> str:
    # A key can hold any text, also from a document, so it goes in as a quoted literal and never as code.
    return f"[{json.dumps(name) if isinstance(name, str) else repr(name)}]" if isinstance(value, dict) else f".{name}"


def _is_id(value: object) -> bool:
    return isinstance(value, (str, Path)) and bool(str(value).strip()) or type(value) is int


def read_ids(found: object, varied: int = 3, wanted: frozenset[str] | set[str] = frozenset(), text: bool = False) -> tuple[str, str, str] | None:
    """The code that turns this answer into IDs: the list, the ID of each hit, and what that ID is.

    wanted: the sources that the project's own questions expect. The part of the result that holds them is the one to read.
    text: name each hit by its first words, because its ids are new ones every time.
    """
    at, hits = "found", found
    if isinstance(hits, tuple) and len(hits) == 2 and isinstance(hits[0], list):
        at, hits = "found[0]", hits[0]
    if not isinstance(hits, (list, tuple)):
        if not isinstance(hits, (dict, str, bytes)) and hasattr(hits, "__iter__") and not hasattr(hits, "model_fields"):
            at, hits = "list(found)", list(hits)
        else:
            both = [(name, _get(hits, name)) for name in ("metadatas", "ids")]  # Chroma: one list per question.
            for name, value in both:
                if isinstance(value, list) and value and isinstance(value[0], list) and all(value[0]):
                    reading = read_ids(value[0], varied, wanted)
                    if reading and (name == "ids" or reading[2] != "id"):
                        return f'found["{name}"][0]', reading[1], "id" if name == "ids" else reading[2]
            inner = [(name, _get(hits, name)) for name in LISTS]
            name = next((name for name, value in inner if isinstance(value, (list, tuple)) and value), None)
            if name is None and isinstance(hits, dict):
                name = next((key for key, value in hits.items() if type(key) in (str, int) and isinstance(value, list) and value), None)
            if name is None:
                return None
            at, hits = "found" + _step(hits, name), _get(hits, name)
            if isinstance(hits[0], list):  # One list per question, as Chroma answers.
                at, hits = at + "[0]", hits[0]
    if not hits:
        return None
    hit, pick = "hit", list(hits)
    if isinstance(pick[0], (tuple, list)) and pick[0]:
        spot = next((i for i, part in enumerate(pick[0]) if not isinstance(part, float) and _reads(part)), None)
        if spot is None:
            return None
        hit, pick = f"hit[{spot}]", [part[spot] for part in pick]
    if all(isinstance(value, str) for value in pick):
        if max(map(len, pick)) > 200 or any("\n" in value for value in pick):
            return at, f'" ".join({hit}.split())[:80]', "the first words of each passage"
        return at, hit, "the text it returns"
    if all(type(value) is int for value in pick):
        return at, f"str({hit})", "a number"
    options: list = []
    for outer in () if text else ("", *INSIDE):
        inner = [_get(value, outer) if outer else value for value in pick]
        if any(value is None or isinstance(value, str) for value in inner):
            continue
        for deep in ("", "metadata") if outer in ("node", "document", "chunk") else ("",):
            last = [_get(value, deep) if deep else value for value in inner]
            for name in NAMES:
                values = [_get(value, name) for value in last]
                if all(map(_is_id, values)):
                    code = hit + (_step(pick[0], outer) if outer else "") + (_step(inner[0], deep) if deep else "")
                    code += _step(last[0], name)
                    rank = (NAMES.index(name), INSIDE.index(outer) if outer else -1)
                    alike = varied and len(set(map(str, values))) == 1 and len(values) >= varied
                    options.append(((not wanted & set(map(str, values)), alike), rank, code, values, name))
    if options:
        _, _, code, values, name = min(options, key=lambda option: option[:2])
        return at, code if isinstance(values[0], str) else f"str({code})", name
    texts = [name for name in ("page_content", "text", "content", "chunk_text", "body") if isinstance(_get(pick[0], name), str)]
    if texts:
        return at, f'" ".join({hit}{_step(pick[0], texts[0])}.split())[:80]', "the first words of each passage"
    return None


def _shape(value: object, deep: int = 3) -> str:
    """What a value is made of, without its contents."""
    if isinstance(value, dict):
        inner = ", ".join(f"{name}: {_shape(part, deep - 1)}" for name, part in list(value.items())[:8]) if deep else "..."
        return "{" + inner + "}"
    if isinstance(value, (list, tuple)):
        return f"{len(value)} x {_shape(value[0], deep - 1)}" if value and deep else "an empty list" if not value else "a list"
    names = [name for name in getattr(value, "__dict__", {}) if not name.startswith("_")][:8]
    return type(value).__name__ + (f"({', '.join(names)})" if names else "")


def _values(found: object, reading: tuple[str, str, str]) -> list:
    hits = eval(reading[0], {"found": found})  # noqa: S307  Code from read_ids above, never from a file.
    return [eval(reading[1], {"hit": hit}) for hit in hits]  # noqa: S307


_seen: list = []


def read_sources(found: object) -> list[str]:
    """The source of each result, for a search whose answers were not seen when the file was written."""
    lists = [value for value in found.values() if isinstance(value, list)] if isinstance(found, dict) else []
    if hasattr(found, "__len__") and not len(found) or lists and not any(lists):  # type: ignore[arg-type]
        return []
    reading = read_ids(found, varied=0)
    if reading is None:
        raise ValueError(f"I could not tell which part names the source. It returned {_shape(found)}. Say it on the last line of search.py")
    _seen.append(found)
    return list(dict.fromkeys(_values(found, reading)))


_accepted: list[int] = []


def at_most(most: int, ask):
    """Ask a search for this many results, or for the most that it accepts: some refuse to give more than they have documents."""
    most = min([most, *_accepted])
    try:
        return ask(most)
    except (Exception, SystemExit):
        found, low, high = None, 0, most
        while high - low > 1:
            middle = (low + high) // 2 if low else 1  # When one result fails too, the number is not the reason.
            try:
                found, low = ask(middle), middle
            except (Exception, SystemExit):
                high = middle
        if not low:
            raise
        _accepted[:] = [low]
        return found


def _reads(part: object) -> bool:
    return isinstance(part, (str, int, dict)) or hasattr(part, "__dict__") or hasattr(part, "__slots__")


# --- The files it writes ----------------------------------------------------------------------------------------------

ADAPTER = '''"""How memora-checks asks your search a question. Yours to edit: init never writes it again."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT{base}))
{extra}
{imports}

K = {k}  # how many results reach your model
{setup}

def search(question):
    """Return the source of each result, best first. Use names that survive a rebuild of the index."""
    found = {call}
    return {ids}
'''


def adapter(item: dict, root: Path, k: int, reading: tuple[str, str, str] | None, fill: bool = False) -> str:
    base = "".join(f" / {json.dumps(part)}" for part in item["base"].relative_to(root).parts)
    owner, name = item["owner"], item["name"]
    slots = lambda names: "".join(f", {need}=..." for need in names)  # noqa: E731
    setup = ""
    if item.get("method"):
        imports, target = f"from {item['module']} import {name}", f"{'searcher' if item['call'] else name}.{item['method']}"
        setup = f"searcher = {name}()\n" if item["call"] else ""
    elif owner is None:
        imports, target = f"from {item['module']} import {name} as your_search", "your_search"
    elif item["ready"]:
        imports, target = f"from {item['module']} import {item['ready']} as searcher", f"searcher.{name}"
    elif item["maker"]:
        imports, target = f"from {item['maker'][0]} import {item['maker'][1]}", f"searcher.{name}"
        setup = f"searcher = {item['maker'][1]}()\n"
    elif item["feed"]:
        feed = item["feed"]
        imports, target = f"from {item['module']} import {owner}", f"searcher.{name}"
        if feed["uses"]:
            imports += (f", {feed['uses'][1]}" if feed["uses"][0] == item["module"] else "\nfrom {} import {}".format(*feed["uses"])) * (feed["uses"][1] != owner)
        place, key = (feed["corpus"]["place"], feed["corpus"]["key"]) if feed["corpus"] else ("", "")
        reads = f"(ROOT / {json.dumps(place)}).read_text(encoding=\"utf8\")"
        lines = f"[json.loads(line) for line in {reads}.split('\\n') if line.strip()]"
        setup = feed["setup"] if not feed["corpus"] else ("# The documents of your own test set. Point this at your real ones when you want to check those.\nDOCUMENTS = "
                 + (lines if feed["corpus"]["lines"] else f"json.loads({reads})" + (f"[{json.dumps(key)}]" if key else "")) + f"\n{feed['setup']}")
    else:
        imports, target = f"from {item['module']} import {owner}", f"searcher.{name}"
        setup = f"searcher = {owner}({slots(item['build'])[2:]})\n"
        if fill:
            setup += f"...  # fill it here, for example searcher.{(item['fills'] or ['add'])[0]}(your documents)\n"
    limit = f", {item['limit']}=max(K, 10)" if item["limit"] else ""
    asked = f"{item['asked']}=" if item["asked"] else ""
    many = item["asked"] in MANY_ASKED  # One list of results for each question, and there is one question.
    call = f"{target}({asked}{'[question]' if many else 'question'}{limit}{slots(item['needs'])}){'[0]' * many}"
    extra = "import json\n" if item.get("feed") and item["feed"]["corpus"] else ""
    if item["wait"]:
        extra, call = "import asyncio\n", f"asyncio.run({call})"
    if item.get("refuses"):
        extra += "\nfrom memora_checks.start import at_most\n"
        call = f"at_most(max(K, 10), lambda most: {call.replace('=max(K, 10)', '=most')})  # fewer when your search refuses that many"
    if reading:
        at, hit, _ = reading
        ids = f"list(dict.fromkeys({hit} for hit in {at}))"
    else:
        extra += "\nfrom memora_checks.start import read_sources\n"
        ids = "read_sources(found)  # or say it yourself: [hit[\"source\"] for hit in found]"
    return ADAPTER.format(base=base, extra=extra, imports=imports, k=k, setup=setup, call=call, ids=ids)


def _unfinished(path: Path) -> list[int]:
    """Lines of the adapter where a value is still written as three dots."""
    tree = ast.parse(path.read_text(encoding="utf8"))
    return sorted({node.lineno for node in ast.walk(tree) if isinstance(node, ast.Constant) and node.value is Ellipsis})


def _load(folder: Path):
    path = folder / "search.py"
    if not path.exists():
        raise Stop(f"There is no {FOLDER}/search.py here. Run memora-checks init first, from the same folder.")
    dots = _unfinished(path)
    if dots:
        raise Stop(f"{FOLDER}/search.py still has ... on line {', '.join(map(str, dots))}. Put your own values there, "
                   "then run memora-checks init again.")
    spec = importlib.util.spec_from_file_location("memora_retrieval_check", path)
    module = importlib.util.module_from_spec(spec)
    guard.theirs = True
    try:
        spec.loader.exec_module(module)
    except (Exception, SystemExit) as error:
        raise Stop(_failure(f"{FOLDER}/search.py could not start", error)) from error
    finally:
        guard.theirs = False
    return module


def _failure(what: str, error: BaseException) -> str:
    frames = traceback.extract_tb(error.__traceback__)
    where = next((f" ({Path(f.filename).name}:{f.lineno})" for f in reversed(frames) if "site-packages" not in f.filename), "")
    lines = str(error).strip().splitlines() or [""]
    text = f"{what}: {type(error).__name__}: {_safe(lines[0])[:300]}{where}"
    if isinstance(error, ModuleNotFoundError) and error.name:
        text += ("\nInstall memora-checks in the same environment as your app, so it can import it: "
                 "pip install memora-checks, or uv run --with memora-checks memora-checks init")
    return text


def _name(source: str) -> str:
    """One line per source, and no signed links: they hold a key and change every time."""
    if re.match(r"https?://", source) and re.search(r"[?&][\w-]*(sig|signature|token|key|expires|credential)[\w-]*=", source, re.I):
        source = source.partition("?")[0]
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", source).split())


def _ask(module, question: str) -> list[str]:
    guard.theirs = True
    try:
        ids = module.search(question)
        ids = asyncio.run(ids) if inspect.isawaitable(ids) else ids
        # A path on this machine means nothing on another one.
        here = f"{getattr(module, 'ROOT', Path.cwd())}{os.sep}"
        ids = [_name(str(value).replace(here, "")) for value in ids]
    except (Exception, SystemExit) as error:
        raise Stop(_failure(f"Your search failed on {question!r}", error)) from error
    finally:
        guard.theirs = False
    if not all(ids):
        raise Stop(f"Your search returned a result with no name on {question!r}. See {FOLDER}/search.py.")
    return ids


def _headings(path: Path) -> tuple[str, list[str]]:
    try:
        text = path.read_text(encoding="utf8")
    except (OSError, ValueError):
        return "", []
    text = re.sub(r"^(```|~~~).*?^\1", "", text, flags=re.S | re.M)
    found = re.findall(r"^(#{1,4})\s+(.+?)\s*#*$", text, flags=re.M)
    clean = [(len(marks), re.sub(r"\[([^\]]*)\]\([^)]*\)|[`*_]|[\x00-\x1f\x7f-\x9f]|^[\W\d]+(?=\w)", r"\1", title).strip()) for marks, title in found]
    top = next((title for level, title in clean if level == 1), "")
    rest = [title for level, title in clean if title != top and len(title) > 5 and title.lower() not in PLAIN_HEADINGS]
    return top, rest


def _belongs(source: str, path: Path, root: Path, top: str) -> bool:
    """Whether an ID the search returned names this file, by its path, its name or its title."""
    source, place = source.replace("\\", "/").strip().lower(), path.relative_to(root).as_posix().lower()
    if top and source == top.lower():
        return True
    file = re.split(r"[#?|]|:+(?=[\w ]*$)", source)[0].strip()  # Without the part that says where in the file.
    if file.endswith(path.suffix.lower()):
        return file == place or file.endswith("/" + place) or place.endswith("/" + file) or file == path.name.lower()
    stem = place.removesuffix(path.suffix.lower())
    return len(file) > 3 and (file == stem or stem.endswith("/" + file))


def drafts_from_docs(root: Path, files: list[Path], ask, wanted: int) -> list[dict]:
    """Headings of your own documents as questions. Kept only where the search proves that it reads those files."""
    docs = []
    for path in files:
        parts = {part.lower() for part in path.relative_to(root).parts[:-1]}
        if path.suffix.lower() in (".md", ".mdx", ".markdown") and path.stem.upper() not in NOT_DOCS and not parts & (ASIDE | {".github", ".claude", ".cursor"}):
            top, rest = _headings(path)
            asks = [f"{top}: {title}" if top and len(title.split()) < 4 else title for title in rest] or ([top] if top else [])
            if asks:
                docs.append((path, top, asks))
    often = Counter(title for _, _, asks in docs for title in {ask.rpartition(": ")[2] for ask in asks})
    docs = [(path, top, [ask for ask in asks if often[ask.rpartition(": ")[2]] < 3]) for path, top, asks in docs]
    questions, known, tries = [], set(), 0
    for turn in range(4):
        for path, top, asks in docs:
            if turn >= len(asks) or len(questions) >= wanted or tries >= wanted * 2 or asks[turn] in known:
                continue
            tries += 1
            known.add(asks[turn])
            source = next((source for source in ask(asks[turn]) if _belongs(source, path, root, top)), None)
            if source is not None:
                place = path.relative_to(root).as_posix()
                questions.append({"question": asks[turn], "expected": [source], "draft": True, "from": f"a heading in {place}"})
            elif tries >= 12 and not questions:
                return []
    return questions


def _written(path: Path) -> list[list[dict]]:
    """Questions written inside a Python test: the cases of parametrize, a list that a loop takes apart, or a list of dicts."""
    tree = _parsed(path)
    found: list[list[dict]] = []
    if tree is None:
        return found

    def value_of(node: ast.AST | None) -> object:
        try:
            if isinstance(node, (ast.List, ast.Tuple)):  # pytest.param("a question", "a source", id="...") is a case too.
                return [ast.literal_eval(ast.Tuple(one.args, ast.Load())) if isinstance(one, ast.Call) and getattr(one.func, "attr", "") == "param"
                        else ast.literal_eval(one) for one in node.elts]
            return ast.literal_eval(node) if node is not None else None
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            return None

    nodes = list(ast.walk(tree))
    held = {node.targets[0].id: value_of(node.value) for node in nodes if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}

    def keep(names: list[str], cases: object) -> None:
        if isinstance(cases, dict):
            cases = list(cases.items())
        if len(names) > 1 and isinstance(cases, (list, tuple)) and cases and all(isinstance(one, (list, tuple)) and len(one) == len(names) for one in cases):
            found.append([dict(zip(names, one)) for one in cases])

    for node in nodes:
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "parametrize" and len(node.args) > 1:
            names = value_of(node.args[0])
            names = [name.strip() for name in names.split(",")] if isinstance(names, str) else names
            if isinstance(names, (list, tuple)) and all(isinstance(name, str) for name in names):
                keep(list(names), held.get(getattr(node.args[1], "id", "")) or value_of(node.args[1]))
        elif isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.target, ast.Tuple) and all(isinstance(one, ast.Name) for one in node.target.elts):
            over = node.iter.func.value if isinstance(node.iter, ast.Call) and getattr(node.iter.func, "attr", "") == "items" else node.iter
            keep([one.id for one in node.target.elts], held.get(getattr(over, "id", "")) or value_of(over))  # type: ignore[attr-defined]
    return found + [cases for cases in held.values() if isinstance(cases, list) and cases and all(isinstance(one, dict) for one in cases)]


def _tables(path: Path) -> list[tuple[str, list[dict], bool]]:
    """Every list of objects in a JSON or JSON Lines file: the key that holds it, its rows, and whether it is one object per line."""
    try:
        if path.stat().st_size > 5_000_000:
            return []
        text = path.read_text(encoding="utf8")
        if path.suffix == ".py":
            return [("", rows, False) for rows in _written(path)] if any(name in text for name in TYPED[:4]) else []
        if path.suffix == ".csv":
            rows = [{name: value for name, value in row.items() if name and value} for row in csv.DictReader(text.splitlines())]
            return [("", rows, False)] if rows else []
        try:
            whole, lines = json.loads(text), False
        except ValueError:
            whole, lines = [json.loads(line) for line in text.split("\n") if line.strip()], True
    except (ValueError, OSError, RecursionError, csv.Error):
        return []
    held = whole.items() if isinstance(whole, dict) else [("", whole)]
    return [(key, rows, lines) for key, rows in held if isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows)]


def _asked(row: dict) -> str | None:
    text = next((row[name] for name in TYPED if isinstance(row.get(name), str)), None)
    return " ".join(text.split()) if text and 5 < len(text) < 300 else None


def _gold(value: object) -> list[str] | None:
    """The sources that a label names. None when it is not a label that names sources."""
    many = list(value) if isinstance(value, dict) else value if isinstance(value, list) else [value]
    many = [next((one[key] for key in KEYS[2:4] + KEYS if one.get(key)), None) if isinstance(one, dict) else one for one in many]
    return list(dict.fromkeys(str(one) for one in many)) if all(map(_is_id, many)) and all(len(str(one)) < 200 for one in many) else None


def _corpus(place: str, key: str, rows: list[dict], lines: bool) -> dict | None:
    """The documents that a test set searches in, if that is what this list is."""
    common = set.intersection(*(set(row) for row in rows))
    name = next((one for one in KEYS if one in common and all(_is_id(row[one]) for row in rows) and len({str(row[one]) for row in rows}) == len(rows)), None)
    body = next((one for one in BODIES if one in common and one != name and all(isinstance(row[one], str) for row in rows)), None)
    if not name or not body or any(map(_asked, rows[:3])):
        return None
    return {"place": place, "key": key, "lines": lines, "id": name, "body": body, "fields": common, "all": set.union(*(set(row) for row in rows)),
            "ids": {str(row[name]) for row in rows}}


def own_questions(files: list[Path], root: Path) -> list[dict]:
    """The questions that the project already keeps for its own tests, the best set first.

    labeled: each one says which source it should find, or that it should find nothing. corpus: the documents they are
    about, when those are in the repository too: the list whose ids are the ones that the questions name.
    """
    sets, corpora = [], []
    for path in files:
        place = path.relative_to(root).as_posix()
        # What people really typed is not ours to copy.
        if path.suffix not in (".json", ".jsonl", ".csv", ".py") or path.name.startswith(("package", "tsconfig")) or LOGS.search(place):
            continue
        if path.suffix == ".py" and not (ASIDE & {part.lower() for part in path.relative_to(root).parts[:-1]} or re.match(r"test_|eval|bench|.*_test$", path.stem)):
            continue
        for key, rows, lines in _tables(path):
            corpus = _corpus(place, key, rows, lines) if path.suffix in (".json", ".jsonl") else None
            if corpus:
                corpora.append(corpus)
                continue
            asked = {text: row for row in reversed(rows) if (text := _asked(row))}
            if len(asked) < 3:
                continue
            asked = dict(reversed(asked.items()))
            made = bool(MADE.search(place))
            labels = [name for name in GOLD if any(row.get(name) for row in asked.values())]
            for name in labels:
                gold = {text: _gold(row[name]) for text, row in asked.items() if row.get(name) is not None}
                if None not in gold.values() and sum(map(bool, gold.values())) >= 3:
                    sets.append({"place": place, "rows": list(gold.items()), "labeled": True, "made": made, "corpus": None, "marks": {path.name}})
            sets.append({"place": place, "rows": [(text, []) for text in asked], "labeled": False, "made": made, "corpus": None, "marks": set()})
    for one in sets:
        names = {name for _, gold in one["rows"] for name in gold}
        near = sorted((corpus for corpus in corpora if one["labeled"] and len(names & corpus["ids"]) >= 0.9 * len(names)),
                      key=lambda corpus: (corpus["place"] != one["place"], Path(corpus["place"]).parent != Path(one["place"]).parent, len(corpus["ids"])))
        one["corpus"] = near[0] if near else None
    return sorted(sets, key=lambda one: (not one["labeled"], not one["corpus"], one["made"], one["corpus"]["place"] != one["place"] if one["corpus"] else True,
                                         -len(one["rows"]), one["place"].count("/")))


def _own_labels(labeled: list[dict], ask, most: int, k: int) -> list[dict]:
    """The questions of the project's own tests, with the sources they name. Only when the search names things the same way."""
    for one in labeled:
        tries = [(text, gold) for text, gold in one["rows"][:most] if gold][:8]
        if sum(bool(set(ask(text)[:k]) & set(gold)) for text, gold in tries) * 2 < len(tries):
            continue
        rows = one["rows"][:most]
        empty = sum(not gold for _, gold in rows)
        print(f"  your own questions: {len(rows)} from {one['place']}, with the sources they name" + (f". {empty} should find nothing" if empty else ""))
        if len(one["rows"]) > most:
            print(f"  that file has {len(one['rows'])}. For more of them: init --count {len(one['rows'])}")
        # A set that a program wrote is not something that a person checked.
        return [{"question": text, "expected": gold, **({} if gold else {"abstain": True}), **({"draft": True} if one["made"] else {}),
                 "from": one["place"]} for text, gold in rows]
    return []


def _documents(path: Path) -> list[str]:
    """The files of the project's own test set that search.py reads its documents from."""
    return re.findall(r"^DOCUMENTS = .*?\(ROOT / \"([^\"\\]+)\"\)\.read_text", path.read_text(encoding="utf8"), flags=re.M)


NOTE = ("Drafts by memora-checks init. Nobody has checked them. Read each one: is it something people ask, and is that the "
        "source it should find? Fix or delete it, then remove its \"draft\" line. A draft that loses its source is named "
        "and never fails the check. A checked question does fail it.")


def _write(path: Path, content: str, root: Path) -> bool:
    """Create a file. One that already exists is left as it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf8") as file:
            file.write(content)
    except FileExistsError:
        print(f"  kept    {path.relative_to(root).as_posix()} (already there)")
        return False
    print(f"  wrote   {path.relative_to(root).as_posix()}")
    return True


def _rows(module, questions: list[dict], known: dict[str, list[str]] | None = None) -> list[dict]:
    known = known or {}
    return [
        {"id": item["question"], "relevant": item["expected"], "retrieved": known.get(item["question"]) or _ask(module, item["question"]),
         **({"abstain": True} if item.get("abstain") else {}), **({"group": "draft"} if item.get("draft") else {})}
        for item in questions
    ]


def _lines(rows: list[dict]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def _fine(item: dict) -> bool:
    """A question with its sources, or one that should find nothing: "expected": [] and "abstain": true."""
    return isinstance(item["question"], str) and bool(item["question"]) and isinstance(item["expected"], list) and (
        bool(item["expected"]) != (item.get("abstain") is True))


def _watched(files: list[tuple[str, str]]) -> list[dict]:
    """The questions that somebody chose to watch for good, one in each file."""
    found = []
    for name, text in files:
        try:
            item = json.loads(text)
            if not _fine(item):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise Stop(f'{FOLDER}/{WATCHED}/{name} needs {{"question": "...", "expected": ["source"]}}. Correct it, or delete it to '
                       "stop watching that question.") from None
        why = item.get("watched") if isinstance(item.get("watched"), dict) else {}
        pull = why.get("pull") if type(why.get("pull")) is int and 0 < why["pull"] < 10**9 else 0
        found.append({"question": item["question"], "expected": item["expected"], **({"abstain": True} if item.get("abstain") else {}),
                      "watched": {"because": "fixed" if why.get("because") == "fixed" else "broke", "pull": pull}})
    return found


def _joined(items: list[dict], watched: list[dict]) -> list[dict]:
    """A question that is watched takes the place of its draft."""
    left = {item["question"]: item for item in watched}
    return [left.pop(item["question"], item) for item in items] + [*left.values()]


def _watched_files(folder: Path) -> list[Path]:
    return sorted(path for path in (folder / WATCHED).glob("*.json") if path.is_file())


def _questions(folder: Path) -> list[dict]:
    path = folder / "questions.json"
    try:
        items = json.loads(path.read_text(encoding="utf8"))["questions"]
        good = isinstance(items, list) and items and all(_fine(item) for item in items)
        if not good:
            raise ValueError
    except FileNotFoundError:
        raise Stop(f"There is no {FOLDER}/questions.json here. Run memora-checks init first, from the same folder.") from None
    except (ValueError, KeyError, TypeError):
        raise Stop(f'{FOLDER}/questions.json needs a list of {{"question": "...", "expected": ["source"]}}. For a question that '
                   'should find nothing: "expected": [], "abstain": true.') from None
    return _joined(items, _watched([(path.name, path.read_text(encoding="utf8")) for path in _watched_files(folder)]))


# --- The workflow -----------------------------------------------------------------------------------------------------


DEPENDS = ("uv.lock", "poetry.lock", "requirements.txt", "requirements/base.txt", "pyproject.toml", "setup.py")


def _home(root: Path) -> Path:
    """The part of the repository that the search belongs to, by what search.py imports. Its own file says what it needs."""
    try:
        code = (root / FOLDER / "search.py").read_text(encoding="utf8")
        tree = ast.parse(code)
    except (OSError, ValueError, SyntaxError):
        return root
    said = re.findall(r"^sys\.path\.insert\(0, str\(ROOT((?: / \"[^\"\\\n]+\")*)\)\)", code, flags=re.M)
    bases = [root.joinpath(*re.findall(r"\"([^\"]+)\"", one)) for one in reversed(said)] or [root]
    has = lambda folder: any((folder / name).is_file() for name in DEPENDS)  # noqa: E731
    for base in bases:
        for folder in (base, *base.parents):
            if has(folder):
                return folder
            if folder == root:
                break
    names = [step.module or "" if isinstance(step, ast.ImportFrom) else step.names[0].name for step in tree.body if isinstance(step, (ast.Import, ast.ImportFrom))]
    for base in bases:  # Nothing there: backend/shop/search.py may have a backend/requirements.txt.
        for name in names:
            place = base.joinpath(*name.split("."))
            for folder in place.parents if place.exists() or place.with_suffix(".py").exists() else ():
                if not folder.is_relative_to(root):
                    break
                if has(folder):
                    return folder
    return root


def _install(root: Path, top: Path, home: Path | None = None, own: str | None = None) -> tuple[str, str, str]:
    """The step that installs the app, how to run Python in it, and the file it was read from.

    home: the part of the repository where the search is, when it has its own dependency file. own: what the person said to install.
    """
    if own:
        return f"{own}\npip install memora-checks=={__version__}", "", ""
    here = home or root
    try:  # A search taken from a test may need what only the tests need.
        groups = " --all-groups" * ("\n# Taken from your own test:" in (root / FOLDER / "search.py").read_text(encoding="utf8"))
    except OSError:
        groups = ""
    below = here != root and here.is_relative_to(root)
    while True:
        up = "" if here == root else os.path.relpath(here, root).replace(os.sep, "/") + "/"
        at = f" --project {shlex.quote(up.rstrip('/'))}" if up and here.is_relative_to(root) else ""
        if (here / "uv.lock").exists():
            return f"pip install uv\nuv sync --frozen --all-extras{groups}{at}", f"uv run{at} --with memora-checks=={__version__} ", f"{up}uv.lock"
        if (here / "poetry.lock").exists():
            return f"pip install poetry\npoetry{at} install\npoetry{at} run pip install memora-checks=={__version__}", f"poetry{at} run ", f"{up}poetry.lock"
        for name in ("requirements.txt", "requirements/base.txt"):
            if (here / name).exists():
                return f"pip install -r {shlex.quote(up + name)} memora-checks=={__version__}", "", f"{up}{name}"
        if (here / "pyproject.toml").exists() or (here / "setup.py").exists():
            if below and here == home:  # A member of a uv workspace is locked by the file at the top of it.
                whole = next((folder for folder in here.parents if folder.is_relative_to(top) and (folder / "uv.lock").exists()), None)
                if whole and "[tool.uv.workspace]" in (whole / "pyproject.toml").read_text(encoding="utf8", errors="ignore"):
                    return (f"pip install uv\nuv sync --frozen --all-extras{groups}{at}", f"uv run{at} --with memora-checks=={__version__} ",
                            os.path.relpath(whole / "uv.lock", root).replace(os.sep, "/"))
            return (f"pip install -e {shlex.quote(up or '.')} memora-checks=={__version__}", "",
                    f"{up}{'pyproject.toml' if (here / 'pyproject.toml').exists() else 'setup.py'}")
        if here == top or here == here.parent:
            return f"pip install memora-checks=={__version__}", "", ""
        here = here.parent


PLAIN_VALUE = re.compile(r"true|false|yes|no|on|off|none|debug|info|warning|error|critical", re.I)
SIZES = re.compile(r"(^|_)(K|TOP_K|SIZE|LIMIT|TIMEOUT|COUNT|MAX|MIN|DIM|DIMS|DIMENSIONS?|WORKERS|THREADS|OVERLAP|BATCH|ENABLED|DISABLED|DEBUG|VERBOSE|LEVEL)(_|$)")


def _is_plain(name: str, value: str) -> bool:
    """A switch or a size, which is no secret: TELEMETRY_ENABLED=false."""
    if re.search(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH|PIN(_|$)", name):
        return False
    return bool(PLAIN_VALUE.fullmatch(value) or value in ("0", "1") or SIZES.search(name) and re.fullmatch(r"\d{1,6}(\.\d{1,4})?", value))


def _secrets(root: Path) -> list[str]:
    """Settings that the code this run loaded reads from the environment, and that are set here."""
    names = set()
    for module in list(sys.modules.values()):
        path = Path(getattr(module, "__file__", None) or "/")
        if path.suffix == ".py" and path.is_relative_to(root) and not SKIP - {FOLDER} & set(path.relative_to(root).parts):
            text = path.read_text(encoding="utf8", errors="ignore")
            names |= set(re.findall(r"""(?:environ(?:\.get)?|getenv)\s*[\[(]\s*["']([A-Z][A-Z0-9_]+)["']""", text))
    return sorted(name for name in names if os.environ.get(name) and not ORDINARY.fullmatch(name))


def _settings(root: Path) -> tuple[list[str], dict[str, str]]:
    """What that code reads from the environment: what has to be a secret, and the switches that can be written down."""
    names = _secrets(root)
    plain = {name: os.environ[name] for name in names if _is_plain(name, os.environ[name])}
    return [name for name in names if name not in plain], plain


_reached: set[str] = set()


def _watch() -> None:
    """Note the services on this machine that the search talks to. GitHub will not have them."""
    real = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and re.match(r"localhost|127\.|::1|0\.0\.0\.0", str(address[0])):
            name = f"port {address[1]} on this machine"
            try:
                real(self, address)
            except BlockingIOError:  # Connecting in the background, as asyncio does.
                _reached.add(name)
                raise
            _reached.add(name)
            return None
        return real(self, address)

    socket.socket.connect = connect  # type: ignore[method-assign]


def _only_here(secrets: list[str]) -> list[str]:
    local = [name for name in secrets if re.search(r"localhost|127\.0\.0\.1|host\.docker|0\.0\.0\.0", os.environ[name])]
    return [f"{name}, which points at this machine" for name in local] or sorted(_reached)


def _main_branch(top: Path) -> str:
    """The branch that changes are merged into, which is not always the one the person is on."""
    far = (_git(top, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "").strip().partition("/")[2]
    names = (_git(top, "branch", "--format=%(refname:short)") or "").split()
    return far or next((name for name in ("main", "master") if name in names), "") or (
        _git(top, "symbolic-ref", "--short", "HEAD") or "main").strip()


def poster(lang: str = "en", tests: list[str] | tuple = (), history: bool = False) -> str:
    """The workflow that writes the comment. It has the permission to write, so it never runs code of the pull request."""
    more = ("" if lang == "en" else f" --lang {lang}") + "".join(f" --tests {shlex.quote(path)}" for path in tests) + " --history" * history
    issues = "\n      issues: write  # to keep one issue with everything it has caught" * history
    return f"""# Written by memora-checks init. It writes the result of "Retrieval check" on the pull request, in one comment.
# It never downloads or runs the code of the pull request. It works for forks too, once it is on the default branch.
name: Memora comment

on:
  workflow_run:
    workflows: [Retrieval check]
    types: [completed]

permissions: {{}}

jobs:
  comment:
    if: github.event.workflow_run.event == 'pull_request'
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions:
      actions: read  # to read the result of the check
      pull-requests: write  # to write one comment and update it{issues}
    concurrency:
      group: memora-comment-${{{{ github.event.workflow_run.head_repository.id }}}}-${{{{ github.event.workflow_run.head_branch }}}}
    steps:
      - uses: actions/download-artifact@v8
        continue-on-error: true  # no result means that the check did not finish, and the comment says so
        with:
          name: memora-comment
          path: ${{{{ runner.temp }}}}/memora
          run-id: ${{{{ github.event.workflow_run.id }}}}
          github-token: ${{{{ github.token }}}}
      - run: pipx run --spec memora-checks=={__version__} memora-checks comment "$RUNNER_TEMP/memora/memora-comment.json"{more}
        env:
          GITHUB_TOKEN: ${{{{ github.token }}}}
"""


def workflow(root: Path, top: Path, build: str | None, secrets: list[str], pr_comment: bool = False, numbers: bool = False, both: bool = False,
             report_only: bool = False, tests: list[str] | tuple = (), plain: dict[str, str] | None = None, own: str | None = None) -> str:
    install, run, source = _install(root, top, _home(root), own)
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    folder = root.relative_to(top).as_posix()
    where = "" if folder == "." else f"\n    defaults:\n      run:\n        working-directory: {json.dumps(folder)}"
    env = "".join(f"\n      {name}: ${{{{ secrets.{name} }}}}" for name in secrets)
    env = f"\n    env:  # add each secret in Settings, Secrets and variables, Actions{env}" if env else "\n    env:" * bool(plain)
    env += "".join(f"\n      {name}: {json.dumps(value)}" for name, value in (plain or {}).items())
    steps = "\n".join(f"          {line}" for line in install.splitlines())
    if build and run and re.search(r"[&|;<>$`]", build):
        build = f"sh -c {shlex.quote(build)}"
    depth = "\n          fetch-depth: 2  # to have the target branch too" if pr_comment or both else ""
    save = ' --pr-comment "$RUNNER_TEMP/memora-comment.json"' + " --numbers" * numbers if pr_comment else ""
    keep = f"""
      - name: Keep the result for {POSTER.rpartition("/")[2]}
        if: ${{{{ !cancelled() && github.event_name == 'pull_request' }}}}
        uses: actions/upload-artifact@v7
        with:
          name: memora-comment
          path: ${{{{ runner.temp }}}}/memora-comment.json
          if-no-files-found: ignore
          overwrite: true
          retention-days: 5
""" if pr_comment else ""
    index = f"\n      - name: Build the index\n        run: |\n          {run}{build}" if build else ""
    first = ""
    if both:
        # The target branch in a folder of its own, with its own packages, asked the same questions in the same way.
        inside = f'"$RUNNER_TEMP/before/{folder}"' if folder != "." else '"$RUNNER_TEMP/before"'
        own = [] if run else ['python -m venv "$RUNNER_TEMP/venv"', '. "$RUNNER_TEMP/venv/bin/activate"']
        lines = ['git worktree add --quiet --detach "$RUNNER_TEMP/before" HEAD^1', f"mkdir -p {inside}", f"rm -rf {inside}/{FOLDER}",
                 f"cp -R {FOLDER} {inside}/",
                 *(line for path in map(shlex.quote, tests) for line in (
                     f"rm -rf {inside}/{path}", f'mkdir -p {inside}/"$(dirname {path})"', f'cp -R {path} {inside}/"$(dirname {path})"/')),
                 f"cd {inside}", *own, *install.splitlines(), *([run + build] if build else []),
                 f'{run}memora-checks run --record "$RUNNER_TEMP/before.jsonl"']
        first = "\n      - name: Ask the target branch the same questions\n        if: github.event_name == 'pull_request'\n        run: |" + "".join(
            f"\n          {line}" for line in lines)
        save += ' --against "$RUNNER_TEMP/before.jsonl"'
    save += " --report-only" * report_only + "".join(f" --tests {shlex.quote(path)}" for path in tests) * pr_comment
    when = "" if both else f"\n  push:\n    branches: [{json.dumps(_main_branch(top))}]"
    return f"""# Written by memora-checks init. It asks your questions on every change and names the ones that lost their source.
name: Retrieval check

on:
  pull_request:{when}

permissions:
  contents: read

jobs:
  retrieval:
    runs-on: ubuntu-latest
    timeout-minutes: 20{where}{env}
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false{depth}
      - uses: actions/setup-python@v6
        with:
          python-version: "{version}"
{first.lstrip(chr(10)) + chr(10) if first else ""}      - name: Install the app{f" from {source}" if source else ""}
        run: |
{steps}{index}
      - name: Name the questions that lost their source
        run: {run}memora-checks run --github-summary{save}{keep.rstrip()}
"""


def _copy(root: Path, top: Path, place: str) -> None:
    """Only the files that git keeps, and the ones that init wrote."""
    for path in _files(top, links=True) + [root / FOLDER / name for name in ("search.py", "questions.json", "baseline.jsonl")] + _watched_files(root / FOLDER):
        to = Path(place) / path.relative_to(top)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, to, follow_symlinks=False)


def _in_time(command: list[str] | str, seconds: float, **more) -> subprocess.CompletedProcess:
    """Run something and, when its time is over, stop it with everything that it started."""
    alone = {"start_new_session": True} if os.name != "nt" else {}
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf8",
                          errors="replace", **alone, **more) as going:
        try:
            said, _ = going.communicate(timeout=max(seconds, 1))
        except BaseException:
            if os.name != "nt":
                os.killpg(going.pid, signal.SIGKILL)
            going.kill()
            raise
    return subprocess.CompletedProcess(command, going.returncode, said, "")


def _rehearse(root: Path, top: Path, build: str | None, own: str | None, secrets: list[str], plain: dict[str, str], alone: bool,
              seconds: int = 900) -> tuple[str, str]:
    """Do what the workflow will do: a new environment, only its install step, only what git keeps, and none of this person's keys.

    Returns "works", "fails" when GitHub would fail too, or "unknown" when this could not find out, and why.
    """
    install, run, _ = _install(root, top, _home(root), own)
    ours = run if "--with memora-checks==" in run else ""
    # Our own package is copied in instead: it needs nothing else, so it does not change what is installed.
    lines = [re.sub(r"\s*memora-checks==\S+", "", line) for line in install.splitlines()]
    lines = [line for line in lines if not re.fullmatch(r"(poetry\b.* run )?pip install", line.strip())]
    run = re.sub(r"--with memora-checks==\S+ ", "", run)
    until = time.monotonic() + seconds
    with tempfile.TemporaryDirectory(prefix="memora-", ignore_cleanup_errors=True) as place:
        copy, home, new = Path(place) / "repo", Path(place) / "home", Path(place) / "venv"
        copy.mkdir()
        home.mkdir()
        _copy(root, top, str(copy))
        here = copy / root.relative_to(top)
        env = guard.clean(str(home))
        for name in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "CONDA_PREFIX"):
            env.pop(name, None)
        caches = os.environ.get("XDG_CACHE_HOME") or Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache")
        env |= guard.way_out()
        env |= {"TMPDIR": place, "PIP_CACHE_DIR": f"{caches}/pip", "UV_CACHE_DIR": f"{caches}/uv", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1",
                "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -F none -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityFile=none",
                "POETRY_VIRTUALENVS_IN_PROJECT": "true", "POETRY_VIRTUALENVS_CREATE": "true"}
        try:
            for step in (["init", "-q"], ["add", "-A"], ["-c", "user.name=memora", "-c", "user.email=memora@localhost", "commit", "-qm", "x", "--no-verify"]):
                _in_time(["git", *step], 120, cwd=copy, env=env)  # Some projects read their version from git.
            made = _in_time([sys.executable, "-m", "venv", *([] if lines else ["--without-pip"]), str(new)], 120, env=env)
            if made.returncode:
                return "unknown", "this Python could not make a new environment: " + (_safe(made.stdout.strip().splitlines()[-1]) if made.stdout.strip() else "")
            bins = new / ("Scripts" if os.name == "nt" else "bin")
            env["PATH"] = f"{bins}{os.pathsep}{env.get('PATH', '')}"
            shell = lambda code: {"args": code, "shell": True} if os.name == "nt" else {"args": ["sh", "-ec", code]}  # noqa: E731
            if lines:
                done = _in_time(shell(" && ".join(lines) if os.name == "nt" else "\n".join(lines))["args"], until - time.monotonic(), cwd=here, env=env, shell=os.name == "nt")
                if done.returncode:
                    return "unknown", "the install step did not finish here: " + (_why(done.stdout) or f"exit code {done.returncode}")
            asked = _in_time(shell(f"{run}python -c \"import sys, sysconfig; print(sys.executable); print(sysconfig.get_path('purelib'))\"")["args"],
                             until - time.monotonic(), cwd=here, env=env, shell=os.name == "nt")
            if asked.returncode or len(asked.stdout.split("\n")) < 3:
                return "unknown", "the new environment did not answer: " + _safe(asked.stdout.strip()[-200:])
            python, packages = asked.stdout.strip().splitlines()[-2:]
            shutil.copytree(Path(__file__).parent, Path(packages) / "memora_checks", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
            env |= plain | ({"MEMORA_OFFLINE": "1"} if guard.on() else {}) | {"MEMORA_STRICT": "1", "CI": "true"}
            if build:
                done = _in_time(shell(f"{run}{build}")["args"], until - time.monotonic(), cwd=here, env=env, shell=os.name == "nt")
                if done.returncode:
                    last = _safe((done.stdout.strip().splitlines() or [str(done.returncode)])[-1])[:300]
                    return ("unknown" if secrets else "fails"), f"{build!r} failed there: {last}" + _without(secrets)
            done = _in_time([python, "-c", "import sys; from memora_checks.__main__ import main; sys.exit(main(['run']))"], until - time.monotonic(), cwd=here, env=env)
            late = _too_new(_in_time(shell(f"{ours}python -V")["args"], until - time.monotonic(), cwd=here, env=env, shell=os.name == "nt").stdout) if ours else ""
        except subprocess.TimeoutExpired:
            return "unknown", f"it took more than {seconds // 60} minutes"
        except OSError as error:
            return "unknown", _safe(error)
    if not done.returncode or done.returncode == 1 and alone:  # Without saved results, both versions are asked there.
        return ("fails", late) if late else ("works", "")
    said = [line for line in done.stdout.strip().splitlines() if line.strip()]
    if done.returncode == 1:
        return "fails", "\n".join(["with the versions that this step installs today, your search answers something else:", *map(_safe, said[:4])])
    text = _safe(next((line for line in said if re.search(r"Error|failed|could not", line)), said[-1] if said else f"exit code {done.returncode}"))
    if "No module named" in text:  # A key would not change this one.
        return "fails", text
    return ("unknown" if secrets else "fails"), text + _without(secrets)


def _too_new(said: str) -> str:
    """Some projects let uv install only what has been out for some days. That holds for memora-checks too, and only uv says so."""
    found = re.search(r"`memora-checks` was filtered by `exclude-newer` to only include packages uploaded before (\d{4}-\d\d-\d\d)", said)
    out = re.search(r"was published at (\d{4}-\d\d-\d\d)", said)
    return found and (f"uv only installs there what came out before {found[1]}, by the exclude-newer rule of your project, "
                      f"and memora-checks {__version__} is " + (f"from {out[1]}" if out else "newer")) or ""


def _why(said: str) -> str:
    """The line of an installer that says what it could not get, before the one that says that it failed."""
    lines = [line.strip(" │├└╰─▶×|") for line in said.splitlines() if line.strip(" │├└╰─▶×|")]
    for wanted in (r"failed to fetch|could not find a version|no matching distribution|requires a different python|attempts to connect", r"error|not found|failed", ""):
        for line in lines if wanted else lines[-1:]:
            if re.search(wanted, line, re.I):
                return _safe(line)[:240]
    return ""


def _without(secrets: list[str]) -> str:
    return f"\nI did not use your {', '.join(secrets)} there, and that may be why" if secrets else ""


def _extra(home: Path, said: str) -> str:
    """The extra of the project that has the package that was missing, when it says so in pyproject.toml or setup.py."""
    missing = re.search(r"No module named '([\w.]+)'", said)
    if not missing:
        return ""
    name = re.sub(r"[-_.]", "", missing[1].partition(".")[0]).lower()
    text = "".join((home / file).read_text(encoding="utf8", errors="ignore") for file in ("pyproject.toml", "setup.py") if (home / file).is_file())
    for extra, inside in re.findall(r"^\s*[\"']([\w-]+)[\"']\s*:\s*\[(.*?)\]", text, flags=re.S | re.M):  # extras_require in setup.py
        if name in re.sub(r"[-_.]", "", inside).lower():
            return extra
    for block in re.findall(r"^\[project\.optional-dependencies\]\n(.*?)(?=^\[|\Z)", text, flags=re.S | re.M):
        for extra, inside in re.findall(r"^([\w.-]+)\s*=\s*\[(.*?)\]", block, flags=re.S | re.M):
            if name in re.sub(r"[-_.]", "", inside).lower():
                return extra
    return ""


def _clean_copy(root: Path, top: Path, build: str | None, secrets: list[str]) -> str | None:
    """Run the check where only the files that git keeps exist, with the packages of this machine. Returns what went wrong."""
    with tempfile.TemporaryDirectory(prefix="memora-") as place:
        _copy(root, top, place)
        here = Path(place) / root.relative_to(top)
        if build:
            env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
            done = subprocess.run(build, shell=True, cwd=here, env=env, capture_output=True, text=True, encoding="utf8")
            if done.returncode:
                said = (done.stderr or done.stdout).strip().splitlines()
                return f"{build!r} failed there: {_safe(said[-1]) if said else done.returncode}"
        done = subprocess.run([sys.executable, "-m", "memora_checks", "run"], cwd=here, capture_output=True, text=True,
                              encoding="utf8", env={**os.environ, "MEMORA_STRICT": "1", **({"MEMORA_OFFLINE": "1"} if guard.on() else {})})
        if done.returncode:
            said = (done.stdout if done.returncode == 1 and done.stdout else done.stderr).strip().splitlines()
            return "\n".join(map(_safe, said[:4])) if said else f"exit code {done.returncode}"
    return None


# --- Commands ---------------------------------------------------------------------------------------------------------


def _line(root: Path, place: str) -> str:
    name, _, number = place.rpartition(":")
    return _safe((root / name).read_text(encoding="utf8").splitlines()[int(number) - 1].strip())[:160]


def _show(root: Path, item: dict) -> None:
    if item["seen"]:
        print(f"Your app builds {item['owner']} here:")
        for place in item["seen"]:
            print(f"  {place}   {_line(root, place)}")


def _calls(root: Path, files: list[Path]) -> list[str]:
    """Places that search through a framework inside other code, to point at when there is no function to call."""
    places = []
    for path in files:
        if path.suffix == ".py" and not NOT_THE_APP & {part.lower() for part in path.relative_to(root).parts[:-1]}:
            for number, line in enumerate(path.read_text(encoding="utf8", errors="ignore").splitlines(), 1):
                if re.search(r"\.(similarity_search\w*|as_retriever|as_query_engine|get_relevant_documents|query_points)\(", line):
                    places.append(f"{path.relative_to(root).as_posix()}:{number}   {_safe(line.strip())[:100]}")
    return places


def _can_prompt() -> bool:
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    # On Windows even NUL reports isatty(). Check the input handle, not stdout.
    import ctypes
    import msvcrt

    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_ulong())))


def _is_called(item: dict, wanted: str) -> bool:
    return wanted in (_label(item), item["name"], _label(item).partition(":")[2], item["where"])


def _outside(item: dict, root: Path, files: list[Path]) -> list[str]:
    """Why running this search could cost money or change something, read from its code and from all that it imports.

    Empty only when every import is known and none reaches the network, another program or a database, and nothing writes.
    """
    names: dict[str, set[Path]] = {}
    for path in files:
        if path.suffix == ".py":
            parts = path.relative_to(root).with_suffix("").parts
            parts = parts[:-1] if parts[-1] == "__init__" else parts
            for at in range(len(parts)):
                names.setdefault(".".join(parts[at:]), set()).add(path)
    folders = {part for path in files if path.suffix == ".py" for part in path.relative_to(root).parts[:-1]}
    first = [item["module"], *([item["maker"][0]] if item["maker"] else []), *([item["feed"]["uses"][0]] if item["feed"] and item["feed"]["uses"] else [])]
    todo, seen, why = [root / item["where"].rpartition(":")[0], *(path for name in first for path in names.get(name, ()))], set(), []
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        tree, place = _parsed(path), path.relative_to(root).as_posix()
        if tree is None:
            why.append(f"{place} could not be read")
            continue
        for node in ast.walk(tree):
            wanted, setting = [], None
            if isinstance(node, ast.Import):
                wanted = ["os.*" if name.name == "os" and name.asname else name.name for name in node.names]
            elif isinstance(node, ast.ImportFrom):
                near = path.relative_to(root).parts[:-1]
                base = ".".join([*(near[: len(near) - node.level + 1] if node.level else ()), *([node.module] if node.module else [])])
                wanted = [f"{base}.{name.name}" if base else name.name for name in node.names]
            elif isinstance(node, ast.Call):
                name, of = getattr(node.func, "attr", ""), getattr(getattr(node.func, "value", None), "id", "")
                plain = getattr(node.func, "id", "")
                modes = [arg for arg in [*node.args, *(word.value for word in node.keywords if word.arg == "mode")]]
                writes = bool({name, plain} & {"open", "fdopen"}) and any(isinstance(arg, ast.Constant) and re.fullmatch(r"[rwaxbt+]{1,3}", str(arg.value))
                                                         and set("wax+") & set(str(arg.value)) for arg in modes)
                flags = of == "os" and name == "open"  # os.open says how with flags, and this one only reads.
                writes = writes or flags and bool(re.search(r"O_(WRONLY|RDWR|CREAT|APPEND|TRUNC)", ast.unparse(tree)))
                if writes or name in ACTS or plain in ACTS | {"exec", "eval", "compile", "__import__"} or of == "os" and name not in READS and not flags:
                    why.append(f"{place}:{node.lineno} calls {name or plain}")
                if name in ("getenv", "get") and node.args and "environ" in ast.unparse(node.func) + "environ" * (name == "getenv"):
                    setting = node.args[0]
            elif isinstance(node, ast.Subscript) and ast.unparse(node.value).endswith("environ"):
                setting = node.slice
            if setting is not None and KEYED.search(str(getattr(setting, "value", "KEY"))):
                why.append(f"{place}:{node.lineno} reads the setting {getattr(setting, 'value', '')}".rstrip())
            for name in wanted:
                parts = name.split(".")
                ours = [path for at in range(1, len(parts) + 1) for path in names.get(".".join(parts[:at]), ())]
                todo += ours
                top = parts[0]
                if name != "urllib.parse" and not name.startswith("urllib.parse.") and top not in LOCAL and (
                        top in REACHES or top not in sys.stdlib_module_names and not ours and top not in folders):
                    why.append(f"{place} uses {top}")
                elif top == "os" and len(parts) > 1 and parts[1] not in READS | {"path", "environ", "PathLike", "sep", "linesep"}:
                    why.append(f"{place} uses {name}")
    return list(dict.fromkeys(why))


def _again(argv: list[str], search: str) -> str:
    """The same command with the answer in it, so that nothing that was typed is lost."""
    return shlex.join(["memora-checks", "init", "--search", search, *argv])


def _choose(found: list[dict], wanted: str | None, calls: list[str], most: int, outside=lambda item: ["it was not read"], argv: list[str] | tuple = (),
            tried: bool = False) -> dict:
    nothing = "None of these has been run yet." if tried else "Nothing has been run yet."
    if wanted:
        exact = [item for item in found if _is_called(item, wanted)]
        if exact:
            return exact[0]
        known = "\n".join(f"  {_label(item)}   {item['where']}" for item in found[:8])
        raise Stop(f"No function that takes a question matches --search {wanted}." + (f" These do:\n{known}" if known else ""))
    good = [item for item in found if item["score"] > 0]
    if not good:
        places = "".join(f"\n  {place}" for place in calls[:4])
        raise Stop("I did not find a function that takes a question and returns results.\n"
                   + (f"Your app searches here, inside other code:{places}\n" if places else "") + "Write one, for example search(question), and run memora-checks init --search module:function.\n"
                   "Nothing was written.")
    place = good[0]["where"].rpartition(":")[0]  # A private helper next to the search is a part of it, not another one.
    if all(item["name"].startswith("_") and item["where"].rpartition(":")[0] == place for item in good[1:]):
        only = _label(good[0])
        print(f"One function looks like your search: {only}   {good[0]['where']}")
        why = outside(good[0])
        if not why and good[0]["score"] >= CLEAR:
            print(f"It only reads files, and so does all that it imports: no network, no model, nothing that is billed. I will call it up to {most} times.\n"
                  "If it is not the one that answers your users, delete what I write and run memora-checks init --search module:function")
            return good[0]
        print(f"{nothing} I will call it up to {most} times. If it uses a paid model, each call is billed."
              + f"\nI ask first because {'; '.join(map(_safe, why[:3]))}." * bool(why))
        if not _can_prompt():
            raise Stop(f"If it answers your users, this runs it: {_again(list(argv), only)}")
    else:
        print("Functions that look like your search:")
        for number, item in enumerate(good[:5], 1):
            print(f"  {number}. {_label(item)}   {item['where']}")
        print(f"{nothing} I will call the one you choose up to {most} times. If it uses a paid model, each call is billed.")
        if not _can_prompt():
            raise Stop(f"Say which one answers your users: {_again(list(argv), _label(good[0]))}")
    answer = input("Which one answers your users? A number, Enter for 1, or n to stop: ").strip() or "1"
    if not answer.isdecimal() or not 1 <= int(answer) <= len(good[:5]):
        raise Stop("Nothing was written.")
    return good[int(answer) - 1]


def _alone(found: list[dict], outside) -> bool:
    """Whether init goes on with the only search there is, because it only reads files and needs nothing from the person."""
    good = [item for item in found if item["score"] > 0]
    if not good or good[0]["needs"] or good[0]["build"] or good[0]["score"] < CLEAR:
        return False
    if good[0]["owner"] and not (good[0]["ready"] or good[0]["maker"] or good[0]["feed"]):  # Somebody has to fill it first.
        return False
    place = good[0]["where"].rpartition(":")[0]
    return all(item["name"].startswith("_") and item["where"].rpartition(":")[0] == place for item in good[1:]) and not outside(good[0])


def _try(root: Path, code: str, asks: list[str], read: str) -> dict:
    """What a search of the project's own tests finds, in a process of its own: no network, no keys, no other program, no writes."""
    guard.trials += 1
    begin = "import sys; sys.path[:] = [path for path in sys.path if path]; from memora_checks.guard import main; sys.exit(main())"
    with tempfile.TemporaryDirectory(prefix="memora-", ignore_cleanup_errors=True) as home:
        told = json.dumps({"root": str(root), "code": code, "asks": asks, "seconds": 45, "read": read})
        try:
            done = subprocess.run([sys.executable, "-c", begin], input=told, cwd=root, capture_output=True, text=True, encoding="utf8", timeout=90,
                                  env={**guard.clean(home), "TMPDIR": home, "TEMP": home, "TMP": home})
            return json.loads(done.stdout)
        except subprocess.TimeoutExpired:
            return {"answers": {}, "error": "it took more than 90 seconds", "tried": []}
        except ValueError:
            return {"answers": {}, "error": (done.stderr.strip().splitlines() or ["it stopped without saying why"])[-1], "tried": []}


def _proved(recipe: dict, root: Path, k: int | None, read: str = "ids") -> tuple[dict | None, dict]:
    """The questions of a recipe that hold when they are asked: each asserted source is where the test says that it is."""
    labels = {ask["question"]: ask["label"] for ask in recipe["asks"]}
    pool = {text: gold for text, gold in recipe["pool"].items() if text not in labels} if recipe["way"] else {}
    code, asks = borrow.write(recipe, root), [*labels, *list(pool)[:OWN]]
    said = _try(root, code, asks, "" if recipe["way"] else read)
    if said["answers"] and all(names is None for names in said["answers"].values()):
        recipe["as_asked"] = True  # A search can refuse to give more results than the few documents of a test.
        if borrow.write(recipe, root) != code:
            said = _try(root, borrow.write(recipe, root), asks, "" if recipe["way"] else read)
    answers, depth, items = said["answers"], k or recipe["k"] or 5, []
    for text, names in answers.items():
        label, top = labels.get(text), (names or [])[:depth]
        source = borrow.source(top, *pool[text]) if text in pool else borrow.source(top, label["expected"], label["holds"]) if label else None
        ask = next((ask for ask in recipe["asks"] if ask["question"] == text), recipe["asks"][0])
        if source:
            items.append({"question": text, "expected": [source], "from": "your tests expect this source" + (f": {ask['from']}" if text in labels else "")})
        elif text in labels and not label and top:
            items.append({"question": text, "expected": top[:1], "draft": True, "from": f"{ask['from']} asks it; the source is what your search finds first today"})
    named = {name for names in answers.values() for name in names or []}
    # One source for everything can't be lost: with one document, or when all results have the same name.
    if not items or len(named) < 2 and (len(answers) > 1 or not recipe["labeled"]) or recipe["labeled"] and not any(not item.get("draft") for item in items):
        said["error"] = said["error"] or "it did not find what the test says"
        return None, said
    return {"items": sorted(items, key=lambda item: bool(item.get("draft"))), "reading": said["reading"]}, said


def _borrow(root: Path, files: list[Path], found: list[dict], k: int | None, wanted: dict | None = None, most: int = 12) -> dict | None:
    """The first search of the project's own tests that answers here at no cost, with the questions that those tests ask it."""
    good = [wanted] if wanted else [item for item in found if item["score"] > 0]
    recipes = []
    for one in borrow.recipes(root, files, {item["name"] for item in good}):
        # Only a search that the project's own code has: a test asks many other things something too.
        code = "\n".join([one["by"], *one["setup"], *one["imports"]])
        mine = [item for item in good if _plain_name(item["name"]) == _plain_name(one["method"]) and (
            item["owner"] and re.search(rf"\b{re.escape(item['owner'])}\b", code) or re.search(rf"^(from|import) {re.escape(item['module'])}\b", code, re.M))]
        if mine:
            recipes.append({**one, "score": max(item["score"] for item in mine), "mine": [_label(item) for item in mine]})
    recipes.sort(key=lambda one: (one["pretends"], one["service"], not one["labeled"], "integration" in one["from"], -one["score"]))
    ready, failed = [one for one in recipes if not one["absent"]], Counter()
    if ready:
        print("Reading your own tests: " + (f"{len(ready)} of them ask" if len(ready) > 1 else "one of them asks") + " a search something. I try that first, "
              "with no network, no keys, no other program and nothing written.", flush=True)
    notes, until = [], time.monotonic() + 120
    for recipe in ready:
        if most <= 0 or time.monotonic() > until:
            break
        if failed[recipe["bases"][0]] > 1:  # What stops one test of a folder stops the ones next to it.
            continue
        most -= 1
        proof, said = _proved(recipe, root, k)
        for read in ("ids", "text") if said["answers"] and not recipe["way"] else ():
            # Asked again in a new process: a name that changes every time is no name.
            proof, said = _proved(recipe, root, k, read) if read == "text" else (proof, said)
            if not proof:
                continue
            first = proof["items"][0]
            again = _try(root, borrow.write(recipe, root, k), [first["question"]], read)
            if (again["answers"].get(first["question"]) or [])[:1] == first["expected"]:
                break
            said["error"], proof = "its results have other names every time", None
        if proof:
            return {"recipe": recipe, "tried": said["tried"], **proof}
        failed[recipe["bases"][0]] += 0 if said["answers"] else 2 if said["tried"] else 1
        notes.append(f"{recipe['from']}: {_safe(said['error']).splitlines()[0][:160]}")
    for note in notes[:3]:
        print(f"  not {note}")
    if not ready and recipes and recipes[0]["absent"]:
        print(f"Your own test {recipes[0]['from']} asks a search something, but this Python does not have {', '.join(recipes[0]['absent'][:4])}.\n"
              "  With what your tests need installed here, I can start from it.")
    return None


def _probe(item: dict, root: Path, k: int, asks: list[str], wanted: set[str]) -> tuple[str, str, str] | None:
    """Call the search with a few questions until one answer shows where the source is."""
    code = adapter({**item, "refuses": bool(item["limit"])}, root, k, ("found", "hit", ""))  # Nobody knows yet whether it refuses.
    code = re.sub(r"return list\(dict.*", "return found", code)
    place: dict = {"__file__": str(root / FOLDER / "search.py"), "__name__": "memora_retrieval_check"}
    try:
        exec(compile(code, str(root / FOLDER / "search.py"), "exec"), place)
    except (Exception, SystemExit) as error:
        raise Stop(_failure(f"{_label(item)} could not be loaded", error)) from error
    last = best = None
    _accepted.clear()
    for question in asks:
        try:
            last = place["search"](question)
        except (Exception, SystemExit) as error:
            raise Stop(_failure(f"{_label(item)} failed on {question!r}", error)) from error
        if _accepted and not item.get("refuses"):
            item["refuses"] = True
            print(f"  asked for more than {_accepted[0]} results, it fails, so I ask for the most that it accepts")
        reading = read_ids(last, wanted=wanted)
        if reading and not wanted & {str(value) for value in _values(last, reading)}:
            best = best or reading  # It names something, but not what the project's own questions expect.
        elif reading:
            return reading
    if best:
        return best
    if hasattr(last, "__len__") and not len(last):
        raise Stop(f"{_label(item)} found nothing for {len(asks)} question{'s' * (len(asks) != 1)}. Is your index built? Try a question you know "
                   "it answers: memora-checks init --ask \"...\"\nNothing was written.")
    print(f"It returned {_shape(last)}, and I could not tell where the source is.")
    return None


def init(args: argparse.Namespace) -> int:
    root = Path.cwd()
    top = Path((_git(root, "rev-parse", "--show-toplevel") or str(root)).strip())
    folder = root / FOLDER
    files = _files(root)
    asks = list(args.ask or [])
    if args.questions:
        asks += [line.strip() for line in Path(args.questions).read_text(encoding="utf8").splitlines() if line.strip()]
    sets = own_questions(files, root)
    labeled, other = [one for one in sets if one["labeled"]][:5], next((one for one in sets if not one["labeled"]), None)
    count, most = args.count or 12, args.count or OWN
    own_test, on_github = None, bool(os.environ.get("GITHUB_ACTIONS"))
    if not (folder / "search.py").exists():
        found, item = find_searches(root, files, sets=sets), None
        if args.search and not any(_is_called(item, args.search) for item in found):
            found = find_searches(root, files, re.split(r"[:.]", args.search)[-1], sets) or found
        if args.search:
            item = next((one for one in found if _is_called(one, args.search)), None)
        if item and (item["build"] or item["needs"] or item["owner"] and not (item["ready"] or item["maker"] or item["feed"])):
            own_test = _borrow(root, files, found, args.k, item)  # Their tests know how to build it.
        elif not args.search and not _alone(found, lambda one: _outside(one, root, files)):
            own_test = _borrow(root, files, found, args.k)
    if own_test:
        recipe, reading = own_test["recipe"], own_test["reading"]
        print(f"\nStarting from your own test {recipe['from']} ({recipe['test']}). It asks: {recipe['call']}")
        for what in own_test["tried"][:3]:
            print(f"  I did not let it {_safe(what)}, and it answered all the same")
        others = [_label(one) for one in found if one["score"] > 0 and _label(one) not in recipe["mine"]][:4]
        print(f"  It searches the documents of that test. To check your real ones, put them in {FOLDER}/search.py."
              + (f"\n  To check another function: delete {FOLDER}/ and run memora-checks init --search {others[0]}"
                 + (f"\n  These look like a search too: {', '.join(others[1:])}" if others[1:] else "") if others and not args.search else ""))
        guard.start()  # Nobody has said yet that this may cost something or change something.
        _write(folder / "search.py", borrow.write(recipe, root, args.k, reading), root)
    elif not (folder / "search.py").exists():
        item = _choose(found, args.search, _calls(root, files), 20 + 5 * max([count, *(min(most, len(one["rows"])) for one in labeled[:1])]),
                       lambda one: _outside(one, root, files), args.typed, bool(guard.trials))
        k = args.k or item.get("k") or 5
        if item["needs"] or item["build"]:
            missing = [*item["build"], *item["needs"]]
            _write(folder / "search.py", adapter(item, root, k, None), root)
            print(f"\nOne step is yours: {_label(item)} also needs {', '.join(missing)}.\nOpen {FOLDER}/search.py, replace each "
                  "... with what your app uses, and run memora-checks init again.")
            _show(root, item)
            return 1
        print(f"\nRunning your own code: {_label(item)}, with a few questions.")
        sys.path.insert(0, str(root))
        heads = [title for path in files if path.suffix.lower() in (".md", ".mdx") for top, rest in [_headings(path)] for title in (rest[:1] or [top]) if title]
        try:
            reading = _probe(item, root, k, [
                *asks, *(text for one in labeled[:3] for text, gold in one["rows"][:4] if gold), *(text for text, _ in (other or {"rows": []})["rows"][:3]),
                *heads[:6], "How do I get started?"], {name for one in labeled for _, gold in one["rows"] for name in gold})
        except Stop as stop:
            if item["owner"] and not item["ready"] and not item["maker"]:
                print(f"  {str(stop).splitlines()[0]}")
                _write(folder / "search.py", adapter(item, root, k, None, fill=True), root)
                print(f"\nOne step is yours: build {item['owner']} the way your app does, with its settings and its documents.\n"
                      f"Open {FOLDER}/search.py, do it where it says ..., and run memora-checks init again.")
                _show(root, item)
                return 1
            raise Stop(f"{stop}\nTo use another function: memora-checks init --search module:function") from None
        _write(folder / "search.py", adapter(item, root, k, reading), root)
        if reading is None:
            print(f"\nOne step is yours: on the last line of {FOLDER}/search.py, say which part of each result names its "
                  "source. Then run memora-checks init again.")
            return 1
        print(f"  each result is named by {reading[2]}")
        if reading[2] in ("id", "_id", "chunk_id", "a number"):
            print("  if a rebuild of your index gives new ids, name the file or the title instead, in search.py")
        if "first words" in reading[2]:
            print("  your search does not say where a passage comes from, so a new chunk size will look like a loss,\n"
                  "  and those first words of your documents are saved in baseline.jsonl")
    elif args.search:
        raise Stop(f"{FOLDER}/search.py is already there, so --search was not used. Delete that file to choose another function.")
    else:
        print(f"Running your own code through {FOLDER}/search.py, which is already there.")
    sys.path.insert(0, str(root))
    _watch()
    module = _load(folder)
    seen: dict[str, list[str]] = {}
    if not (folder / "questions.json").exists():

        def ask(question: str) -> list[str]:
            if question not in seen:
                seen[question] = _ask(module, question)
            return seen[question]

        said = [(question, "you typed it") for question in asks]
        borrowed = own_test["items"][:most] if own_test else []
        own = borrowed or None if said or borrowed else _own_labels(labeled, ask, most, module.K)
        docs = own if own else [] if said else drafts_from_docs(root, files, ask, count)
        if not said and not borrowed and other and len(docs) < 3:
            said = [(text, f"a question in {other['place']}") for text, _ in other["rows"][:count]]
        if not said and not borrowed and len(docs) < 3 and _can_prompt():
            print("\nType a few questions people ask your app, one per line. An empty line ends.")
            while line := input("  > ").strip():
                said.append((line, "you typed it"))
        items = docs if not said else borrowed + [
            {"question": text, "expected": ask(text)[:1], "draft": True, "from": f"{origin}; the source is what your search finds first today"}
            for text, origin in said if ask(text)
        ]
        silent = [text for text, _ in said if not ask(text)]
        if silent:
            print(f"  left out {len(silent)} questions your search finds nothing for, such as {silent[0]!r}")
        if len(items) < 1:
            raise Stop("I could not draft questions: your documents are not in this repository, or your search does not name "
                       'its files.\nGive a few yourself: memora-checks init --ask "How do refunds work?" --ask "..."')
        _write(folder / "questions.json", json.dumps({"note": NOTE, "questions": items}, ensure_ascii=False, indent=2) + "\n", root)
    questions = _questions(folder)
    # The documents of the test set are part of the test: a pull request that changes only those does not break the search.
    used = [path for path in _documents(folder / "search.py") if path not in args.tests]
    args.tests = [*args.tests, *used]
    new_baseline = not (folder / "baseline.jsonl").exists()
    if new_baseline:
        first, again = _rows(module, questions, seen), _rows(module, questions)
        moved = [a["id"] for a, b in zip(first, again) if a["retrieved"][: module.K] != b["retrieved"][: module.K]]
        _write(folder / "baseline.jsonl", _lines(first), root)
        named = {name for row in first for name in row["retrieved"]}
        if len(named) == 1 and len(first) > 1:
            print(f"  careful: every answer names the same source, {named.pop()!r}. Name something finer in {FOLDER}/search.py")
            finer = read_ids(_seen[-1], varied=2) if _seen else None
            if finer and finer[2] != read_ids(_seen[-1], varied=0)[2]:
                print(f"    such as: return [{finer[1]} for hit in {finer[0]}]\n"
                      f"    then delete questions.json and baseline.jsonl there and run memora-checks init again")
        part = next((name for name in sorted(named) if re.search(r"\.\w{2,5}(#|::?)\w*\d+$", name)), None)
        if part:
            print(f"  your results carry a chunk number, such as {part}. If a new chunk size should not count as a loss, return only "
                  f"the file name in {FOLDER}/search.py")
        if moved:
            print(f"  careful: {len(moved)} of {len(first)} answers changed between two runs in a row, such as {moved[0]!r}")
    secrets, plain = _settings(root)
    print("\nTrying it in a clean copy, with only what git keeps.")
    if args.build:
        print(f"  first, there: {args.build}")
    loose = [name for name in (_git(top, "ls-files", "-o", "--exclude-standard", "-z") or "").split("\0")
             if name and FOLDER not in Path(name).parts and name != WORKFLOW]
    if loose:
        print(f"  this counts {len(loose)} files you have not committed yet, such as {_safe(loose[0])}")
    wrong = _clean_copy(root, top, args.build, secrets)
    if wrong:
        print("  it does not work there yet:\n    " + wrong.replace("\n", "\n    "))
        print("\nYour index is probably not in git. Say which command builds it, and I will write the workflow:\n"
              '  memora-checks init --build "python ingest.py"\n'
              "Until then you can already run memora-checks run on this machine.")
        return 1
    print("  it works there, with the packages of this machine")
    here = _only_here(secrets)
    if here:
        print(f"\nOne thing is missing before I can write the workflow. Your search uses {'; '.join(here)}.\nGitHub cannot reach "
              "it. Point the check at a small hosted copy, or start the service in the workflow.\n"
              "On this machine the check already works: memora-checks run")
        return 1
    if secrets and args.no_baseline:
        print(f"\nYour search uses {', '.join(secrets)}. If that is an index outside this repository, both versions would read the same one "
              "and nothing would ever look different.\nRun memora-checks init again without --no-baseline.")
        return 1
    told, checked = False, ("works", "")
    if _git(root, "rev-parse", "--show-toplevel") is not None and not (top / WORKFLOW).exists() and not on_github:
        home = _home(root)
        step = _install(root, top, home, args.install)[0]
        print("\nNow as GitHub will: a new environment, only this install step, and none of your keys.\n    " + step.replace("\n", "\n    "))
        if args.no_rehearsal:
            checked = "unknown", "you passed --no-rehearsal"
        else:
            print("  It downloads what your project needs to a temporary folder. To skip it: init --no-rehearsal")
            checked = _rehearse(root, top, args.build, args.install, secrets, plain, args.no_baseline)
            at, extras = os.path.relpath(home, root).replace(os.sep, "/"), []
            while checked[0] == "fails" and (not args.install or extras) and "pip install -e" in step and len(extras) < 3 and (
                    extra := _extra(home, checked[1])) and extra not in extras:
                extras.append(extra)
                args.install = f"pip install -e {shlex.quote(at + '[' + ','.join(extras) + ']')}"
                print(f"  {checked[1].splitlines()[-1]}\n  Your extra {extra} has it. Once more, with: {args.install}")
                checked = _rehearse(root, top, args.build, args.install, secrets, plain, args.no_baseline)
        if checked[0] == "works":
            print("  it works there too")
        elif checked[0] == "unknown":
            print("  NOT CHECKED: " + checked[1].replace("\n", "\n    "))
        else:
            print("  it does not work there:\n    " + checked[1].replace("\n", "\n    "))
            print("\nSo I did not write the workflow: it would fail on every pull request. " + (
                "The rest of the install step works. That rule is yours, so I did not go around it.\n"
                "If it counts days, run memora-checks init again when they have passed. To allow this version before, add to [tool.uv] in pyproject.toml:\n"
                f"  exclude-newer-package = {{ memora-checks = \"{time.strftime('%Y-%m-%dT00:00:00Z', time.gmtime(time.time() + 86400))}\" }}"
                if "exclude-newer rule" in checked[1] else
                "Pin the versions that you use, or compare each pull request with its target branch: memora-checks init --no-baseline"
                if "answers something else" in checked[1] else
                "Say what GitHub has to install, for example:\n  memora-checks init --install \"pip install -r requirements-dev.txt\"")
                + "\nOn this machine the check already works: memora-checks run")
            return 1
    if _git(root, "rev-parse", "--show-toplevel") is None:
        print("This folder is not a git repository, so there is no workflow. In your own build, run: memora-checks run")
    else:
        wrote = _write(top / WORKFLOW, workflow(root, top, args.build, secrets, not args.no_comment, args.numbers, args.no_baseline,
                                                  args.report_only, args.tests, plain, args.install), top)
        if wrote and args.no_baseline and new_baseline:
            (folder / "baseline.jsonl").unlink()
            print(f"  removed {FOLDER}/baseline.jsonl (each pull request is compared with its target branch)")
        if not wrote and "memora-checks run" not in (top / WORKFLOW).read_text(encoding="utf8", errors="ignore"):
            print("  that workflow is yours and does not run this check. Add a step to it: memora-checks run")
        elif not args.no_comment and "--pr-comment" in (top / WORKFLOW).read_text(encoding="utf8", errors="ignore"):
            _write(top / POSTER, poster(args.lang, [(root / path).relative_to(top).as_posix() for path in args.tests], args.history), top)
            told = True
        elif not args.no_comment:
            print("  that workflow does not keep its result for a comment. Delete it and run memora-checks init again to get one")
    drafts = [item for item in questions if item.get("draft")]
    print(f"\n{len(questions)} question{'s' * (len(questions) != 1)}, " + (f"{len(drafts)} of them drafts that nobody has checked:" if drafts else "none of them a draft:"))
    for item in sorted(questions, key=lambda item: bool(item.get("draft")))[:8]:
        print(f"  {'draft    ' if item.get('draft') else 'confirmed'}  {_safe(item['question'])}  ->  {_safe(item['expected'][0]) if item['expected'] else 'nothing'}")
    if len(questions) > 8:
        print(f"  and {len(questions) - 8} more in {FOLDER}/questions.json")
    if own_test and len(questions) < 5:
        print("  That is few, and they are the ones of a test. Add what people really ask, with the source that answers it.")
    print(f"\nNext:\n  1. Read {FOLDER}/questions.json. " + ("Fix or delete each draft and remove its \"draft\" line.\n"
          "     Until then a draft that breaks is named and never stops a change" + (", so for now the check only watches.\n" if len(drafts) == len(questions) else ".\n") if drafts else
          "One that loses its source fails the check. To be told and never stopped: init --report-only\n") +
          "  2. Commit these files. Every pull request then names the questions that lost their source.\n"
          + ("" if args.no_baseline else "  3. When a change is meant: memora-checks run --accept saves the new results.\n") +
          f"  {FOLDER}/ holds your questions and the names of your sources. In a public repository anyone can read them.")
    if told:
        print("  Once this is on your default branch, a pull request that breaks a question gets one comment that says which. Whoever\n"
              "  can read the repository can read it" + (", with numbers instead of names." if args.numbers else ". For numbers instead of names: init --numbers"))
    if checked[0] == "unknown":
        print("  NOT CHECKED: whether GitHub can install and run this. Its first run there will tell. " + checked[1].partition("\n")[0])
    if secrets:
        print(f"  Before that, add these as repository secrets: {', '.join(secrets)}. Pull requests from forks do not get them.")
    return 0


def _target() -> str | None:
    """In the test merge of a pull request, the results that the target branch has saved."""
    here = Path.cwd()
    if not os.environ.get("GITHUB_BASE_REF") or _git(here, "rev-parse", "--verify", "--quiet", "HEAD^2") is None:
        return None
    return _git(here, "show", f"HEAD^1:./{FOLDER}/baseline.jsonl")


def _old_questions(at: str) -> list[dict]:
    """In a pull request, the questions of the target branch: one that is taken out or relabeled is still asked."""
    here = Path.cwd()
    if not os.environ.get("GITHUB_BASE_REF") or at != "HEAD" and _git(here, "rev-parse", "--verify", "--quiet", "HEAD^2") is None:
        return []
    try:
        items = [item for item in json.loads(_git(here, "show", f"{at}:./{FOLDER}/questions.json") or "{}")["questions"] if _fine(item)]
    except (ValueError, KeyError, TypeError):
        items = []
    names = [name for name in (_git(here, "ls-tree", "-r", "-z", "--name-only", at, f"{FOLDER}/{WATCHED}/") or "").split("\0") if name.endswith(".json")]
    try:
        return _joined(items, _watched([(Path(name).name, _git(here, "show", f"{at}:./{name}") or "") for name in names]))
    except Stop:  # A file that was already wrong there. This pull request may be what corrects it.
        return items


def _what_changed(tests: list[str]) -> str:
    """Whether the pull request changes how the check asks, or its documents: "no", "too" next to other files, or "only"."""
    here = Path.cwd()
    if not os.environ.get("GITHUB_BASE_REF") or _git(here, "rev-parse", "--verify", "--quiet", "HEAD^2") is None:
        return "no"
    names = lambda *paths: set((_git(here, "diff", "--name-only", "-z", "HEAD^1", "HEAD", *paths) or "").split("\0")) - {""}  # noqa: E731
    # A new question or new saved results change nothing for the other questions.
    aside = names("--", f"{FOLDER}/questions.json", f"{FOLDER}/baseline.jsonl", f"{FOLDER}/{WATCHED}")
    ours = names("--", FOLDER, *tests) - aside
    return "no" if not ours else "too" if names() - ours - aside else "only"


def _saved(text: str, rows: list[dict]) -> list[dict]:
    """Saved results, with the expected sources and the drafts that questions.json says today."""
    labels = {row["id"]: row for row in rows}
    saved = [json.loads(line) for line in text.splitlines() if line.strip()]
    return [{**row, **{name: labels[row["id"]].get(name) for name in ("relevant", "group")}, "abstain": bool(labels[row["id"]].get("abstain"))}
            if row["id"] in labels else row for row in saved]


def _against(saved: list[dict], rows: list[dict], k: int) -> tuple[dict, dict, dict]:
    with tempfile.TemporaryDirectory() as place:
        pair = Path(place) / "before.jsonl", Path(place) / "after.jsonl"
        for path, side in zip(pair, (saved, rows)):
            path.write_text(_lines(side), encoding="utf8")
        before, after, extra = ranked.shared(*([ranked.load(path)] for path in pair))
    return before[0], after[0], {**ranked.compare_runs(before, after, k), **extra}


def _shaky(module, result: dict, k: int, most: int = 20) -> set[str]:
    """Questions that lost a source and find it again when they are asked twice more: the search itself changes."""
    found = set()
    for case in [case for kind in ("worse", "mixed") for case in result[kind]][:most]:
        lost = {item["source"] for item in case["lost"]}
        again = [set(_ask(module, case["id"])[:k]) for _ in range(2)]
        if not all(again) if case.get("abstain") else all(any(source in top for top in again) for source in lost):
            found.add(case["id"])
    return found


def run(args: argparse.Namespace) -> int:
    if not args.pr_comment:
        return _run(args)
    # Whatever stops the check, the comment must not keep saying what an older push said.
    comment.write(args.pr_comment, comment.failed("crashed"))
    return _run(args)


def _run(args: argparse.Namespace) -> int:
    if os.environ.get("MEMORA_OFFLINE"):  # init tries what it chose by itself without letting it reach anything.
        guard.start()
    folder = Path.cwd() / FOLDER
    sys.path.insert(0, str(Path.cwd()))
    module = _load(folder)
    questions, k = _questions(folder), args.k or getattr(module, "K", 5)
    watched = {item["question"]: item["watched"] for item in questions if item.get("watched")}
    # The ones that can't fail the check: drafts, and with --not-kept everything that somebody did not choose to watch.
    loose = {item["question"] for item in questions if item.get("draft") or args.not_kept and not item.get("watched")}
    rows = _rows(module, questions)
    baseline = Path(args.against) if args.against else folder / "baseline.jsonl"
    today = {item["question"]: set(item["expected"]) for item in questions}
    # What is recorded is the target branch in a folder of its own. What is compared is the test merge, and the target is its first parent.
    old = _old_questions("HEAD" if args.record else "HEAD^1") if args.record or args.pr_comment else []
    demoted = [item for item in old if item.get("watched") and item["question"] in loose and set(item["expected"]) == today[item["question"]]]
    old = [item for item in old if set(item["expected"]) != today.get(item["question"])] + demoted
    if args.record:
        rows += _rows(module, [item for item in old if item["question"] not in today])
        Path(args.record).write_text(_lines(rows), encoding="utf8")
        print(f"Saved what the search finds for {len(rows)} questions")
        return 0
    if args.accept:
        baseline.write_text(_lines(rows), encoding="utf8")
        print(f"Saved what your search finds today for {len(rows)} questions in {FOLDER}/baseline.jsonl")
        return 0
    if not baseline.exists():
        if args.pr_comment:
            comment.write(args.pr_comment, comment.failed("no-baseline"))
        raise Stop(f"There is no {FOLDER}/baseline.jsonl to compare with. Save one: memora-checks run --accept")
    before, after, result = _against(_saved(baseline.read_text(encoding="utf8"), rows), rows, k)
    shaky = _shaky(module, result, k) if args.pr_comment else set()
    lost = [case for kind in ("worse", "mixed") for case in result[kind]]
    drafts = [case for case in lost if case["group"] == "draft"]
    report = "\n".join(line for line in ranked.text(result).splitlines() if not line.startswith("  group draft: "))
    for case in drafts:
        report = re.sub(rf"^  (WORSE|MIXED) {re.escape(case['id'])}: .*$", lambda line: f"{line[0]}   (draft)", report, flags=re.M)
    for name, why in watched.items():
        report = re.sub(rf"^  (WORSE|MIXED) {re.escape(name)}: .*$", lambda line: f"{line[0]}   ({_since(why)})", report, flags=re.M)
    if shaky:
        report += f"\n{len(shaky)} found their source again when asked twice more, so they are not counted as a failure: {', '.join(sorted(shaky)[:10])}"
    print(report)
    every, summary = f"````text\n{report}\n````", ""
    lost_now = [case for case in lost if case["id"] not in shaky]
    strict = os.environ.get("MEMORA_STRICT")
    counted = [case for case in lost if case["id"] not in shaky | loose]
    told = args.report_only or args.not_kept and not watched
    if args.watch:
        return _watch_for_good(folder, [item for item in questions if item.get("draft") and item["question"] in {case["id"] for case in lost_now}])
    code = int(len(lost) > 0) if strict else int(len(counted) > args.max_lost and not told)
    if args.pr_comment:
        # Against the target branch and with its questions, so that new saved results or questions do not hide what changes.
        text = None if args.against else _target()
        gone = [item for item in old if item["question"] not in today]
        labels = {item["question"]: item["expected"] for item in old}
        asked = [{**row, "relevant": labels.get(row["id"], row["relevant"]), "abstain": not labels.get(row["id"], row["relevant"])}
                 for row in rows] + _rows(module, gone)
        still = {case["id"] for case in lost}
        if text is not None or old:
            before, after, result = _against(_saved(baseline.read_text(encoding="utf8") if text is None else text, asked), asked, k)
            shaky |= _shaky(module, {kind: [case for case in result[kind] if case["id"] not in shaky] for kind in ("worse", "mixed")}, k)
        accepted = set(labels) | (set() if text is None else {case["id"] for kind in ("worse", "mixed") for case in result[kind]} - still)
        tests, retested = {"no": "same", "too": "both" if args.against else "doubt", "only": "both" if args.against else "only"}[_what_changed(args.tests)], {}
        if tests == "only":
            cases = [case for kind in ("worse", "mixed") for case in result[kind] if case["id"] not in shaky | set(labels)]
            retested = {case["id"]: (case, after[case["id"]]) for case in cases}
            result = {**result, **{kind: [case for case in result[kind] if case["id"] not in retested] for kind in ("worse", "mixed")}}
        report = comment.summarize(before, after, result, shaky=shaky, numbers=args.numbers, saved=not args.against, accepted=accepted,
                                   retested=retested, tests=tests, resave=any(case["group"] != "draft" and case["id"] in still for case, _ in retested.values()),
                                   removed=len(gone) + len(result["gone"]) + len(demoted),
                                   relabeled=len(old) - len(gone) - len(demoted), max_lost=args.max_lost, strict=args.strict, report_only=told, kept=not args.not_kept,
                                   watched=watched, offer=not args.report_only, place=(_git(Path.cwd(), "rev-parse", "--show-prefix") or "").strip())
        comment.write(args.pr_comment, report)
        if report["state"] == "failed":
            print(comment.WORDS["en"]["reasons"][report["reason"]], file=sys.stderr)
        code = code or 2 if report["state"] == "failed" else int(not report["passes"])
        # The green check is silent on the pull request. Its page says what was asked.
        said = comment.render(report, link=False, most=comment.NAMED).removeprefix(comment.MARKER).strip()
        summary = f"{said}\n\n<details><summary>Every number</summary>\n\n{every}\n\n</details>\n"
        if os.environ.get("GITHUB_ACTIONS") and not lost_now and not code:
            print(f"::notice title={said.partition(chr(10))[0].removeprefix('### ')}::{report['counts']['total']} questions were asked before and after this change")
    verdict = _verdict(rows, lost_now, code, told, len(watched), not args.against, loose if args.not_kept and watched else None)
    print(verdict)
    summary = summary or f"## Questions that lost their source\n\n{comment.show(verdict)}\n\n{every}\n"
    if args.github_summary and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as file:
            file.write(summary)
    if os.environ.get("GITHUB_ACTIONS") and lost_now:
        names = "; ".join(case["id"] + " (draft)" * (case["group"] == "draft") for case in lost_now[:5]).replace("%", "%25").replace("\n", " ")
        print(f"::{'error' if code else 'warning title=Memora Checks did not stop this change'}::Lost their source: {names}")
    return code


def _since(why: dict) -> str:
    return ("fixed" if why["because"] == "fixed" else "broke") + " before" + (f", in pull request {why['pull']}" if why["pull"] else "")


def _watch_for_good(folder: Path, items: list[dict]) -> int:
    """run --watch: keep each draft that got worse now, one file for each. From then on, losing it fails the check."""
    if not items:
        print("Nothing to watch: no draft question got worse.")
        return 0
    print()
    for item in items:
        name, text = comment.watch_file(item["question"], item["expected"], bool(item.get("abstain")), "broke", 0, date.today().isoformat())
        _write(folder / WATCHED / name, text, Path.cwd())
    print(f"\nRead them: is that the source each one should always find? Delete the ones that don't matter and commit the rest.\n"
          f"From then on, losing one fails this check. Today's results in {FOLDER}/baseline.jsonl do not change.")
    return 0


def _verdict(rows: list[dict], lost: list[dict], code: int, told: bool, watched: int = 0, here: bool = False,
             loose: set[str] | None = None) -> str:
    """The last line of a run: what is confirmed, what is a draft, and whether what got worse stopped the change."""
    total, drafts = len(rows), sum(row.get("group") == "draft" for row in rows)
    said = (f"{total} questions, all confirmed." if not drafts else f"{total} questions, all drafts: nobody has confirmed one yet." if drafts == total
            else f"{total} questions: {total - drafts} confirmed, {drafts} drafts.")
    if total == 1:
        said = f"1 question, {'a draft: nobody has confirmed it yet' if drafts else 'confirmed'}."
    if loose is not None:  # The questions of this run are not in the repository, except the watched ones.
        soft = sum(case["id"] in loose for case in lost)
        said = f"{total} questions: {watched} watched for good, {len(loose)} not in the repository yet, so those can't fail this check."
        return said + (f"\nFAILED: {len(lost) - soft} watched and {soft} of the others got worse." if code and lost else "\nFAILED." if code else
                       f"\nNOT STOPPED: {len(lost)} got worse and this check lets it pass." if lost else "")
    if watched:
        said += f" {watched} broke once and {'is' if watched == 1 else 'are'} watched for good."
    loose = sum(case["group"] == "draft" for case in lost)
    count = " and ".join(f"{n} {what}{'s' * (n != 1)}" for n, what in ((len(lost) - loose, "confirmed question"), (loose, "draft")) if n)
    if code:
        return f"{said}\nFAILED" + (f": {count} got worse." if lost else ".")
    if lost:
        return f"{said}\nNOT STOPPED: {count} got worse and this check lets it pass." + (
            (" To watch them for good: memora-checks run --watch" if here else
             f" To make a draft count, read it in {FOLDER}/questions.json and take out its \"draft\" line.") if loose and not told else "")
    return said + (" This check only watches: nothing here can stop a change." if told or drafts == total else "")


def seed(args: argparse.Namespace) -> int:
    from . import seed as picker
    queries = picker.read(args.log, args.field)
    picked = picker.pick(queries, args.count, args.min_asked)
    kept = len(picker.pick(queries, 100_000, args.min_asked))
    print(picker.summary(len(queries), kept, picked), file=sys.stderr)
    if not picked:
        raise Stop(f"Nothing usable in {args.log}. Each row needs a text under one of: {', '.join(picker.ASKED[:4])}, or pass "
                   "--field. A question asked only once is left out unless you pass --min-asked 1.")
    lines = "".join(item["question"] + "\n" for item in picked)
    if args.out:
        Path(args.out).write_text(lines, encoding="utf8")
        print(f"wrote {args.out}. Read it, then: memora-checks init --questions {args.out}", file=sys.stderr)
    else:
        print(lines, end="")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="memora-checks", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("init", help="set up the check in this repository")
    one.add_argument("--search", metavar="MODULE:FUNCTION", help="your own search function, if I pick the wrong one")
    one.add_argument("--ask", action="append", metavar="QUESTION", help="a question people ask your app; repeat it")
    one.add_argument("--questions", metavar="FILE", help="a text file with one question per line")
    one.add_argument("--build", metavar="COMMAND", help="the command that builds your index on a new machine")
    one.add_argument("--install", metavar="COMMAND", help="the command that installs your app on a new machine, if the one I read is not enough")
    one.add_argument("--no-rehearsal", action="store_true", help="do not try the install step of the workflow in a new environment")
    one.add_argument("--k", type=int, help="how many results reach your model (default 5)")
    one.add_argument("--no-baseline", action="store_true",
                     help="keep no saved results: each pull request runs its target branch too and compares both")
    one.add_argument("--no-comment", action="store_true", help="do not write a comment on each pull request")
    one.add_argument("--history", action="store_true", help="also keep one issue with every loss that the comments told and what became of it")
    one.add_argument("--report-only", action="store_true", help="only tell: a question that breaks never fails the check")
    one.add_argument("--tests", action="append", default=[], metavar="PATH", help="documents or files of yours that only the tests use; repeat it")
    one.add_argument("--numbers", action="store_true", help="in the comment, Q1 and S1 instead of questions and sources")
    one.add_argument("--lang", choices=sorted(comment.WORDS), default="en", help="language of the comment (default en)")
    one.add_argument("--count", type=int, help=f"how many questions to draft (default 12, or up to {OWN} that your own tests already label)")
    two = commands.add_parser("run", help="ask the questions again and name the ones that lost their source")
    two.add_argument("--accept", action="store_true", help="save the results of now as the ones to compare with")
    two.add_argument("--watch", action="store_true", help="keep each draft that got worse now, so that losing it again fails the check")
    two.add_argument("--k", type=int, help="look at this many results instead of K in search.py")
    two.add_argument("--max-lost", type=int, default=0, help="checked questions allowed to lose their source (default 0)")
    two.add_argument("--report-only", action="store_true", help="name what got worse and never fail")
    two.add_argument("--github-summary", action="store_true", help="also write the report to the job summary")
    two.add_argument("--record", metavar="FILE", help="only save what the search finds, to compare with later")
    two.add_argument("--against", metavar="FILE", help="compare with this file instead of baseline.jsonl")
    two.add_argument("--pr-comment", metavar="FILE", help="also save the result for memora-checks comment")
    two.add_argument("--strict", action="store_true", help="with --pr-comment: fail also when many more questions get better than worse")
    two.add_argument("--tests", action="append", default=[], metavar="PATH", help="documents or files of yours that only the tests use; repeat it")
    two.add_argument("--numbers", action="store_true", help="with --pr-comment: Q1 and S1 instead of questions and sources")
    two.add_argument("--not-kept", action="store_true", help=argparse.SUPPRESS)  # The questions are not in the repository yet.
    three = commands.add_parser("seed", help="pick the questions to check from a log of what people asked")
    three.add_argument("log", help="JSON Lines, a JSON list, CSV with a header, or one question per line")
    three.add_argument("--count", type=int, default=10, help="how many questions to pick (default 10)")
    three.add_argument("--field", help="the key or column that holds the text, if it is not question, query or text")
    three.add_argument("--min-asked", type=int, default=2, help="keep only questions asked this many times (default 2)")
    three.add_argument("--out", help="write one question per line here (default: print them)")
    args = parser.parse_args(argv)
    args.typed = argv[1:]
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]  What it says comes before what it runs.
    sys.dont_write_bytecode = True
    try:
        return {"init": init, "run": run, "seed": seed}[args.command](args)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.", file=sys.stderr)
        return 2
    except Stop as stop:
        print(stop, file=sys.stderr)
        return 2
    except (ValueError, OSError) as error:
        print(f"Cannot continue: {_safe(error)}", file=sys.stderr)
        return 2
