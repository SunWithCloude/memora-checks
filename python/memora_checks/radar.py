# SPDX-License-Identifier: Apache-2.0
"""Say if a project uses a library version with a fault that the Memora Radar proved. Standard library only.

memora-checks radar                    read the versions and the code of this folder
memora-checks radar --since main       only what this change brings, compared with another commit
memora-checks radar --latest           with the list of faults of today, from memora.services
memora-checks radar --index PATH       look inside a LanceDB database, without changing it

It needs no questions, no account and no key. It reads files and git, runs none of the project's code and, without
--latest, connects to nothing. A version alone does not prove that a project is affected, so it says which of these it is: AFFECTED, seen in
its own database; CHECK, it can happen here; RUN ONCE, its own code
fixes it the next time it makes the index; NOT AFFECTED, with the reason; or CAN'T TELL.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import warnings
from pathlib import Path, PurePosixPath

LIST = Path(__file__).with_name("faults.json")
PAGE = "https://memora.services/radar"
TODAY = "https://memora.services/radar.json"
AFFECTED, CHECK, AGAIN, NOTE, FINE, UNKNOWN = "affected", "check", "again", "note", "fine", "unknown"
SKIP = {"node_modules", "site-packages", "vendor", "third_party", "dist", "build", "target", "__pycache__", "venv", "env"}
ASIDE = re.compile(r"(^|/)(tests?|__tests__|examples?|docs?|benchmarks?|fixtures?|samples?|e2e|notebooks?)/|(^|/)(test_[^/]*|conftest)\.py$|[._](test|spec)\.[a-z]+$")
LOCKS = re.compile(r"(^|/)(uv\.lock|poetry\.lock|pdm\.lock|pylock[^/]*\.toml|Pipfile\.lock|package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lock)$")
ASKS = re.compile(r"(^|/)(pyproject\.toml|setup\.py|setup\.cfg|Pipfile|[^/]*requirements[^/]*\.(txt|in)|requirements/[^/]+\.(txt|in)|constraints[^/]*\.txt|environment[^/]*\.ya?ml|package\.json|pnpm-workspace\.yaml|Dockerfile[^/]*)$")
CODE = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
HISTORY = ("*.lock", "pylock*.toml", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "*requirements*.txt", "*requirements*.in", "requirements/*.txt",
           "requirements/*.in", "environment*.y*ml", "package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "pnpm-workspace.yaml")
MOST_BYTES, MOST_FILES, MOST_COMMITS = 30_000_000, 40_000, 400


class Stop(Exception):
    """Something the person has to change."""


# --- The list of faults ------------------------------------------------------------------------------------------------


def download() -> dict:
    """The list of today. It asks for one public file and sends nothing about the project."""
    import urllib.request

    asked = urllib.request.Request(os.environ.get("RADAR_LIST") or TODAY, headers={"User-Agent": "memora-radar"})
    with urllib.request.urlopen(asked, timeout=15) as answer:
        return read_list(answer.read(2_000_000).decode("utf8"))


def _plain(value: object, most: int = 700) -> bool:
    return isinstance(value, str) and 0 < len(value) <= most and value.isprintable() and not re.search(r"[<>`\[\]@|]|&\w+;", value)


def read_list(raw: str) -> dict:
    """The list, checked field by field, because it can also come from the network. It is only data: nothing in it is run."""
    data = json.loads(raw)
    names = lambda value: isinstance(value, list) and len(value) < 500 and all(isinstance(x, str) and len(x) < 60 for x in value)
    version = lambda value: isinstance(value, str) and bool(re.fullmatch(r"\d{1,6}(\.\d{1,6}){1,3}", value))
    package = lambda name: isinstance(name, str) and bool(re.fullmatch(r"(pypi:[a-z0-9-]+|npm:(@[a-z0-9-]+/)?[a-z0-9.-]+)", name))
    good = isinstance(data, dict) and data.get("format") == "memora-radar" and data.get("version") == 1
    good = good and isinstance(data.get("updated"), str) and bool(re.fullmatch(r"\d{4}-\d\d-\d\d", data["updated"]))
    for part in ("tested", "releases"):
        good = good and isinstance(data.get(part), dict) and all(package(k) and names(v) and all(map(version, v)) for k, v in data[part].items())
    if not good or not isinstance(data.get("faults"), list) or len(data["faults"]) > 200:
        raise ValueError("This is not a list of the Memora Radar.")
    for fault in data["faults"]:
        language = fault.get("language", {})
        if not (re.fullmatch(r"[a-z0-9-]{3,60}", fault["id"]) and fault["level"] in ("check", "note") and isinstance(fault["saved"], bool)
                and all(_plain(fault[name]) for name in ("title", "what"))
                and all(_plain(fault["fix"].get(name.partition(":")[0])) for name in fault["packages"])
                and re.fullmatch(r"https://(memora\.services|github\.com)/[\w./#-]*", fault["proof"])
                and all(names(fault[name]) for name in ("uses", "asks", "makes", "off", "words"))
                and names(language.get("affected", [])) and names(language.get("clean", []))
                and fault["packages"] and all(package(k) and version(v["since"]) and re.fullmatch(r"\d{4}-\d\d-\d\d", v["out"]) and version(v.get("fixed", v["since"])) and version(v.get("saved_from", v["since"]))
                                              for k, v in fault["packages"].items())):
            raise ValueError("The Memora Radar list has a fault that this version cannot read.")
    data["more"] = _read_more(data.get("more"), names, version, package)
    return data


def _read_more(more: object, names, version, package) -> dict:
    """The faults that are found by what the code calls. They travel apart, because versions before this one would misread them.

    One that is written in a way that this version does not know is left out, so that the list can grow without stopping anybody."""
    out = {"releases": {}, "faults": []}
    if not isinstance(more, dict) or not isinstance(more.get("releases"), dict) or not isinstance(more.get("faults"), list):
        return out
    out["releases"] = {k: v for k, v in more["releases"].items() if package(k) and names(v) and all(map(version, v))}
    known = {"id", "level", "title", "what", "part", "packages", "fix", "proof", "calls", "given", "needs", "apart", "otherwise", "unless", "unsure", "index"}
    call = lambda x: isinstance(x, str) and bool(re.fullmatch(r"\w{1,60}:\w{1,60}", x))
    for fault in more["faults"][:300]:
        try:
            good = (set(fault) <= known and re.fullmatch(r"[a-z0-9-]{3,60}", fault["id"]) and fault["level"] in ("check", "note")
                    and all(_plain(fault[name]) for name in ("title", "what", "part")) and re.fullmatch(r"https://github\.com/[\w./#-]*", fault["proof"])
                    and fault["packages"] and all(package(k) and k in out["releases"] and version(v["since"]) and version(v.get("fixed", v["since"])) and _plain(fault["fix"][k.partition(":")[0]])
                                                  for k, v in fault["packages"].items())
                    and ("index" in fault) != ("calls" in fault) and all(names(fault["index"][x]) for x in (("uses", "asks", "makes", "avoid") if "index" in fault else ()))
                    and all(call(k) and (v is None or names(v)) for k, v in fault.get("calls", {}).items())
                    and all(re.fullmatch(r"\w{1,60}", k) and names(v) for k, v in fault.get("given", {}).items())
                    and all(names(x) for x in fault.get("needs", [])) and names(fault.get("unless", [])) and names(fault.get("apart", []))
                    and fault.get("otherwise", FINE) == FINE and all(map(call, fault.get("unsure", []))))
        except (KeyError, TypeError, AttributeError):
            good = False
        if good:
            out["faults"].append({**fault, **fault["index"], "saved": False, "off": [], "language": {}, "words": []} if "index" in fault else fault)
    return out


# --- Versions -----------------------------------------------------------------------------------------------------------


def _key(version: str) -> tuple[int, ...]:
    numbers = [int(x) for x in re.findall(r"\d+", re.split(r"[-+a-zA-Z]", version, maxsplit=1)[0])][:4]
    return tuple(numbers + [0] * (4 - len(numbers)))


def _allows(spec: str, version: str) -> bool | None:
    """Whether a range of pip, Poetry or npm allows a version. None when it is not written as one of those."""
    spec = spec.split(";")[0].strip().strip("()")
    if spec in ("", "*", "latest", "x"):
        return True
    if "||" in spec:
        parts = [_allows(part, version) for part in spec.split("||")]
        return None if None in parts else any(parts)
    if hyphen := re.fullmatch(r"v?([\d.]+)\s+-\s+v?([\d.]+)", spec):
        return _key(hyphen[1]) <= _key(version) <= _key(hyphen[2])
    clauses = re.findall(r"(===|~=|==|!=|>=|<=|>|<|\^|~|=)?\s*v?(\d+(?:\.(?:\d+|\*|x))*(?:[-.]?(?:a|b|rc|alpha|beta|dev|post)[\w.-]*)?)", spec)
    if not clauses or re.sub(r"(===|~=|==|!=|>=|<=|>|<|\^|~|=)?\s*v?\d+(?:\.(?:\d+|\*|x))*(?:[-.]?(?:a|b|rc|alpha|beta|dev|post)[\w.-]*)?", "", spec).strip(" ,"):
        return None
    now = _key(version)
    for sign, asked in clauses:
        exact, parts = _key(asked), [x for x in re.split(r"[.-]", asked) if x.isdigit()]
        star = "*" in asked or "x" in asked
        if star or (sign in ("", "=") and len(parts) < 3 and len(clauses) == 1 and "." not in asked[len(".".join(parts)):]):
            same = now[:len(parts)] == exact[:len(parts)]
            good = not same if sign == "!=" else same
        elif sign in ("", "=", "==", "==="):
            good = now == exact
        elif sign == "~=":
            good = now >= exact and now[:len(parts) - 1] == exact[:len(parts) - 1]
        elif sign == "^":
            first = next((i for i, x in enumerate(parts) if int(x)), len(parts) - 1)
            good = now >= exact and now[:first + 1] == exact[:first + 1]
        elif sign == "~":
            keep = min(2, len(parts))
            good = now >= exact and now[:keep] == exact[:keep]
        else:
            good = {">=": now >= exact, "<=": now <= exact, ">": now > exact, "<": now < exact, "!=": now != exact}[sign]
        if not good:
            return False
    return True


def versions_in(name: str, text: str, package: str) -> list[tuple[str, bool]]:
    """What a file says of a package: a version of a lock file (True) or a range (False)."""
    system, _, wanted = package.partition(":")
    file, word = PurePosixPath(name).name, re.escape(wanted)
    if system == "pypi":
        word = r"[-_.]+".join(re.escape(x) for x in wanted.split("-"))
        if file in ("uv.lock", "poetry.lock", "pdm.lock") or file.startswith("pylock"):
            return [(x, True) for x in re.findall(rf'\[\[packages?\]\]\s*\nname = "{word}"\s*\nversion = "([^"]+)"', text, re.I)]
        if file == "Pipfile.lock":
            return [(x, True) for x in re.findall(rf'"{word}": \{{[^{{}}]*?"version": "==([^"]+)"', text, re.I)]
        extra = r"(?:\[[\w\s,.-]*\])?"
        if file.endswith((".txt", ".in")):
            found = re.findall(rf"^[ \t]*{word}{extra}[ \t]*((?:[<>=~!][^#;\\\n]*)?)[ \t]*(?:[#;\\].*)?$", text, re.I | re.M)
        elif file.startswith("environment"):
            found = re.findall(rf"^\s*-\s*['\"]?{word}{extra}\s*([<>=~!][^#'\"\n]*)?['\"]?\s*(?:#.*)?$", text, re.I | re.M)
            found = [re.sub(r"^=([\d.]+)=\w+$", r"==\1", x) for x in found]  # conda also writes the build.
        elif file.startswith("Dockerfile"):
            found = re.findall(rf"(?<![\w./-]){word}{extra}(==[\d.]+)", text, re.I)
        elif file in ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile"):
            text = re.sub(r"^\s*#.*$|^\s*keywords\s*=\s*\[[^\]]*\]", "", text, flags=re.M)
            found = re.findall(rf"[\"']{word}{extra}\s*(?:\(?([<>=~!^][^\"']*?)\)?)?(?:;[^\"']*)?[\"']\s*[,\]\)\n]", text, re.I)
            found += re.findall(rf"^\s*[\"']?{word}[\"']?\s*=\s*[\"']([^\"']+)[\"']", text, re.I | re.M)
            found += re.findall(rf"^\s*[\"']?{word}[\"']?\s*=\s*\{{[^}}\n]*version\s*=\s*[\"']([^\"']+)[\"']", text, re.I | re.M)
            if file == "setup.cfg":
                found += re.findall(rf"^\s+{word}{extra}\s*([<>=~!][^#;\n]*)?$", text, re.I | re.M)
        else:
            return []
    else:
        if file in ("package-lock.json", "npm-shrinkwrap.json"):
            return [(x, True) for x in re.findall(rf'"(?:[^"]*node_modules/)?{word}": \{{\s*"version": "([^"]+)"', text)]
        if file == "pnpm-lock.yaml":
            return [(x, True) for x in dict.fromkeys(re.findall(rf"^\s+'?/?{word}[@/](\d[^('\":\s]*)", text, re.M))]
        if file == "yarn.lock":
            return [(x, True) for x in re.findall(rf'^"?{word}@[^\n]*:\n\s+version:? "?([^"\n]+)"?', text, re.M)]
        if file == "bun.lock":
            return [(x, True) for x in dict.fromkeys(re.findall(rf'\["{word}@(\d[^"]*)"', text))]
        if file not in ("package.json", "pnpm-workspace.yaml"):
            return []
        found = [x for x in re.findall(rf"""^\s*['"]?{word}['"]?\s*:\s*['"]?([^'"\n,#]+)""", text, re.M) if not x.startswith(("catalog:", "workspace:"))]
    found = [x.partition(" --")[0] for x in found if not re.fullmatch(r"[A-Za-z_][\w.]*:[\w.]+", x)]  # Without the hashes of pip, nor an entry point with the name of the library.
    return [(re.sub(r"\s+", " ", x).strip(" ,"), False) for x in dict.fromkeys(found)]


# --- Files and git -----------------------------------------------------------------------------------------------------


def git(root: Path, *args: str, wait: int = 90) -> str | None:
    try:
        done = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(root), *args], capture_output=True, timeout=wait,
                              env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf8", "replace") if done.returncode == 0 else None


def _wanted(name: str) -> bool:
    folders = PurePosixPath(name).parts[:-1]
    return not any(x in SKIP or (x.startswith(".") and x not in (".", "..")) for x in folders)


class Tree:
    """The files of the folder as they are now, or as they were in a commit."""

    def __init__(self, root: Path, commit: str = "") -> None:
        self.root, self.commit, self._texts, self.modules, self._python, self._asked, self._naming = root, commit, {}, {}, None, None, {}
        if commit:
            names = (git(root, "ls-tree", "-r", "--name-only", commit, ".") or "").splitlines()
        else:
            names = (git(root, "ls-files", "--cached", "--others", "--exclude-standard") or "").splitlines()
            if not names:
                for folder, inside, files in os.walk(root):
                    inside[:] = [x for x in inside if x not in SKIP and not x.startswith(".")]
                    names += [(Path(folder) / x).relative_to(root).as_posix() for x in files]
                    if len(names) > MOST_FILES * 5:
                        break
        self.names = [x for x in dict.fromkeys(names) if _wanted(x)]
        self.all = set(self.names)

    def text(self, name: str) -> str:
        if name not in self._texts:
            text = ""
            if self.commit:
                text = git(self.root, "show", f"{self.commit}:./{name}") or ""
            else:
                path = self.root / name
                try:
                    if path.is_file() and not path.is_symlink() and path.stat().st_size <= MOST_BYTES:
                        text = path.read_text(encoding="utf8", errors="replace")
                except OSError:
                    pass
            self._texts[name] = text.replace("\r\n", "\n")
        return self._texts[name]

    def asked(self) -> list[tuple[str, str]]:
        """The files that say which versions the project uses, with their text in lower case."""
        if self._asked is None:
            self._asked = [(x, self.text(x).lower()) for x in self.names if LOCKS.search(x) or ASKS.search(x)]
        return self._asked

    def naming(self, words: list[str]) -> set[str]:
        """The files that have one of these words. In a commit git finds them, because reading each file there is slow."""
        if not self.commit:
            return self.all
        key = tuple(sorted(words))
        if key not in self._naming:
            found = git(self.root, "grep", "-l", "-i", "-F", *[y for x in key for y in ("-e", x)], self.commit, "--", ".") or ""
            self._naming[key] = {x.partition(":")[2] for x in found.splitlines()}
        return self._naming[key]

    def python(self) -> list[str]:
        """The Python files that run, without tests, examples and documents."""
        if self._python is None:
            self._python = [x for x in self.names if x.endswith(".py") and not ASIDE.search(x)][:MOST_FILES]
        return self._python

    def versions(self, package: str) -> list[dict]:
        """Where the project says which version it uses. A lock file wins over the ranges next to it or under it."""
        found, words = [], package.partition(":")[2].split("-")
        for name, small in self.asked():
            if all(x in small for x in words):  # Most files don't name it, and this is much faster than reading them.
                found += [{"file": name, "version": spec, "exact": lock or bool(re.fullmatch(r"={2,3}\s*[\d.]+", spec))}
                          for spec, lock in versions_in(name, self.text(name), package)]
        main = [x for x in found if not ASIDE.search(x["file"])] or found
        locked = [PurePosixPath(x["file"]).parent for x in main if LOCKS.search(x["file"])]
        main = [x for x in main if LOCKS.search(x["file"]) or not any(PurePosixPath(x["file"]).is_relative_to(folder) for folder in locked)]
        for item in main:
            item["version"] = item["version"].lstrip("= ") if item["exact"] else item["version"]
        return list({(x["file"], x["version"]): x for x in main}.values())


# --- What the code does --------------------------------------------------------------------------------------------------


def _arguments(text: str, start: int) -> str:
    """The text between the parentheses that open at start."""
    deep, quote, at = 0, "", start
    while at < len(text) and at - start < 4000:
        char = text[at]
        if quote:
            at += char == "\\"
            quote = "" if char == quote else quote
        elif char in "\"'`":
            quote = char
        elif char in "([{":
            deep += 1
        elif char in ")]}":
            deep -= 1
            if not deep:
                return text[start + 1:at]
        at += 1
    return text[start + 1:at]


def _calls(name: str, text: str, wanted: list[str]) -> list[tuple[str, int, int, str]]:
    """Calls to any of these functions: name, position, line and arguments. Comments, definitions and SQL are not calls."""
    lines = None
    if name.endswith(".py"):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(text)
            called = lambda f: f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            lines = {(called(x.func), x.func.end_lineno) for x in ast.walk(tree) if isinstance(x, ast.Call)}
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            pass
    found = []
    for hit in re.finditer(r"(?<![\w$])(" + "|".join(map(re.escape, sorted(wanted, key=len, reverse=True))) + r")\s*\(", text):
        line = text.count("\n", 0, hit.start()) + 1
        before = text[text.rfind("\n", 0, hit.start()) + 1:hit.start()]
        if lines is not None and (hit[1].rpartition(".")[2], line) not in lines:
            continue
        if lines is None and re.match(r"\s*(//|\*|/\*|#)|.*\s//\s", before) or re.search(r"PRAGMA\s*$|\b(def|function|class)\s+$", before, re.I):
            continue
        found.append((hit[1], hit.start(), line, _arguments(text, hit.end() - 1)))
    return found


def _long_strings(name: str, text: str) -> set[int]:
    """The lines of the docstrings and other long strings of a Python file. An example there is not code that runs."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text) if name.endswith(".py") else ast.parse("")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    return {line for x in ast.walk(tree) if isinstance(x, ast.Constant) and isinstance(x.value, str) and x.end_lineno > x.lineno
            for line in range(x.lineno, x.end_lineno + 1)}


def _set(options: list[str], text: str) -> bool:
    """One of these options is turned off, or given a list of its own."""
    return any(re.search(rf"\b{re.escape(x)}['\"]?\s*(?::\s*(?:bool|boolean)\s*)?[=:]\s*(False|false)\b", text) or
               ("ustom" in x and re.search(rf"\b{re.escape(x)}['\"]?\s*[=:]\s*(?!None|null|undefined)[\w\[]", text)) for x in options)


def usage(tree: Tree, fault: dict, engine: str) -> dict:
    """Where the code of the project makes or asks the kind of index that the fault is about."""
    makes, asks, seen = [], [], 0
    hint = [x.rpartition(".")[2] for x in (*fault["uses"], *fault["makes"])]
    naming = tree.naming([*hint, engine]) if tree.commit else tree.all
    spoken = re.compile(r"""(query_type|queryType)['"]?\s*[=:]\s*['"](%s)['"]""" % "|".join(map(re.escape, fault["asks"] or ["-"])))
    for name in tree.names:
        if not name.endswith(CODE) or ASIDE.search(name) or seen >= MOST_FILES or name not in naming or "avoid" in fault and _own(tree, name):
            continue
        seen += 1
        text = tree.text(name)
        about = engine in text.lower()
        if about and re.search(r"""(connect\w*\(\s*|\buri\s*[=:]\s*)+['"]db://""", text):
            continue  # The hosted service, which the Radar does not test.
        if not any(x in text for x in hint) and not (about and spoken.search(text)):
            continue
        builders = _calls(name, text, ["create_index", "createIndex"]) if about else []
        for call, at, line, given in _calls(name, text, fault["makes"]):
            whole = call.lower().startswith("create")
            if not whole and not about or whole and not about and re.search(r"duckdb|sqlite", text, re.I):
                continue
            if whole and not given.strip():
                continue  # A function of the project with the same name. LanceDB's needs a column.
            around = next((x for x in builders if x[1] < at < x[1] + len(x[3]) + 40), None)
            outer = given if whole else around[3] if around else "".join(x[3] for x in builders if "config" in x[3])
            loose = bool(re.search(r"\*\*\w|^\s*\w+\s*$|\.\.\.\w", given)) or any(
                re.search(rf"\b{re.escape(x)}['\"]?\s*[=:]\s*(?!True|true|False|false)[a-zA-Z_]", given) for x in fault["off"])  # Options that come from somewhere else in the file.
            remakes = re.search(r"\breplace['\"]?\s*[=:]\s*(True|true)", outer)  # Said on purpose. The default is not enough to know.
            near = text if not whole and not around else text[max(0, at - 1500):at]  # Options written apart from the call that uses them.
            guarded = re.search(r"list_indices|listIndices|list_indexes|(has_\w*index|has\w*Index|index_exists|[iI]ndexExists|probe\w*[iI]ndex)\s*\(", near)
            language = re.search(r"\blanguage['\"]?\s*[=:]\s*['\"](\w+)['\"]", given)
            makes.append({"file": name, "line": line, "off": _set(fault["off"], given) or (loose and _set(fault["off"], text)) or any(re.search(rf"\b{re.escape(x)}\s*=\s*(?!False\b)", given) for x in fault.get("avoid", [])),
                          "again": bool(remakes and not guarded), "language": language[1] if language else "",
                          "on": any(re.search(rf"\b{re.escape(x)}['\"]?\s*[=:]\s*(True|true)", given) for x in fault["off"]),
                          "loose": bool(loose or re.search(r"\blanguage['\"]?\s*[=:]\s*[^'\"\s]", given))})
        if about:
            asks += [{"file": name, "line": line} for _, _, line, _ in _calls(name, text, [x for x in fault["uses"] if x not in fault["makes"]])]
            quoted = _long_strings(name, text)
            for hit in spoken.finditer(text):
                line = text.count("\n", 0, hit.start()) + 1
                before = text[text.rfind("\n", 0, hit.start()) + 1:hit.start()]
                if line not in quoted and not re.match(r"\s*(#|//|/?\*|>>>)", before):
                    asks.append({"file": name, "line": line})
    return {"makes": makes, "asks": asks, "files": seen}


# --- What the code calls -------------------------------------------------------------------------------------------------

LETTERS = re.compile("[\u3040-\u30ff\u4e00-\u9fff\u0900-\u097f]")  # Japanese, Chinese and Hindi, the ones that the Radar measured.


LIBRARIES = {"chromadb", "docling", "haystack", "langchain", "langchain_chroma", "langchain_community", "langchain_text_splitters", "llama_index", "markitdown",
             "pypdf", "qdrant_client", "rank_bm25", "trafilatura", "unstructured", "cognee"}


def _own(tree: Tree, name: str) -> bool:
    """Whether a file belongs to one of these libraries, because the repository is the library or keeps a copy of it."""
    parts = PurePosixPath(name).parts[:-1]
    for i, part in enumerate(parts):
        if part in LIBRARIES and "/".join([*parts[:i], "__init__.py"]) not in tree.all and (len(parts) > i + 2 or "/".join([*parts[:i + 1], "__init__.py"]) in tree.all):
            return True
    return False


class Module:
    """A Python file, to know which library each name comes from. Nothing in it is run."""

    def __init__(self, text: str) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.tree = ast.parse(text)
        self.names, self.values, self.inside, named = {}, {}, {}, []
        rest = [(self.tree, None, None)]  # What to read, the function that it is in, and the call whose function it is.
        while rest:
            node, around, call = rest.pop()
            if isinstance(node, ast.Import):
                self.names |= {x.asname or x.name.partition(".")[0]: x.name if x.asname else x.name.partition(".")[0] for x in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                self.names |= {x.asname or x.name: f"{node.module}.{x.name}" for x in node.names}
            elif isinstance(node, (ast.Name, ast.Attribute)):
                self.inside[id(node)] = around
                named.append((node, call))
                while isinstance(node, ast.Attribute):
                    node = node.value
                if not isinstance(node, ast.Name):
                    rest.append((node, around, None))
                continue
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name):
                        self.values.setdefault(target.id, []).append(node.value)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                around = node
            told = isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("isinstance", "issubclass")
            for field, value in ast.iter_fields(node):
                if field in ("annotation", "returns") or told:
                    continue  # A type is not a use.
                rest += [(x, around, node if field == "func" else None) for x in (value if isinstance(value, list) else [value]) if isinstance(x, ast.AST)]
        self.uses = sorted(((origin, node, call) for node, call in named if isinstance(node.ctx, ast.Load) and (origin := self.origin(node))),
                           key=lambda x: (x[1].lineno, x[1].col_offset))

    def origin(self, node: ast.AST) -> str:
        """haystack.components.converters.DOCXToDocument is haystack:DOCXToDocument, whatever this file calls it."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name) or node.id not in self.names:
            return ""
        whole = ".".join([self.names[node.id], *reversed(parts)])
        return f"{whole.partition('.')[0]}:{whole.rpartition('.')[2]}" if "." in whole else ""

    def says(self, node: ast.AST, wanted: list[str], deep: int = 0) -> bool | None:
        """Whether a value is one of these. None when the file does not say it."""
        if isinstance(node, ast.Constant):
            return repr(node.value) in wanted
        if isinstance(node, ast.IfExp):
            both = [self.says(node.body, wanted, deep), self.says(node.orelse, wanted, deep)]
            return True if True in both else None if None in both else False
        if isinstance(node, ast.Attribute) and node.attr.isupper():
            return node.attr in wanted
        if not isinstance(node, ast.Name) or deep > 3:
            return None
        around = self.inside.get(id(node))
        if around:
            given = around.args
            told = dict(zip([x.arg for x in (*given.posonlyargs, *given.args)][::-1], given.defaults[::-1]))
            told |= {x.arg: value for x, value in zip(given.kwonlyargs, given.kw_defaults) if value}
            if node.id in {x.arg for x in (*given.posonlyargs, *given.args, *given.kwonlyargs)}:
                return self.says(told[node.id], wanted, deep + 1) or None if node.id in told else None  # Another value can come from who calls it.
        values = self.values.get(node.id, [])
        return self.says(values[0], wanted, deep + 1) if len(values) == 1 else None

    def gives(self, call: ast.Call, given: dict) -> bool | None:
        """Whether the call sets one of these arguments to one of these values."""
        answers, open_ended = [], False
        for part in call.keywords:
            if part.arg in given:
                answers.append(self.says(part.value, given[part.arg]))
            elif part.arg is None:
                values = self.values.get(part.value.id, []) if isinstance(part.value, ast.Name) else [part.value]
                inside = [y for x in values for y in self._pairs(x)] if values else []
                answers += [self.says(value, given[name]) for name, value in inside if name in given]
                open_ended = open_ended or not inside
        return True if True in answers else None if None in answers or open_ended else False

    @staticmethod
    def _pairs(node: ast.AST) -> list[tuple[str, ast.AST]]:
        if isinstance(node, ast.Dict):
            return [(key.value, value) for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant)]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
            return [(x.arg, x.value) for x in node.keywords if x.arg]
        return []


def calls(tree: Tree, fault: dict) -> dict:
    """Where the code uses the part of the library that fails: sure, or maybe when the code does not say how."""
    out = {"sure": [], "maybe": [], "other": [], "files": 0, "why": ""}
    wanted = {**fault["calls"], **{x: [] for x in fault.get("unsure", [])}}
    pairs, count = [x.split(":") for x in wanted], ["@letters"] in fault.get("needs", [])
    libraries = {library for library, _ in pairs}
    letters, out["files"] = 0, len(tree.python())
    naming = tree.naming([*libraries, *fault.get("unless", [])])
    for name in tree.python():
        if name not in naming:
            continue
        text = tree.text(name)
        if not any(library in text for library in libraries) and not count:
            continue
        if any(x in text for x in fault.get("unless", [])):
            return {**out, "sure": [], "maybe": [], "other": [], "why": f"{name} already sets what avoids it"}
        letters += count and len(LETTERS.findall(text)) >= 20
        if not any(library in text and part in text for library, part in pairs) or _own(tree, name):
            continue
        if name not in tree.modules:
            try:
                tree.modules[name] = Module(text)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                tree.modules[name] = None
        module = tree.modules[name]
        for origin, node, call in module.uses if module else []:
            if origin not in wanted:
                continue
            spot = {"file": name, "line": node.end_lineno, "name": origin.partition(":")[2], "root": origin.partition(":")[0]}
            if origin not in fault["calls"]:
                out["other"].append(spot)
                continue
            if not all(group == ["@letters"] or any(x in text for x in group) for group in fault.get("needs", [])):
                continue
            answer = module.gives(call, fault["given"]) if fault.get("given") and call else None if fault.get("given") else True
            words = fault["calls"][origin]
            if answer and (words is None or words and not any(x in text for x in words) or any(x in text for x in fault.get("apart", []))):
                answer, spot["kind"] = False if "otherwise" in fault else None, True
            if answer is not False:
                out["sure" if answer else "maybe"].append(spot)
    if count and not tree.commit and letters * 10 < out["files"]:
        out.update(sure=[], maybe=[], why="the texts in this code are not in Chinese, Japanese or Hindi")
    return out


def _rules(name: str, states: list[tuple[dict, bool | None]]) -> dict | None:
    """The version that a file runs with, if it has the fault: the one said in the nearest folder above it. With none above, all have to have it."""
    above = [(len(folder.parts), x, bad) for x, bad in states if PurePosixPath(name).is_relative_to(folder := PurePosixPath(x["file"]).parent)]
    near = [(x, bad) for deep, x, bad in above if deep == max(above, key=lambda y: y[0])[0]] or (states if all(bad for _, bad in states) else [])
    near = [(x, bad) for x, bad in near if x["exact"]] or near
    return next((x for x, bad in near if bad), None)


def judge_more(tree: Tree, fault: dict, package: str, places: list[dict], releases: list[str], base: Tree | None = None) -> dict | None:
    """The state of one of the faults that travel apart. None when the project has nothing to do with the library."""
    if "index" not in fault:
        out = _judge_calls(tree, fault, package, places, releases)
    elif not places:
        return None
    elif not any(_bad(fault["packages"][package], x, releases)[0] is not False for x in places):
        out = {"id": fault["id"], "package": package, "title": fault["title"], "fix": "", "level": fault["level"], "at": [], "new": False, "state": FINE, "why": "This version does not have it."}
    else:
        out = judge(tree, fault, package, places, releases)
    if base is not None and out and out["state"] in (CHECK, NOTE):
        before = judge_more(base, fault, package, base.versions(package), releases)
        out["new"] = before is None or before["state"] not in (CHECK, NOTE)
        out["why"] = ("This change brings it. " if out["new"] else "It was already here before this change. ") + out["why"]
    return out and {**out, "more": True}


def _judge_calls(tree: Tree, fault: dict, package: str, places: list[dict], releases: list[str]) -> dict | None:
    spec, module = fault["packages"][package], package.partition(":")[2].replace("-", "_")
    out = {"id": fault["id"], "package": package, "title": fault["title"], "fix": fault["fix"][package.partition(":")[0]],
           "level": fault["level"], "at": [], "new": False}
    say = lambda state, why, **more: {**out, "state": state, "why": why, **more}
    fits = lambda x: x["exact"] or any(_allows(x["version"], v) is not False for v in releases)
    states = [(x, _bad(spec, x, releases)[0] if fits(x) else False) for x in places]
    hit = [x for x, bad in states if bad]
    if not places:
        if "fixed" in spec or spec["since"] != releases[0]:
            return None  # Nothing says which version it is, and some versions do not have the fault.
    elif not hit:
        strange = next((x for x, bad in states if bad is None), None)
        return say(UNKNOWN, f"I could not read which version {strange['version']!r} in {strange['file']} means.") if strange else say(FINE, "This version does not have it.")
    used = calls(tree, fault)
    if not places:
        used = {**used, **{x: [y for y in used[x] if y["root"] == module] for x in ("sure", "maybe", "other")}}
        if not used["sure"] and not used["maybe"]:
            return None
    if hit and len(places) > 1:
        used = {**used, **{x: [{**y, "place": z} for y in used[x] if (z := _rules(y["file"], states))] for x in ("sure", "maybe", "other")}}
    found = used["sure"] or used["maybe"] or used["other"]
    if not found:
        return say(FINE, used["why"] or f"I found no use of {fault['part']} in {used['files']} Python files.")
    out["at"] = [{k: x[k] for k in ("file", "line")} for x in found[:3]]
    first, spot = found[0], f"{found[0]['file']}:{found[0]['line']}"
    hit = [first.get("place") or hit[0]] if hit else []
    which = f"{package.partition(':')[2]} {hit[0]['version']}" if hit and hit[0]["exact"] else package.partition(":")[2]
    if not used["sure"]:
        if used["maybe"]:
            return say(UNKNOWN, f"{spot} uses {first['name']}. " + ("I can't tell from the code if this case reaches it." if first.get("kind") else "I can't see there with which options."))
        return say(UNKNOWN, f"{spot} connects to a server. It depends on the version of that server.")
    why = f"{spot} uses {first['name']}, and " + (f"{which} has this fault." if hit and hit[0]["exact"] else f"the version that {hit[0]['file']} installs today has this fault." if hit
                                                 else "every published version has this fault.")
    return say(NOTE if fault["level"] == "note" else CHECK, why)


# --- The verdict ---------------------------------------------------------------------------------------------------------


def _bad(spec: dict, where: dict, releases: list[str]) -> tuple[bool | None, bool]:
    """Whether the version that is used has the fault, and whether an older one without it is allowed too."""
    inside = lambda v: _key(v) >= _key(spec["since"]) and ("fixed" not in spec or _key(v) < _key(spec["fixed"]))
    if where["exact"]:
        return inside(where["version"]), False
    allowed = [_allows(where["version"], v) for v in releases]
    if None in allowed or not any(allowed):
        return None, False
    fits = [v for v, good in zip(releases, allowed) if good]
    return inside(fits[-1]), any(_key(v) < _key(spec["since"]) for v in fits)


def _had_index(root: Path, commit: str, tokens: list[str]) -> bool:
    """Whether the code of a commit already made or asked this kind of index."""
    found = git(root, "grep", "-l", "-i", "-F", *[y for x in tokens for y in ("-e", x)], commit, "--", ".") or ""
    return any(not ASIDE.search(x) and x.endswith(CODE) for x in found.splitlines())


def _older(root: Path, package: str, spec: dict, releases: list[str], tokens: list[str], loose: bool) -> dict:
    """Whether the project used a version from before the fault, together with this kind of index. Read from git."""
    if git(root, "rev-parse", "--git-dir") is None:
        return {"known": False, "why": "this folder is not a git repository"}
    if (git(root, "rev-parse", "--is-shallow-repository") or "").strip() != "false":
        return {"known": False, "why": "this copy of the repository does not have its history"}
    if loose:
        # The range allows old and new versions. Who installed it got the newest one of that day.
        commit = git(root, "rev-list", "-1", f"--before={spec['out']}T00:00:00Z", "HEAD")
        if commit is None:
            return {"known": False, "why": "its git history could not be read"}
        if commit.strip() and _had_index(root, commit.strip(), tokens):
            return {"known": True, "before": True}
        return {"known": True, "before": False, "why": f"it started to make a text index after {spec['since']} came out"}
    word = package.partition(":")[2]
    log = git(root, "log", f"-n{MOST_COMMITS}", "--no-merges", f"-G{re.escape(word)}", "--format=%x00%H %cs", "--name-only", "--relative",
              "--", *(f":(glob)**/{x}" for x in HISTORY))
    if log is None:
        return {"known": False, "why": "its git history could not be read"}
    newer = None
    for block in log.split("\0")[1:]:
        head, *names = [x for x in block.splitlines() if x]
        commit, date = head.split()
        names = [x for x in names if (LOCKS.search(x) or ASKS.search(x)) and _wanted(x) and not ASIDE.search(x)]
        said = []
        for name in names:
            text = git(root, "show", f"{commit}:./{name}")
            said += [(name, version, lock) for version, lock in versions_in(name, text or "", package)]
        said = [x for x in said if x[2]] or said
        if not said:
            continue
        lows = [version.lstrip("= ") if lock or version.startswith("==") else next((v for v in releases if _allows(version, v)), "") for _, version, lock in said]
        lows = [x for x in lows if re.match(r"\d", x)]
        if lows and all(_key(x) < _key(spec["since"]) for x in lows):
            if _had_index(root, commit, tokens):
                return {"known": True, "before": True, "from": max(lows, key=_key), "date": date, "moved": newer}
            return {"known": True, "before": False, "why": f"it did not make a text index while it used {max(lows, key=_key)}"}
        newer = {"commit": commit[:7], "date": date}
    return {"known": True, "before": False, "why": "it never used an older version" if log.count("\0") < MOST_COMMITS else ""}


def judge(tree: Tree, fault: dict, package: str, places: list[dict], releases: list[str], base: Tree | None = None) -> dict:
    """The state of one fault in one project, and why."""
    spec, engine = fault["packages"][package], package.rpartition("/")[2].partition(":")[2] or package.rpartition("/")[2]
    states = [(x, *_bad(spec, x, releases)) for x in places]
    out = {"id": fault["id"], "package": package, "title": fault["title"].replace("{since}", spec["since"]),
           "fix": fault["fix"][package.partition(":")[0]], "level": fault["level"], "at": [], "new": False}
    say = lambda state, why, **more: {**out, "state": state, "why": why, **more}
    hit = [(x, older) for x, bad, older in states if bad]
    if not hit:
        strange = [x for x, bad, _ in states if bad is None]
        if strange:
            return say(UNKNOWN, f"I could not read which version {strange[0]['version']!r} in {strange[0]['file']} means.")
        used = usage(tree, fault, engine)
        later = fault["saved"] and [x for x in used["makes"] if not x["off"]]
        return say(FINE, f"This version is older than {spec['since']}." + (
            f" When you move to {spec['since']} or later, make the text index again ({later[0]['file']}:{later[0]['line']})." if later else ""))
    used = usage(tree, fault, engine)
    makes = sorted((x for x in used["makes"] if not x["off"]),
                   key=lambda x: (x["again"], bool(re.search(r"(^|/)(scripts?|tools)/|(check|probe|bench|demo)[^/]*$", x["file"]))))  # First the ones that keep an old index.
    if used["makes"] and not makes:
        first = used["makes"][0]
        return say(FINE, f"The index is made without the option that this needs ({first['file']}:{first['line']}).")
    if not used["makes"] and not used["asks"]:
        direct = any(ASKS.search(x) and versions_in(x, tree.text(x), package) for x in tree.names if not ASIDE.search(x))
        return say(FINE if direct else UNKNOWN, f"I found no text search with it in {used['files']} code files." if direct else
                   "Another package brings it, and this code does not call its text search. I can't see what that package does.")
    clean, measured = fault["language"].get("clean", []), fault["language"].get("affected", [])
    named = {x["language"] or "English" for x in makes if not x["loose"]}
    if makes and named and measured and all(not x["loose"] for x in makes):
        if named <= set(clean):
            return say(FINE, f"The index is in {', '.join(sorted(named))}, where our test lost no word.")
        if not named & set(measured):
            return say(UNKNOWN, f"The index is in {', '.join(sorted(named))}. The Radar has not tested that language.")
    out["at"] = [{k: x[k] for k in ("file", "line")} for x in (makes or used["asks"])[:3]]
    spot = f"{out['at'][0]['file']}:{out['at'][0]['line']}"
    if not fault["saved"]:
        return say(NOTE if fault["level"] == "note" else CHECK, f"This project makes a text index with the usual options ({spot})." if makes else
                   f"This project uses text search ({spot}).")
    # The fault is in what was saved before the upgrade. Older versions still made the index in a way that is not affected.
    plain = spec.get("saved_from") if makes and not any(x["on"] or x["loose"] for x in makes) else None
    too_old = lambda v: bool(plain and re.match(r"\d", v)) and _key(v) < _key(plain)
    whole = "An index made with {} and the usual options keeps whole words, and lost none in our test."
    if base is not None:
        old = base.versions(package)
        if not old:
            return say(FINE, "This change adds the library, so no index can be older.")
        past = {}
        for x in old:
            past[x["file"]] = past.get(x["file"], False) or bool(_bad(spec, x, releases)[0])
        brought = [x for x, _ in hit if not past.get(x["file"], True in past.values())]
        if not brought:
            return say(CHECK if fault["level"] == "check" else NOTE, f"The project was already on {spec['since']} or later before this change. {spot} uses its text search.")
        old = [x for x in old if not past[x["file"]]]
        if all(x["exact"] and too_old(x["version"]) for x in old):
            return say(FINE, whole.format(old[0]["version"]))
        out["new"], moved = True, f"This change moves it from {old[0]['version']} to {hit[0][0]['version']}"
        past_said = {"known": True, "before": True}
    else:
        loose = any(older for _, older in hit)
        past_said = _older(tree.root, package, spec, releases, [x.rpartition(".")[2] + "(" for x in fault["makes"]] + [f'"{x}"' for x in fault["asks"]], loose)
        if too_old(past_said.get("from", "")):
            return say(FINE, whole.format(past_said["from"]))
        moved = f"I could not see if you used a version before {spec['since']}: {past_said.get('why')}"
        if past_said.get("before") and loose:
            moved = f"Your range {hit[0][0]['version'] or 'any version'} allows versions before and after {spec['since']}, and this code made a text index before that one came out"
        elif past_said.get("before"):
            when = past_said.get("moved")
            moved = f"This project moved from {past_said['from']} to {hit[0][0]['version']}" + (f" ({when['date']}, {when['commit']})" if when else "")
    if past_said["known"] and not past_said["before"]:
        return say(FINE, "No index can be older: " + (past_said["why"] or "no older version in its history") + ".")
    if makes and all(x["again"] for x in makes):
        return say(AGAIN, f"{moved}. {spot} makes the index again each time it runs. If it has run since the upgrade, there is nothing to do. If not, run it once.")
    return say(CHECK, f"{moved}. " + (f"I did not see {spot} make the index again after an upgrade." if makes else f"{spot} uses its text search. I did not find where the index is made."))


def look(root: Path, known: dict, since: str = "") -> dict:
    """Everything that the command says, as data."""
    tree, base = Tree(root), None
    if since:
        point = (git(root, "merge-base", since, "HEAD") or git(root, "rev-parse", "--verify", "--quiet", f"{since}^{{commit}}") or "").strip()
        if not point:
            raise Stop(f"I can't find {since} in this repository.")
        base = Tree(root, point)
    uses, results = [], []
    more = known.get("more") or {"releases": {}, "faults": []}
    names = list(dict.fromkeys([*known["tested"], *(name for fault in [*known["faults"], *more["faults"]] for name in fault["packages"])]))
    for package in names:
        places = tree.versions(package)
        found = [judge(tree, fault, package, places, known["releases"].get(package, []), base) for fault in known["faults"] if places and package in fault["packages"]]
        for fault in more["faults"]:
            told = next((x for x in results if x["id"] == fault["id"]), None)  # Two packages can bring the same fault. It is said once.
            if package in fault["packages"] and (not told or told["state"] == FINE):
                item = judge_more(tree, fault, package, places, more["releases"][package], base)
                if item and not (told and item["state"] == FINE):
                    results = [x for x in results if x is not told]
                    found.append(item)
        results += found
        if places or found:
            tested = known["tested"].get(package, [])
            uses.append({"package": package, "places": places, "tested": tested, "untested": _untested(places, tested)})
    read = [x for x in tree.names if LOCKS.search(x) or ASKS.search(x)]
    return {"updated": known["updated"], "read": len(read), "uses": uses, "results": results, "since": since,
            "libraries": sorted({x.partition(":")[2] for x in names})}


# --- Inside a database -----------------------------------------------------------------------------------------------------


def _finds(table, column: str, word: str, rows: set[int]) -> tuple[str, int]:
    """How many of the rows that have the word a search for it finds: all, some, none, or many when there are too many to tell."""
    most = max(1000, len(rows) * 20)
    found = table.search(word, query_type="fts", fts_columns=column).with_row_id(True).select([column, "_score"]).limit(most).to_list()
    got = rows & {x["_rowid"] for x in found}
    return "all" if got == rows else "many" if len(found) >= most else "some" if got else "none", len(got)


def open_index(place: str, fault: dict, most: int = 20_000) -> dict:
    """Ask a real LanceDB database for words that its rows have. It only reads."""
    os.environ.setdefault("RUST_LOG", "error")
    try:
        import lancedb
    except ImportError:
        raise Stop("Looking inside a database needs LanceDB. Run it where your app runs, for example:\n"
                   "  uv run --with memora-checks memora-checks radar --index PATH") from None
    if "://" not in place and not Path(place).is_dir():
        raise Stop(f"There is no folder {place}.")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        base, tables = lancedb.connect(place), []
        while page := list(base.table_names(page_token=tables[-1] if tables else None, limit=100)):
            tables += page
        out = {"engine": lancedb.__version__, "tables": []}
        for name in tables:
            table = base.open_table(name)
            for index in table.list_indices():
                if str(index.index_type).upper() not in ("FTS", "INVERTED") or len(index.columns) != 1:
                    continue
                column = index.columns[0]
                said = {"table": name, "column": column, "lost": [], "found": []}
                have, others = {}, {}
                like = " OR ".join(f"lower(`{column}`) LIKE '%{word}%'" for word in fault["words"])
                for row in table.search().where(like).select([column]).with_row_id(True).limit(most).to_list():
                    words = set(re.findall(r"[^\W_]+", str(row[column]).lower()))
                    for word in words:
                        if word in fault["words"]:
                            have.setdefault(word, set()).add(row["_rowid"])
                        elif 6 <= len(word) <= 12 and word.isascii() and word.isalpha():
                            others.setdefault(word, set()).add(row["_rowid"])
                for word, where in sorted(have.items(), key=lambda x: -len(x[1])):
                    good, count = _finds(table, column, word, where)
                    if good != "many":
                        said["found" if good == "all" else "lost"].append({"word": word, "rows": len(where), "finds": count})
                # An index that splits text in its own way misses some rows of any word. Then this fault is not proved.
                # A word that finds nothing is most likely one of the common words that LanceDB skips.
                control = [_finds(table, column, x, others[x])[0] for x in sorted(others, key=lambda x: (-len(others[x]), x))[:16]]
                healthy = control.count("all") >= 4 and control.count("some") * 4 <= control.count("all")
                said["state"] = (AFFECTED if healthy else UNKNOWN) if said["lost"] else FINE if len(said["found"]) >= 2 else UNKNOWN
                out["tables"].append(said)
    return out


# --- What people read ------------------------------------------------------------------------------------------------------

NAMES = {AFFECTED: "AFFECTED", CHECK: "CHECK", AGAIN: "RUN ONCE", NOTE: "SMALL", FINE: "NOT AFFECTED", UNKNOWN: "CAN'T TELL"}
ORDER = (AFFECTED, CHECK, AGAIN, UNKNOWN, NOTE, FINE)
SURE = "To be sure, look inside your database, without changing it: memora-checks radar --index PATH"


def _safe(text: str) -> str:
    return re.sub(r"[^\x20-\x7e\u00a1-\u024f]", "?", text)


def _wrap(label: str, text: str) -> str:
    import textwrap

    return textwrap.fill(_safe(text), 110, initial_indent=f"  {label:<14}", subsequent_indent=" " * 16, break_long_words=False, break_on_hyphens=False)


def _untested(places: list[dict], tested: list[str]) -> list[dict]:
    """The places whose version is older or newer than all the ones that the Radar tested, or a range that allows none of them."""
    if not tested:
        return []
    inside = lambda x: _key(tested[0]) <= _key(x["version"]) <= _key(tested[-1]) if x["exact"] else any(_allows(x["version"], v) is not False for v in tested)
    return [x for x in places if not inside(x)]


def _said(use: dict) -> str:
    """What the Radar can say of the versions of one library, after its name."""
    exact, first, last = {x["version"] for x in use["places"] if x["exact"]}, use["tested"][0], use["tested"][-1]
    if use["untested"]:
        few = "this version" if len(use["places"]) == 1 else "these versions" if len(use["untested"]) == len(use["places"]) else ", ".join(dict.fromkeys(x["version"] for x in use["untested"]))
        return f"the Radar has not tested {few}, only {first} to {last}"
    return "tested" if exact and exact <= set(use["tested"]) else f"the Radar tested {first} to {last}"


def _version_line(use: dict) -> str:
    name = use["package"].partition(":")[2]
    if not use["places"]:
        return _safe(f"{name}, used by your code: no file here says which version")
    shown = [f"{x['version']} ({x['file']})" for x in use["places"][:3]]
    more = f" and {len(use['places']) - 3} more" if len(use["places"]) > 3 else ""
    return _safe(f"{name} {', '.join(shown)}{more}" + (f": {_said(use)}" if use["tested"] else ""))


def _every(known: dict) -> dict:
    return {x["id"]: x for x in [*known["faults"], *known.get("more", {}).get("faults", [])]}


def _rest(found: dict) -> str:
    """One line for the faults that can't happen here, so that a long list doesn't hide the ones that can."""
    fine = [x for x in found["results"] if x.get("more") and x["state"] == FINE]
    return f"{len(fine)} more known fault{'s' * (len(fine) > 1)} of these libraries: not your version, or I found no use of the part that fails." if fine else ""


def report(found: dict, known: dict) -> str:
    faults = _every(known)
    lines = [f"Memora Radar: faults proved up to {found['updated']}. {PAGE}", ""]
    if not found["read"] and not found["uses"]:
        return "\n".join([*lines, "I found no file here that says which versions this project uses, such as uv.lock, requirements.txt or package.json."])
    if not found["uses"]:
        return "\n".join([*lines, f"I read {found['read']} dependency files. This project uses none of the libraries that the Radar tests:",
                          "  " + ", ".join(found["libraries"])])
    judged = {x["package"] for x in found["results"] if not (x.get("more") and x["state"] == FINE)}
    for use in found["uses"]:
        lines.append(_version_line(use) + ("" if use["package"] in judged or not use["tested"] or use["untested"] else ", no fault found"))
    for item in sorted((x for x in found["results"] if not (x.get("more") and x["state"] == FINE)), key=lambda x: ORDER.index(x["state"])):
        fault = faults[item["id"]]
        lines += ["", f"{NAMES[item['state']]}  {item['title']}"]
        lines.append(_wrap("Why", item["why"]))
        if item["state"] in (CHECK, NOTE, AFFECTED):
            lines += [_wrap("What happens", fault["what"]), _wrap("Fix", item["fix"]), _wrap("Proof", fault["proof"])]
            if fault.get("words"):
                lines.append(_wrap("Next", SURE))
    return "\n".join([*lines, *(["", _rest(found)] if _rest(found) else [])])


def _code(text: str) -> str:
    return "`" + re.sub(r"[`\r\n|]", "?", _safe(text)) + "`"


def markdown(found: dict, known: dict, link: str = "") -> str:
    """The same for a page of GitHub. Names of files come from the project, so they are always shown as code."""
    faults = _every(known)
    first = [x for x in found["results"] if x["state"] == CHECK]
    unknown = [_version_line(x) for x in found["uses"] if x["untested"]]
    title = ("This change needs one more step" if any(x["new"] for x in first) else "One thing to check" if first else
             "Nothing to fix in what the Radar has tested" if unknown else "Nothing to fix")
    lines = [f"### Memora Radar: {title[0].lower() + title[1:]}", ""]
    if not found["uses"]:
        lines.append("This project uses none of the libraries that the Radar tests: " + ", ".join(found["libraries"]) + ".")
    for item in sorted((x for x in found["results"] if not (x.get("more") and x["state"] == FINE)), key=lambda x: ORDER.index(x["state"])):
        fault = faults[item["id"]]
        why = re.sub(r"(?<![\w`])([\w./@+-]+:\d+)(?![\w`])", lambda x: _code(x[1]), _safe(item["why"]).replace("`", "").replace("<", "&lt;").replace("@", "&#64;").replace("[", "&#91;"))
        if item["state"] == CHECK:
            lines += [f"**{item['title']}**", "", why, "", fault["what"], "", f"**Fix.** {item['fix']}", "", f"[Proof]({fault['proof']})", ""]
        else:
            lines += [f"- {NAMES[item['state']].capitalize()}: {item['title']}. {why}"]
    if unknown:
        lines += ["", *(f"- {_code(x)}" for x in unknown)]
    if _rest(found):
        lines += ["", _rest(found)]
    lines += ["", f"<sub>Faults proved up to {found['updated']} by the [Memora Radar]({PAGE}). It read files and git, and ran none of this project's code.</sub>"]
    return "\n".join(lines)


def index_report(found: dict, fault: dict, place: str) -> str:
    old = _key(found["engine"]) < _key(fault["packages"]["pypi:lancedb"]["since"])
    lines = [f"Memora Radar: {_safe(place)}, opened with LanceDB {found['engine']}. Nothing was changed.", ""]
    if not found["tables"]:
        return "\n".join([*lines, "There is no text index in this database, so there is nothing to check."])
    for item in found["tables"]:
        lines.append(f"{NAMES[item['state']]}  {_safe(item['table'])}.{_safe(item['column'])}")
        if item["state"] == AFFECTED:
            lines += [f"  {x['word']!r} is in {x['rows']} rows, and a search for it finds {x['finds']}" for x in item["lost"][:5]]
            lines += [_wrap("Fix", fault["fix"]["pypi"]), _wrap("Proof", fault["proof"])]
        elif item["state"] == FINE:
            lines.append(f"  I searched {len(item['found'])} words that this fault loses, such as {item['found'][0]['word']!r}, and all their rows were found."
                         + (" This LanceDB does not have the fault. After you upgrade, make the index again." if old else ""))
        elif item["lost"]:
            lines.append("  The search misses words, but also others that this fault does not touch. This index may split text in its own way.")
        else:
            lines.append("  Its texts do not have enough of the words that this fault loses, so there is little to lose here.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="memora-checks radar", allow_abbrev=False, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     description=__doc__, epilog="Exit code: 0 nothing to fix, 1 affected or something to check, 2 it could not run.")
    parser.add_argument("folder", nargs="?", default=".", help="the project (default: this folder)")
    parser.add_argument("--since", default="", metavar="COMMIT", help="fail only for what changed since this commit or branch")
    parser.add_argument("--index", metavar="PATH", help="a LanceDB database to look into")
    parser.add_argument("--latest", action="store_true", help=f"download the list of faults of today from {TODAY}. Nothing about the project is sent")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        known = read_list(LIST.read_text(encoding="utf8"))
        if args.latest:
            try:
                known = max(known, download(), key=lambda x: x["updated"])
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                print(f"I could not download the list of today, so this uses the one of {known['updated']}.", file=sys.stderr)
        if args.index:
            fault = next(x for x in known["faults"] if x["words"])
            found = open_index(args.index, fault)
            print(json.dumps(found, indent=1) if args.json else index_report(found, fault, args.index))
            return int(any(x["state"] == AFFECTED for x in found["tables"]))
        root = Path(args.folder)
        if not root.is_dir():
            raise Stop(f"There is no folder {args.folder}.")
        found = look(root, known, args.since)
    except (Stop, OSError, ValueError, KeyError, TypeError) as error:
        print(f"memora-checks radar: {error if str(error) else type(error).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(found, indent=1) if args.json else report(found, known))
    return int(any(x["state"] == CHECK and (x["new"] or not args.since) for x in found["results"]))


if __name__ == "__main__":
    sys.exit(main())
