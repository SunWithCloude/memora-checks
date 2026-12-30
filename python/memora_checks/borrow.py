# SPDX-License-Identifier: Apache-2.0
"""Read a search, its documents and its questions out of the project's own tests. Standard library only.

A test that builds a search, asks it a question and says which document has to come back already holds what the check
needs. This reads it, without running anything, and turns it into retrieval-check/search.py. What the test asserts is the
source of the question. A question whose answer no test asserts is only a draft.

memora_checks.start tries what comes out of here in a process of its own, behind memora_checks.guard.
"""

from __future__ import annotations

import ast
import builtins
import copy
import gc
import importlib.util
import json
import re
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

VERB = re.compile(r"retriev|search|similar|lookup|query|recommend")
GENERIC = {"run", "invoke", "ainvoke", "select", "find", "rank", "top", "ask", "get_relevant_documents", "run_async"}  # A search only on something that is one.
SEARCHER = re.compile(r"retriev|search|index|store|rank|bm25|engine|collection|vector", re.I)
OTHER = re.compile(r"_?(count|delete|remove|build|make|create|batch|embed|tokeni[sz]e|parse|log|cache|validate|rewrite|expand|by_vector|embedding)(_|$)|web|google")
ASKED = ("query", "question", "q", "text", "prompt", "query_text", "search_query", "user_query", "query_str", "user_question", "queries", "questions",
         "input", "str_or_query_bundle")
LIMITS = {"k", "top_k", "topk", "top_n", "topn", "n_results", "limit", "num_results", "max_results", "n", "top", "size"}
FILLS = re.compile(r"add|index|fill|feed|remember|fit|build|load|ingest|upsert|insert|update|write|create|upload|put|append|extend|set|refresh|commit|flush|init|populate"
                   r"|seed|store|save|delete|remove|clear|persist|register|connect|open|setup|learn|train|from_|aadd|awrite")
# What only exists inside a test run, or stands in for the real thing.
PRETEND = re.compile(r"mock|patch|monkeypatch|caplog|capsys|capfd|respx|vcr|freeze|httpx_mock|requests_mock|mocker|interceptor", re.I)
NUMBERS = re.compile(r"vector|embedding|(^|_)ids?$|point")  # An argument with these asks by number, not by question.
NOT_A_QUESTION = re.compile(r"^\s*(MATCH|SELECT|CREATE|WITH|MERGE|CALL|FROM|SEARCH INDEX)\s|^[\W\d]*$|https?://|[{}]|^(query|question|test query|collection|points|text)$", re.I)
SERVICE = re.compile(r"api_?key|token|password|credential|localhost|127\.0\.0\.1|https?://|(host|url|uri|dsn|endpoint)\s*=", re.I)
# The part of a result that says which one it is. What a test says of its score, its date or its kind is no source.
A_SOURCE = re.compile(r"(^|_)(id|ids|source|path|file|filename|name|title|url|uri|link|slug|key|hash|doc|document|content|text|body|passage|chunk|page_content|snippet|id_)$")
MOST_LINES = 90
MOST_ROWS = 40
SECONDS = 30  # A repository can have thousands of tests. What the first ones say is enough to start.


def _parsed(path: Path) -> ast.Module | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return ast.parse(path.read_text(encoding="utf8"))
    except (SyntaxError, ValueError, OSError, RecursionError):
        return None


# --- Names ------------------------------------------------------------------------------------------------------------


class _Names(ast.NodeVisitor):
    """The names a piece of code takes from outside, and the ones it binds."""

    def __init__(self) -> None:
        self.free: set[str] = set()
        self.bound: set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            if node.id not in self.bound:
                self.free.add(node.id)
        else:
            self.bound.add(node.id)

    def visit_Assign(self, node: ast.Assign) -> None:  # The value first: x = x + 1 reads the old x.
        self.visit(node.value)
        for target in node.targets:
            self.visit(target)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self.visit(node.value)
            self.visit(node.target)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self.free |= names(node.target, load=True)
        self.visit(node.value)
        self.visit(node.target)

    def visit_Import(self, node: ast.Import | ast.ImportFrom) -> None:
        self.bound |= {name.asname or name.name.partition(".")[0] for name in node.names}

    visit_ImportFrom = visit_Import  # type: ignore[assignment]

    def _inner(self, node: ast.AST, bound: set[str], parts: list) -> None:
        inside = _Names()
        inside.bound |= bound
        for part in parts:
            inside.visit(part)
        self.free |= {name for name in inside.free if name not in self.bound}

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for part in [*node.decorator_list, *node.args.defaults, *(one for one in node.args.kw_defaults if one)]:
            self.visit(part)
        self.bound.add(node.name)
        spec = node.args
        args = {arg.arg for arg in [*spec.posonlyargs, *spec.args, *spec.kwonlyargs, *(one for one in (spec.vararg, spec.kwarg) if one)]}
        inner = {part.id for part in ast.walk(node) if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
        self._inner(node, args | inner, node.body)

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._inner(node, {arg.arg for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]}, [node.body])

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for part in [*node.decorator_list, *node.bases, *(word.value for word in node.keywords)]:
            self.visit(part)
        self.bound.add(node.name)
        self._inner(node, set(), node.body)

    def _comprehension(self, node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp) -> None:
        bound = {part.id for one in node.generators for part in ast.walk(one.target) if isinstance(part, ast.Name)}
        parts = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
        self._inner(node, bound, [*(one.iter for one in node.generators), *(test for one in node.generators for test in one.ifs), *parts])

    visit_ListComp = visit_SetComp = visit_GeneratorExp = visit_DictComp = _comprehension  # type: ignore[assignment]


def names(node: ast.AST, load: bool = False) -> set[str]:
    if load:
        return {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}
    seen = _Names()
    seen.visit(node)
    return seen.free


def _binds(node: ast.AST) -> set[str]:
    seen = _Names()
    seen.visit(node)
    return seen.bound


class _Plain(ast.NodeTransformer):
    """self.store becomes self_store, so that a method reads like a function. What is awaited is run."""

    def __init__(self, me: str = "") -> None:
        self.me, self.wait = me, False

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        if self.me and isinstance(node.value, ast.Name) and node.value.id in (self.me, "self", "cls"):
            return ast.copy_location(ast.Name(f"self_{node.attr}", node.ctx), node)
        return self.generic_visit(node)

    def visit_Await(self, node: ast.Await) -> ast.AST:
        self.wait = True
        inner = self.generic_visit(node).value  # type: ignore[attr-defined]
        return ast.copy_location(ast.Call(ast.Attribute(ast.Name("asyncio", ast.Load()), "run", ast.Load()), [inner], []), node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return node  # Inside a function of its own, an await is fine.


class _Rename(ast.NodeTransformer):
    def __init__(self, to: dict[str, str]) -> None:
        self.to = to

    def visit_Name(self, node: ast.Name) -> ast.AST:
        return ast.copy_location(ast.Name(self.to.get(node.id, node.id), node.ctx), node)


# --- One test, as a list of steps -------------------------------------------------------------------------------------


def _decorated(node: ast.AST, name: str) -> list[ast.expr]:
    return [one for one in getattr(node, "decorator_list", []) if name in ast.unparse(one).partition("(")[0].split(".")]


def _calls(node: ast.AST, known: set[str] | frozenset[str] = frozenset()) -> bool:
    """Whether something in this code may be a question to a search."""
    return any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and (call.args or call.keywords) and (
        VERB.search(call.func.attr) or call.func.attr in GENERIC or call.func.attr in known) for call in ast.walk(node))


def _set(target: str | ast.expr, value: ast.expr) -> ast.Assign:
    return ast.fix_missing_locations(ast.Assign([ast.Name(target, ast.Store()) if isinstance(target, str) else target], value))


def _flat(body: list[ast.stmt], turn: list) -> list[ast.stmt]:
    """The steps of a body, one after the other: what is inside a with or a try is a step too."""
    steps: list[ast.stmt] = []
    for node in body:
        if isinstance(node, (ast.With, ast.AsyncWith)) and _calls(node):
            if any("raises" in ast.unparse(item.context_expr) or "warns" in ast.unparse(item.context_expr) for item in node.items):
                continue
            for item in node.items:
                turn[0] += 1
                held = f"held_{turn[0]}"
                steps.append(_set(held, item.context_expr))
                enter = ast.parse(f"{held}.__enter__()").body[0]
                steps.append(_set(item.optional_vars, enter.value) if item.optional_vars else enter)  # type: ignore[attr-defined]
            steps += _flat(node.body, turn)
        elif isinstance(node, (ast.With, ast.AsyncWith)):  # Writing a file, for example. One step.
            steps.append(node)
        elif isinstance(node, ast.Try):
            steps += _flat(node.body, turn)
        else:
            steps.append(node)
    return steps


def _values(node: ast.AST | None) -> object:
    try:
        return ast.literal_eval(node) if node is not None else None
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


def _rows(test: ast.AST) -> list[dict[str, ast.expr]]:
    """The cases that parametrize gives this test. With several decorators, the first case of each one but the longest."""
    tables = []
    for mark in _decorated(test, "parametrize"):
        if not isinstance(mark, ast.Call) or len(mark.args) < 2 or not isinstance(mark.args[1], (ast.List, ast.Tuple)):
            return []
        given = _values(mark.args[0])
        keys = [name.strip() for name in given.split(",")] if isinstance(given, str) else list(given) if isinstance(given, (list, tuple)) else []
        rows = []
        for case in mark.args[1].elts:
            parts = case.args if isinstance(case, ast.Call) and getattr(case.func, "attr", "") == "param" else [case] if len(keys) == 1 else getattr(case, "elts", [])
            if len(parts) == len(keys):
                rows.append(dict(zip(keys, parts)))
        if not rows:
            return []
        tables.append(rows)
    if not tables:
        return [{}]
    tables.sort(key=len, reverse=True)
    rest = {key: value for table in tables[1:] for key, value in table[0].items()}
    return [{**row, **rest} for row in tables[0][:MOST_ROWS]]


class File:
    """A test file: its imports and helpers, its fixtures, and its tests."""

    def __init__(self, path: Path, root: Path, shared: dict[str, tuple]) -> None:
        self.path, self.root = path, root
        self.tree = _parsed(path)
        self.top: list[ast.stmt] = []
        self.fixtures: dict[str, tuple] = dict(shared)
        self.read: dict[int, list[ast.stmt]] = {}
        self.tests: list[tuple[ast.AST, ast.ClassDef | None]] = []
        if self.tree is None:
            return
        for node in self.tree.body:
            if isinstance(node, (ast.If, ast.Try)):  # if TYPE_CHECKING, try: import
                continue
            if _decorated(node, "fixture"):
                self.fixtures[node.name] = (node, self, "")  # type: ignore[attr-defined]
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                self.tests.append((node, None))
            elif isinstance(node, ast.ClassDef) and any(getattr(one, "name", "").startswith("test") for one in node.body):
                self.tests += [(one, node) for one in node.body if isinstance(one, (ast.FunctionDef, ast.AsyncFunctionDef)) and one.name.startswith("test")]
            else:
                self.top.append(self._absolute(node))

    def _absolute(self, node: ast.stmt) -> ast.stmt:
        if isinstance(node, ast.ImportFrom) and node.level:
            parts = self.path.relative_to(self.root).parts[:-1]
            near = parts[: len(parts) - node.level + 1]
            node = copy.copy(node)
            node.module, node.level = ".".join([*near, *([node.module] if node.module else [])]), 0
        return node

    def _fixture(self, name: str, owner: ast.ClassDef | None, taken: set[str], turn: list, deep: int) -> list[ast.stmt] | None:
        if name in turn[1]:  # Each fixture is made once for a test, whoever asks for it.
            return []
        turn[1].add(name)
        own = next((one for one in owner.body if getattr(one, "name", "") == name and _decorated(one, "fixture")), None) if owner else None
        node, file, me = (own, self, "self") if own is not None else self.fixtures.get(name, (None, None, ""))
        if node is None or deep > 6:
            return None
        steps = file.steps(node, owner if own is not None else None, {}, taken, turn, deep + 1)
        if steps is None:
            return None
        gives = [part for part in steps if isinstance(part, ast.Return) or isinstance(part, ast.Expr) and isinstance(part.value, (ast.Yield, ast.YieldFrom))]
        if len(gives) != 1:
            return None
        at = steps.index(gives[0])
        value = gives[0].value if isinstance(gives[0], ast.Return) else gives[0].value.value  # type: ignore[union-attr]
        if value is None:
            return None
        steps = steps[:at]
        local = {one for step in steps if not isinstance(step, (tuple, ast.Import, ast.ImportFrom)) for one in _binds(step)} - {name}
        clash = {one: f"{name}_{one}" for one in local & taken}
        steps = [step if isinstance(step, tuple) else _Rename(clash).visit(copy.deepcopy(step)) for step in steps] if clash else steps
        taken |= {clash.get(one, one) for one in local}
        value = _Rename(clash).visit(copy.deepcopy(value)) if clash else value
        outside = [] if file is self else [("outside", file)]
        return [*outside, *steps, _set(name, value)]  # type: ignore[list-item]

    def steps(self, test: ast.AST, owner: ast.ClassDef | None, row: dict, taken: set[str], turn: list, deep: int = 0) -> list | None:
        """Everything that happens before and in this test, in order, without the top of the file."""
        spec = test.args  # type: ignore[attr-defined]
        args = [arg.arg for arg in [*spec.posonlyargs, *spec.args, *spec.kwonlyargs]]
        plain = isinstance(owner, ast.ClassDef) and not any("staticmethod" in ast.unparse(one) for one in test.decorator_list)  # type: ignore[attr-defined]
        me, args = (args[0], args[1:]) if plain and args else ("", args)
        if id(test) not in self.read:  # The same fixture serves many tests.
            self.read[id(test)] = [_Plain(me).visit(copy.deepcopy(step)) for step in _flat(test.body, turn)]  # type: ignore[attr-defined]
        body = self.read[id(test)]
        taken |= {name for step in body for name in _binds(step)}
        before: list = []
        if owner is not None and deep == 0:
            for name in ("setUpClass", "setup_class", "setUp", "setup_method", "asyncSetUp"):
                start = next((one for one in owner.body if getattr(one, "name", "") == name), None)
                if start is not None:
                    before += [_Plain("self").visit(copy.deepcopy(step)) for step in _flat(start.body, turn)]  # type: ignore[attr-defined]
            before = [*(one for one in owner.body if isinstance(one, ast.Assign)), *before]
        for name in args:
            if name in row:
                before.append(_set(name, row[name]))
                continue
            made = self._fixture(name, owner, taken, turn, deep)
            before += made if made is not None else [("missing", name)]
        return before + body


# --- What a test asks and what it expects -----------------------------------------------------------------------------


def _path(node: ast.AST) -> tuple[ast.AST, list[tuple[str, object]]]:
    """results[0].content as its root and the way from there: item 0, attribute content."""
    way: list[tuple[str, object]] = []
    while True:
        if isinstance(node, ast.Attribute):
            way.append(("attr", node.attr))
            node = node.value
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            way.append(("item", node.slice.value))
            node = node.value
        else:
            return node, way[::-1]


def _code(way: list[tuple[str, object]] | tuple) -> str:
    return "".join(f".{name}" if kind == "attr" else f"[{json.dumps(name)}]" for kind, name in way)


def _single(node: ast.AST, held: dict[str, ast.expr], deep: int = 0) -> tuple[str, ast.expr, bool] | None:
    """The question in an argument, the same code with the name question in its place, and whether it was a list of one."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.strip():
        return node.value, ast.Name("question", ast.Load()), False
    if isinstance(node, ast.Name) and node.id in held and deep < 3:
        return _single(held[node.id], held, deep + 1)
    if isinstance(node, ast.List) and len(node.elts) == 1 and deep < 2:
        inner = _single(node.elts[0], held, deep + 1)
        return (inner[0], ast.List([inner[1]], ast.Load()), True) if inner and not inner[2] else None
    if isinstance(node, ast.Call) and deep < 2:  # A question in the project's own wrapping: TextQuery(text="wolf")
        words = [word for word in node.keywords if word.arg in ASKED]
        if len(words) == 1 and not node.args and (inner := _single(words[0].value, held, 2)) and not inner[2]:
            new = copy.deepcopy(node)
            next(word for word in new.keywords if word.arg == words[0].arg).value = inner[1]
            return inner[0], new, False
        if len(node.args) == 1 and not node.keywords and re.search(r"query|question|document|text", ast.unparse(node.func), re.I) and (
                inner := _single(node.args[0], held, 2)) and not inner[2]:
            new = copy.deepcopy(node)
            new.args = [inner[1]]
            return inner[0], new, False
    return None


def _asks(step: ast.stmt, held: dict[str, ast.expr], made: dict[str, str], known: set[str], modules: set[str]) -> list[dict]:
    """The calls in this step that ask a search one question written in the test."""
    found = []
    for call in ast.walk(step):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
            continue
        name = call.func.attr
        root = _path(call.func.value)[0]
        by = made.get(getattr(root, "id", ""), "")
        if not isinstance(root, ast.Name) or root.id in modules and name not in known:
            continue
        if not (VERB.search(name) and not OTHER.search(name) or name in known or name in GENERIC and SEARCHER.search(by)) or PRETEND.search(by):
            continue
        spot = next((word for word in call.keywords if word.arg in ASKED), None)
        asked = _single(spot.value if spot else call.args[0] if call.args else ast.Constant(None), held)
        if not asked or len(asked[0]) > 300 or NOT_A_QUESTION.search(asked[0]):
            continue
        if any(word.arg is None or word is not spot and re.search(r"filter|where|query|" + NUMBERS.pattern, word.arg) for word in call.keywords):
            continue
        if any(isinstance(held.get(getattr(arg, "id", ""), arg), (ast.List, ast.Dict)) for arg in call.args[0 if spot else 1:]):
            continue
        new = copy.deepcopy(call)
        if spot:
            next(word for word in new.keywords if word.arg == spot.arg).value = asked[1]
        else:
            new.args[0] = asked[1]
        limit = next((_values(word.value) for word in call.keywords if word.arg in LIMITS), None)
        found.append({"call": call, "new": new, "question": asked[0], "batch": asked[2], "limit": limit if type(limit) is int else None, "method": name,
                      "by": by, "root": root.id})
    return found


def _expected(node: ast.AST, held: dict[str, ast.expr]) -> object:
    node = held.get(node.id, node) if isinstance(node, ast.Name) else node
    value = _values(node)
    return value if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip() else None


def _first(node: ast.AST, held: dict[str, ast.expr]) -> tuple[object, list] | None:
    """The first of the results that a test writes out: ["a", "b"], or [Document(page_content="a")]."""
    if not isinstance(node, (ast.List, ast.Tuple)) or not node.elts:
        return None
    one = node.elts[0]
    if (value := _expected(one, held)) is not None:
        return value, []
    if isinstance(one, ast.Call):
        for key in ("id", "doc_id", "source", "page_content", "content", "text", "document"):
            word = next((word for word in one.keywords if word.arg == key), None)
            if word is not None and (value := _expected(word.value, held)) is not None:
                return value, [("attr", key)]
    return None


def _claims(step: ast.stmt) -> list[tuple[ast.AST, str, ast.AST]]:
    """What a step asserts, as pairs: this is that, or this holds that."""
    tests: list[ast.AST] = []
    if isinstance(step, ast.Assert):
        tests = list(step.test.values) if isinstance(step.test, ast.BoolOp) and isinstance(step.test.op, ast.And) else [step.test]
    elif isinstance(step, ast.Expr) and isinstance(step.value, ast.Call):
        name = getattr(step.value.func, "attr", getattr(step.value.func, "id", ""))
        if name in ("assertEqual", "assertListEqual", "self_assertEqual", "self_assertListEqual") and len(step.value.args) > 1:
            left, right = step.value.args[:2]
            return [(left, "is", right), (right, "is", left)]
        if name in ("assertIn", "self_assertIn") and len(step.value.args) > 1:
            return [(step.value.args[1], "holds", step.value.args[0])]
    pairs = []
    for test in tests:
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            left, right = test.left, test.comparators[0]
            if isinstance(test.ops[0], ast.Eq):
                pairs += [(left, "is", right), (right, "is", left)]
            elif isinstance(test.ops[0], ast.In):
                pairs.append((right, "holds", left))
    return pairs


def _label(claim: tuple, ways: dict[str, tuple], asks: list[dict], held: dict[str, ast.expr]) -> tuple[dict, dict] | None:
    """The question that a claim is about, and where in its results the source is and what it has to be."""
    seen, how, said = claim
    field: list = []
    if isinstance(seen, ast.ListComp) and len(seen.generators) == 1 and not seen.generators[0].ifs and isinstance(seen.generators[0].target, ast.Name):
        inner, field = _path(seen.elt)
        if getattr(inner, "id", "") != seen.generators[0].target.id:
            return None
        seen = seen.generators[0].iter
        listed = True
    else:
        listed = False
    root, way = _path(seen)
    if isinstance(root, ast.Name) and root.id in ways:
        ask, start = ways[root.id]
        way = [*start, *way]
    else:
        ask = next((one for one in asks if one["call"] is root), None)
        if ask is None:
            return None
    if ask["batch"]:  # One list of results for each question, and there was one question.
        spot = next((i for i, (kind, value) in enumerate(way) if kind == "item" and value == 0), None)
        if spot is None:
            return None
        head, way = way[: spot + 1], way[spot + 1:]
    else:
        head = []
    spot = next((i for i, (kind, value) in enumerate(way) if kind == "item" and type(value) is int), None)
    if listed or spot is None:
        first = _first(said, held)
        if listed and field and not A_SOURCE.search(str(field[-1][1])):
            return None
        if how != "is" or first is None or spot is not None or listed and first[1]:
            return None
        return ask, {"list": [*head, *way], "field": field or first[1], "at": 0, "holds": False, "expected": str(first[0])}
    value, place = _expected(said, held), way[spot][1]
    field = way[spot + 1:]
    if value is None or not isinstance(place, int) or place < 0 or place > 9 or field and not A_SOURCE.search(str(field[-1][1])) and type(field[-1][1]) is not int:
        return None
    if how == "holds" and not isinstance(value, str) or how == "is" and isinstance(value, int) and not field:
        return None
    return ask, {"list": [*head, *way[:spot]], "field": field, "at": place, "holds": how == "holds", "expected": str(value)}


# --- From a test to a search of its own -------------------------------------------------------------------------------


def _touches(step: ast.AST, wanted: set[str]) -> bool:
    """Whether a step changes one of these: store.add(...), or fill(store, documents)."""
    for call in ast.walk(step):
        if isinstance(call, ast.Call):
            name = getattr(call.func, "attr", getattr(call.func, "id", ""))
            root = getattr(_path(call.func)[0], "id", "")
            if FILLS.match(name) and (root in wanted and isinstance(call.func, ast.Attribute) or any(getattr(arg, "id", "") in wanted for arg in call.args)):
                return True
    return False


def _slice(steps: list, wanted: set[str]) -> list[ast.stmt] | None:
    """The steps that these names depend on, and nothing else of the test. None when one of them is not there."""
    kept: list[ast.stmt] = []
    wanted = {name for name in wanted if not hasattr(builtins, name)}
    top: list = []
    for step in reversed(steps):
        if isinstance(step, tuple):
            if step[0] == "missing" and step[1] in wanted:
                return None
            if step[0] == "outside":
                top.append(step[1])
            continue
        if isinstance(step, (ast.Assert, ast.Return, ast.Global, ast.Pass)):
            continue
        bound = _binds(step)
        if bound & wanted or not isinstance(step, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and _touches(step, wanted):
            if PRETEND.search(ast.unparse(step)):
                return None
            kept.append(step)
            if not isinstance(step, (ast.If, ast.For, ast.While)):  # Those may not bind it, so an earlier one counts too.
                wanted -= bound
            wanted |= {name for name in names(step) if not hasattr(builtins, name)}
    for file in top:  # A fixture from conftest.py uses what is at the top of that file.
        for step in reversed(file.top):
            if _binds(step) & wanted:
                kept.append(step)
                wanted -= _binds(step)
                wanted |= {name for name in names(step) if not hasattr(builtins, name)}
    return None if wanted - {"asyncio"} else kept[::-1]


def _trim(step: ast.stmt, used: set[str]) -> ast.stmt | None:
    """An import with only the names that are used."""
    if not isinstance(step, (ast.Import, ast.ImportFrom)):
        return step
    kept = [name for name in step.names if (name.asname or name.name.partition(".")[0]) in used]
    return (ast.ImportFrom(step.module, kept, 0) if isinstance(step, ast.ImportFrom) else ast.Import(kept)) if kept else None


def _recipes(file: File, known: set[str]) -> list[dict]:
    found = []
    modules = {name for step in file.top if isinstance(step, ast.Import) for name in _binds(step)}
    for test, owner in file.tests:
        if not _calls(test, known):
            continue
        text = ast.unparse(test)
        for row in _rows(test):
            steps = file.steps(test, owner, row, set(), [0, set()])
            if steps is None:
                continue
            held: dict[str, ast.expr] = {}
            made: dict[str, str] = {}
            ways: dict[str, tuple] = {}
            asks: list[dict] = []
            for step in [*file.top, *steps]:
                if isinstance(step, tuple):
                    continue
                now = _asks(step, held, made, known, modules)
                for ask in now:
                    ask["at"] = next(i for i, one in enumerate(steps) if one is step) if any(one is step for one in steps) else 0
                    ask["labels"] = []
                asks += now
                for claim in _claims(step):
                    about = _label(claim, ways, asks, held)
                    if about:
                        about[0]["labels"].append(about[1])
                if isinstance(step, (ast.Assign, ast.AnnAssign)) and step.value is not None:
                    target = step.targets[0] if isinstance(step, ast.Assign) else step.target
                    root, way = _path(step.value)
                    if isinstance(root, ast.Call) and ast.unparse(root.func) == "asyncio.run" and root.args:
                        root = root.args[0]
                    for name in _binds(step):
                        held.pop(name, None)
                        made.pop(name, None)
                        ways.pop(name, None)
                    if isinstance(target, ast.Name):
                        held[target.id] = step.value
                        made[target.id] = ast.unparse(step.value)[:400]
                        inner = next((part for part in ast.walk(step.value) if isinstance(part, ast.Name) and part.id in made and part.id != target.id), None)
                        made[target.id] += " " + made.get(getattr(inner, "id", ""), "")[:200]
                        about = next((one for one in now if one["call"] is root), None)
                        if about:
                            ways[target.id] = (about, way)
                        elif isinstance(root, ast.Name) and root.id in ways:
                            ways[target.id] = (ways[root.id][0], [*ways[root.id][1], *way])
            for ask in asks:
                before = [*file.top, *steps[: ask["at"]]]
                kept = _slice(before, names(ask["new"]) - {"question"})
                if kept is None:
                    continue
                used = {name for step in kept if not isinstance(step, (ast.Import, ast.ImportFrom)) for name in names(step) | _binds(step)} | names(ask["new"])
                kept = [one for step in kept if (one := _trim(step, used)) is not None]
                lines, call = [], ast.unparse(ask["new"])
                for step in kept:
                    lines.append((isinstance(step, (ast.Import, ast.ImportFrom)), ast.unparse(ast.fix_missing_locations(step))))
                imports = sorted({line for is_import, line in lines if is_import and not line.startswith("from __future__")})
                setup = [line for is_import, line in lines if not is_import]
                wait = "asyncio.run(" in "\n".join(setup)
                if any(isinstance(part, ast.Call) and ast.unparse(part.func) == "asyncio.run" and part.args and part.args[0] is ask["call"]
                       for step in steps if not isinstance(step, tuple) for part in ast.walk(step)):
                    call, wait = f"asyncio.run({call})", True
                if not setup or sum(line.count("\n") + 1 for line in setup) > MOST_LINES or PRETEND.search(call):
                    continue
                place = f"{file.path.relative_to(file.root).as_posix()}:{test.lineno}"  # type: ignore[attr-defined]
                found.append({
                    "imports": ["import asyncio"] * wait + [line for line in imports if line != "import asyncio"], "setup": setup, "call": call,
                    "question": ask["question"], "labels": ask["labels"], "batch": ask["batch"], "limit": ask["limit"], "method": ask["method"],
                    "by": ask["by"], "pretends": bool(PRETEND.search(text)), "from": place, "test": f"{owner.name + '.' if owner else ''}{test.name}",  # type: ignore[attr-defined]
                    "steps": [step for step in kept if isinstance(step, (ast.Import, ast.ImportFrom))]})
    return found


def _bases(steps: list, path: Path, root: Path, places: dict[str, list[Path]], homes: set[Path]) -> list[Path] | None:
    """The folders that have to be on the path for these imports, when they are of the same part of the repository as the test."""
    home = next((folder for folder in path.parents if folder in homes or folder == root), root)
    found = []
    for step in steps:
        for module in [step.module] if isinstance(step, ast.ImportFrom) else [name.name for name in step.names]:
            for place in places.get(module or "", ()):
                if place.is_relative_to(home) and place not in found:
                    found.append(place)
                    break
    return found or None


class Absent:
    """The packages that a piece of the project imports and this Python does not have. Nothing is imported to find out."""

    def __init__(self, root: Path, places: dict[str, list[Path]]) -> None:
        self.root, self.places = root, places
        self.trees: dict[Path, list] = {}
        self.here: dict[str, bool] = {}

    def _modules(self, tree: ast.AST) -> list[str]:
        return [name for step in getattr(tree, "body", []) if isinstance(step, (ast.Import, ast.ImportFrom)) and not getattr(step, "level", 0)
                for name in ([step.module or ""] if isinstance(step, ast.ImportFrom) else [one.name for one in step.names])]

    def _near(self, path: Path, tree: ast.Module) -> list[Path]:
        """The files that its relative imports name."""
        found = []
        for step in tree.body:
            if isinstance(step, ast.ImportFrom) and step.level:
                folder = path.parents[step.level - 1].joinpath(*(step.module or "").split(".")) if step.module else path.parents[step.level - 1]
                found += [folder.with_suffix(".py"), folder / "__init__.py", *(folder / f"{name.name}.py" for name in step.names)]
        return found

    def _found(self, top: str):
        try:
            return "built in" if top in sys.stdlib_module_names else importlib.util.find_spec(top)
        except (ImportError, ValueError):
            return None

    def _inside(self, name: str) -> bool:
        """Several packages can share one name, as llama_index does. Whether one of the installed ones has this part."""
        top, *parts = name.split(".")
        spec = self._found(top)
        if not parts or getattr(spec, "origin", "") is not None or not getattr(spec, "submodule_search_locations", None):
            return True
        return any(part.is_dir() or part.with_suffix(".py").is_file() for place in spec.submodule_search_locations for part in [Path(place, *parts[:2])])

    def of(self, steps: list, bases: list[Path]) -> list[str]:
        todo, done, missing = [name for step in steps for name in self._modules(ast.Module([step], []))], set(), []
        while todo and len(done) < 400:
            name = todo.pop()
            if isinstance(name, Path):
                path = name
            else:
                base = next((base for base in self.places.get(name, ()) if base in bases), None)
                if base is None:
                    top = name.partition(".")[0]
                    if top not in self.here:
                        self.here[top] = self._found(top) is not None
                    if top and not self.here[top] and top not in missing and not any(base in bases for base in self.places.get(top, ())):
                        missing.append(top)
                    elif top and self.here[top] and name not in self.here:
                        self.here[name] = self._inside(name)
                    if not self.here.get(name, True) and name not in missing:
                        missing.append(name)
                    continue
                path = base.joinpath(*name.split("."))
                path = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
            if path in done or not path.is_file():
                continue
            done.add(path)
            if path not in self.trees and (tree := _parsed(path)):
                self.trees[path] = [*self._modules(tree), *self._near(path, tree)]
            todo += self.trees.get(path, [])
        return missing


def written(path: Path) -> list[list[dict]]:
    """The cases of parametrize, and the lists of dicts, that a test file writes out."""
    from .start import _written
    return _written(path)


def recipes(root: Path, files: list[Path], known: set[str], most: int = 400) -> list[dict]:
    """Every search that the project's own tests build and ask, with its questions, the most useful one first.

    known: the methods that already look like a search in the code of the project.
    """
    code = [path for path in files if path.suffix == ".py"]
    test = [path for path in code if re.match(r"test_|.*_test$|tests$", path.stem)]
    asks = re.compile(rf"\.({'|'.join(sorted({*GENERIC, *map(re.escape, known)}))}|\w*(?:retriev|search|similar|lookup|query|recommend)\w*)\(")
    texts = {}
    for path in test:
        try:
            text = path.read_text(encoding="utf8")
        except (OSError, ValueError):
            continue
        if len(text) < 1_000_000 and asks.search(text) and re.search(r"retriev|search|bm25|vector|index", text, re.I):
            texts[path] = text
    if len(texts) > most:  # Unit tests say more here than the ones that need a service.
        texts = dict(sorted(texts.items(), key=lambda pair: ("integration" in pair[0].as_posix(), pair[0]))[:most])
    places: dict[str, list[Path]] = {}  # How a module can be imported, and from which folder.
    for path in code:
        parts = path.relative_to(root).with_suffix("").parts
        parts = parts[:-1] if parts[-1] == "__init__" else parts
        for at in range(len(parts)):
            places.setdefault(".".join(parts[at:]), []).append(root.joinpath(*parts[:at]))
    homes = {path.parent for path in files if path.name in ("pyproject.toml", "setup.py", "requirements.txt")}
    shared: dict[Path, dict] = {}

    def fixtures(folder: Path) -> dict:
        if folder not in shared:
            above = fixtures(folder.parent) if folder != root and folder.is_relative_to(root) else {}
            near = folder / "conftest.py"
            shared[folder] = File(near, root, above).fixtures if near.exists() else above
        return shared[folder]

    gc.disable()  # As in find_searches: many small objects that all stay.
    try:
        return _read_all(root, texts, known, places, homes, fixtures)
    finally:
        gc.enable()


def _read_all(root: Path, texts: dict[Path, str], known: set[str], places: dict, homes: set[Path], fixtures) -> list[dict]:
    every = []
    absent, until = Absent(root, places), time.monotonic() + SECONDS
    for path in texts:
        if time.monotonic() > until:
            print(f"  I read your tests for {SECONDS} seconds and stopped there")
            break
        file = File(path, root, fixtures(path.parent))
        try:
            here = _recipes(file, known)
        except RecursionError:
            continue
        for one in here:
            steps = one.pop("steps")
            bases = _bases(steps, path, root, places, homes)
            if bases:  # A test that imports nothing of the project does not test it.
                every.append({**one, "bases": bases, "absent": absent.of(steps, bases)})
    # A question of another test, with the source that it asserts. It counts only where this search finds that same source.
    pool: dict[Path, dict[str, tuple[str, bool]]] = {}
    for one in every:
        for label in one["labels"][:1]:
            pool.setdefault(one["bases"][0], {}).setdefault(one["question"], (label["expected"], label["holds"]))
    for path in texts:
        near = next((base for base in pool if path.is_relative_to(base)), None)
        for rows in written(path) if near else ():
            for row in rows[:MOST_ROWS]:
                question = next((row[key] for key in ASKED if isinstance(row.get(key), str)), None)
                other = [value for key, value in row.items() if key not in ASKED and isinstance(value, str)]
                if question and len(other) == 1 and not NOT_A_QUESTION.search(question):
                    pool[near].setdefault(question, (other[0], False))  # type: ignore[index]
    groups: dict[tuple, dict] = {}
    for one in every:
        key = (tuple(one["imports"]), tuple(one["setup"]), one["call"])
        # The same search with another limit is the same search.
        key = (*key[:2], re.sub(rf"\b({'|'.join(LIMITS)})=\d+", r"\1=0", key[2]))
        group = groups.setdefault(key, {**{name: one[name] for name in ("imports", "setup", "call", "bases", "batch", "method", "by", "from", "test", "pretends", "absent")}, "asks": []})
        label = next(iter(one["labels"]), None)
        if all(ask["question"] != one["question"] or not ask["label"] and label for ask in group["asks"]):
            group["asks"] = [ask for ask in group["asks"] if ask["question"] != one["question"]]
            group["asks"].append({"question": one["question"], "label": label, "from": one["from"], "test": one["test"]})
    for group in groups.values():
        ways = Counter(json.dumps([ask["label"]["list"], ask["label"]["field"]]) for ask in group["asks"] if ask["label"])
        way = ways.most_common(1)[0][0] if ways else None
        group["way"] = json.loads(way) if way else None
        group["asks"] = [ask for ask in group["asks"] if not ask["label"] or json.dumps([ask["label"]["list"], ask["label"]["field"]]) == way]
        group["labeled"] = sum(bool(ask["label"]) for ask in group["asks"])
        group["k"] = max((ask["label"]["at"] + 1 for ask in group["asks"] if ask["label"]), default=None)
        group["service"] = bool(SERVICE.search("\n".join(group["setup"])))
        group["pool"] = pool.get(group["bases"][0], {})
    return sorted(groups.values(), key=lambda one: (
        one["pretends"], one["service"], -one["labeled"], "integration" in one["from"], -sum(len(ask["question"].split()) > 1 for ask in one["asks"]), -len(one["asks"]),
        sum(map(len, one["setup"])), one["from"]))


FILE = '''"""How memora-checks asks your search a question. Yours to edit: init never writes it again."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
{paths}
{imports}

K = {k}  # {why}

# Taken from your own test: {test}, in {place}
# It searches the documents of that test. Point it at your real ones when you want to check those.
{setup}


def search(question):
    """Return the source of each result, best first. Use names that survive a rebuild of the index."""
    found = {call}
    return {ids}
'''


def write(recipe: dict, root: Path, k: int | None = None, reading: tuple[str, str, str] | None = None) -> str:
    """The code of retrieval-check/search.py for this recipe. Without a way to read the results, it returns them as they are."""
    ids, call = "found", recipe["call"]
    limit = max(recipe["k"] or 5, k or 0, 10)
    if not recipe.get("as_asked"):
        call = re.sub(rf"\b({'|'.join(LIMITS)})=\d+", rf"\1={limit}", call)
    if recipe["way"]:
        at, field = recipe["way"]
        hits, hit = f"found{_code(at)}", f"hit{_code(field)}"
        ids = f"list(dict.fromkeys(\" \".join(str({hit}).split())[:80] for hit in {hits}))"
    elif reading:
        ids = f"list(dict.fromkeys({reading[1]} for hit in {reading[0]}))"
    elif recipe["batch"]:
        ids = "found[0]"
    folders = [base for base in recipe["bases"] if base != root] or [root]
    paths = "\n".join("sys.path.insert(0, str(ROOT" + "".join(f" / {json.dumps(part)}" for part in base.relative_to(root).parts) + "))" for base in reversed(folders))
    why = "how many results your tests look at to find each source" if recipe["k"] and not k else "how many results reach your model"
    return FILE.format(paths=paths, imports="\n".join(recipe["imports"]), k=k or recipe["k"] or 5, why=why, test=recipe["test"], place=recipe["from"],
                       setup="\n".join(recipe["setup"]), call=call, ids=ids)


def source(top: list[str], expected: str, holds: bool) -> str | None:
    """The result that a test expects, as search.py names it. holds: the test only says a part of it."""
    said = " ".join(expected.split())
    return next((name for name in top if (said in name if holds else name == said[:80])), None)
