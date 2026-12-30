# SPDX-License-Identifier: Apache-2.0
"""What the check has caught in one project: which questions lost their source, where, and whether they came back. Standard library only.

memora-checks history                     read it from GitHub, for the repository of this folder
memora-checks history --repo OWNER/NAME   for another one. A private one needs GITHUB_TOKEN

Nothing is kept anywhere else. Each comment on a pull request ends with a hidden line that says what broke there and whether
it was found again, and this adds those lines up. With comment --history the same page is kept in one issue of the project.
Only what was seen is counted: a question that is found again did not necessarily reach, or save, anybody.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from . import comment

NOTE = "<!-- memora-checks:history {} -->"  # Near the end of a comment: what broke in that pull request.
PAGE = "<!-- memora-checks:history-page -->"  # The first line of the issue.
FINDS = "<!-- memora-checks:history-finds {} -->"  # At its end: in which pull request each older loss was found again.
PAGES, PULLS = 30, 100  # Pages of 100 comments that are read, newest first, and pull requests whose end is asked.
ROOM = 12_000  # Characters of the hidden line. A comment has room for 65,536.
NAME, ROWS = 160, 60  # Characters kept of a question, and questions shown in the page.
WAYS = ("lost", "accepted", "found", "unsure")  # How the last push of a pull request left a question that it broke.
ENDS = ("back", "later", "missing", "unknown", "accepted", "open", "dropped")  # What became of each loss, in the order they are told.
_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_KEY = re.compile(r"[0-9a-f]{12}")

WORDS = {
    "en": {
        "title": "Memora: what this check has caught here",
        "told": ("A question lost its source in a pull request **once**, on {on}.", "A question lost its source in a pull request **{n} times** since {on}."),
        "back": ("{n} came back in the same pull request", "{n} came back in the same pull request"),
        "later": ("{n} was merged anyway and came back later", "{n} were merged anyway and came back later"),
        "missing": ("{n} was merged anyway and is still missing", "{n} were merged anyway and are still missing"),
        "unknown": ("{n} was merged anyway, and nothing here says whether it came back", "{n} were merged anyway, and nothing here says whether they came back"),
        "accepted": ("{n} was accepted on purpose", "{n} were accepted on purpose"),
        "open": ("{n} is in a pull request that is still open", "{n} are in pull requests that are still open"),
        "dropped": ("{n} was in a pull request that was closed without merging", "{n} were in pull requests that were closed without merging"),
        "each": {"back": "came back in the same pull request", "found": "came back, still open", "later": "merged anyway, came back later", "by": "merged anyway, came back in {by}",
                 "missing": "merged anyway, **still missing**", "fixing": "merged anyway, **still missing**. {by} finds it and is still open", "unknown": "merged anyway, not known since",
                 "accepted": "accepted on purpose", "open": "**not back yet**, still open", "dropped": "closed without merging"},
        "head": ("Question", "Should find", "What happened", "Watched for good"), "nothing": "nothing", "pass": "your own test", "yes": "yes",
        "rest": "And {n} more questions, older than these.", "unnamed": "{n} more losses were counted in their pull requests and are not named here.",
        "watched": ("**1 question is watched for good.** Losing it fails the check.", "**{n} questions are watched for good.** Losing one fails the check."),
        "watch-names": "The ones that are not in the table:",
        "scope": "It counts what this check saw, not what your users would have noticed. It is read from Memora's comments on the pull requests of this repository, and Memora receives nothing.",
        "stop": "Close this issue to stop it.", "empty": "No comment here says that a question lost its source.",
        "line": "Losses Memora has seen in this project: {n}. Came back: {m}.", "see": "See them all",
    },
    "es": {
        "title": "Memora: lo que esta revisión ha detectado aquí",
        "told": ("Una pregunta perdió su fuente en un pull request **una vez**, el {on}.", "Una pregunta perdió su fuente en un pull request **{n} veces** desde el {on}."),
        "back": ("{n} volvió en el mismo pull request", "{n} volvieron en el mismo pull request"),
        "later": ("{n} se unió así y volvió después", "{n} se unieron así y volvieron después"),
        "missing": ("{n} se unió así y sigue faltando", "{n} se unieron así y siguen faltando"),
        "unknown": ("{n} se unió así, y nada aquí dice si volvió", "{n} se unieron así, y nada aquí dice si volvieron"),
        "accepted": ("{n} se aceptó a propósito", "{n} se aceptaron a propósito"),
        "open": ("{n} está en un pull request todavía abierto", "{n} están en pull requests todavía abiertos"),
        "dropped": ("{n} estaba en un pull request que se cerró sin unir", "{n} estaban en pull requests que se cerraron sin unir"),
        "each": {"back": "volvió en el mismo pull request", "found": "volvió, sigue abierto", "later": "se unió así, volvió después", "by": "se unió así, volvió en {by}",
                 "missing": "se unió así, **sigue faltando**", "fixing": "se unió así, **sigue faltando**. {by} la encuentra y sigue abierto", "unknown": "se unió así, no se sabe desde entonces",
                 "accepted": "se aceptó a propósito", "open": "**todavía no vuelve**, sigue abierto", "dropped": "se cerró sin unir"},
        "head": ("Pregunta", "Debe encontrar", "Qué pasó", "Vigilada para siempre"), "nothing": "nada", "pass": "tu propia prueba", "yes": "sí",
        "rest": "Y {n} preguntas más, anteriores a éstas.", "unnamed": "{n} pérdidas más se contaron en sus pull requests y aquí no se nombran.",
        "watched": ("**1 pregunta está vigilada para siempre.** Si se pierde, la revisión falla.", "**{n} preguntas están vigiladas para siempre.** Si se pierde una, la revisión falla."),
        "watch-names": "Las que no están en la tabla:",
        "scope": "Cuenta lo que esta revisión vio, no lo que tus usuarios habrían notado. Se lee de los comentarios de Memora en los pull requests de este repositorio, y Memora no recibe nada.",
        "stop": "Cierra este issue para detenerlo.", "empty": "Ningún comentario de aquí dice que una pregunta haya perdido su fuente.",
        "line": "Pérdidas que Memora ha visto en este proyecto: {n}. Volvieron: {m}.", "see": "Verlas todas",
    },
}


# --- The hidden line of each comment ----------------------------------------------------------------------------------


def note(earlier: dict | None, report: dict, now: str, past: dict[int, dict]) -> dict | None:
    """What this pull request has broken until now, and which older losses it finds again. earlier: what its last push said."""
    if report["state"] != "compared":
        return earlier
    if report["numbers"]:
        return None  # No question is written, not even here.
    lost = {row["key"]: dict(row) for row in (earlier or {}).get("lost", [])}
    more, listed = (earlier or {}).get("more", 0), {}
    if report["tests"] != "doubt":  # When it can't tell whether the search did it, it does not say that it did.
        for state, name in (("accepted", "accepted"), ("lost", "broken")):
            listed |= {row["key"]: (state, row) for row in report[name] if row["key"]}
            more = max(more, report["counts"][name] - len(report[name]))
    for key, (state, row) in listed.items():
        old = lost.get(key, {"key": key, "question": row["question"][:NAME], "on": now})
        lost[key] = {**old, "sources": [item["source"][:NAME] for item in row["lost"]][:3], "marks": row["marks"], "state": state}
    seen = report["seen"]
    for key, row in lost.items():
        if key not in listed and seen:
            here = [mark in seen["found"] for mark in row["marks"]]
            row["state"] = "found" if all(here) else "lost" if any(mark in seen["missing"] for mark in row["marks"]) else "unsure"
    older = {mark for record in past.values() for row in record["lost"] for mark in row["marks"]}
    fixed = sorted(older.intersection(report["gained"])) if seen else (earlier or {}).get("fixed", [])
    if not lost and not fixed:
        return None
    return {"saved": report["saved"], "lost": list(lost.values()), "fixed": fixed, "more": more}


def line(record: dict | None) -> str:
    """The record as a line that GitHub does not show. Text from a stranger can't close it, mention anybody or make a link."""
    if not record:
        return ""
    rows = list(record["lost"])
    while True:
        cut = {**record, "lost": rows, "more": record["more"] + len(record["lost"]) - len(rows)}
        text = re.sub(r"[<>&@#!()\x7f-\x9f\u2028\u2029-]", lambda char: f"\\u{ord(char[0]):04x}", json.dumps(cut, ensure_ascii=False, separators=(",", ":")))
        if len(text) <= ROOM or not rows:
            return NOTE.format(text) if len(text) <= ROOM else ""
        rows.pop()


def read(body: str) -> dict | None:
    """The record of a comment, or None if it has none or somebody changed its shape."""
    found = re.search(rf"^{re.escape(NOTE).replace(re.escape('{}'), '(.+)')}$", body, re.M)
    try:
        data = json.loads(found[1]) if found else None
        rows = [{"key": row["key"], "question": row["question"], "on": row["on"], "sources": row["sources"], "marks": row["marks"], "state": row["state"]} for row in data["lost"]]
        good = (all(isinstance(row["question"], str) and _KEY.fullmatch(row["key"]) and _STAMP.fullmatch(row["on"]) and row["state"] in WAYS and row["marks"]
                    and all(isinstance(name, str) for name in row["sources"]) and all(map(_KEY.fullmatch, row["marks"])) for row in rows)
                and all(map(_KEY.fullmatch, data["fixed"])) and type(data["more"]) is int and 0 <= data["more"] <= comment.MAX_QUESTIONS)
        return {"saved": data["saved"] is True, "lost": rows, "fixed": list(data["fixed"]), "more": data["more"]} if good else None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


# --- Adding them up ---------------------------------------------------------------------------------------------------


def load(api: Callable, repo: str) -> dict[int, dict]:
    """The record of each pull request, from our own comments. Anybody can write our marker, so only the bot's are read."""
    found: dict[int, dict] = {}
    for one in api.pages(f"/repos/{repo}/issues/comments?sort=created&direction=desc", PAGES):
        if (one.get("user") or {}).get("login") == comment.BOT and one["body"].startswith(comment.MARKER) and (
                place := re.search(r"/(\d+)$", one.get("issue_url") or "")) and (record := read(one["body"])):
            found.setdefault(int(place[1]), record)
    return found


def ends(api: Callable, repo: str, records: dict | set) -> dict[int, dict]:
    """How each pull request ended: open, or when it was merged, or closed without merging."""
    pulls = {}
    for number in sorted(records, reverse=True)[:PULLS]:
        try:
            pull = api("GET", f"/repos/{repo}/pulls/{number}")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            continue
        pulls[number] = {"open": pull.get("state") == "open", "merged": pull.get("merged_at") or ""}
    return pulls


def tell(records: dict[int, dict], pulls: dict[int, dict], missing: list[str] | tuple = (), finds: dict[int, list[str]] | None = None) -> list[dict]:
    """Each loss once, oldest first, with what became of it.

    missing: what the check misses now, when it has just run. finds: the first pull request where each older loss was found
    again, as the issue remembers it: with saved results the check does not say that something came back.
    """
    told: list[dict] = []
    fixes = [(number, set(marks)) for number, marks in [*((number, record["fixed"]) for number, record in records.items()), *(finds or {}).items()] if number in pulls]
    back = lambda one, until: any(one["marks"] <= marks and one["merged"] < pulls[number]["merged"] <= until for number, marks in fixes)  # noqa: E731
    losses = sorted(((row["on"], number, record["saved"], row) for number, record in records.items() if number in pulls for row in record["lost"]), key=lambda one: one[:2])
    for on, number, saved, row in losses:
        merged, marks = pulls[number]["merged"], set(row["marks"])
        end = ("back" if row["state"] == "found" else "open" if pulls[number]["open"] else "dropped" if not merged else
               "accepted" if row["state"] == "accepted" else "unknown" if row["state"] == "unsure" else "missing")
        # Saved results still have what an earlier pull request lost, so the check names it again in the next ones. It is the same loss.
        same = next((one for one in told if saved and one["end"] in ("missing", "unknown") and one["merged"] <= on and marks & one["marks"] and not one["again"] and not back(one, on)), None)
        if same:
            if row["state"] == "found":
                fixes.append((number, set(same["marks"])))
            continue
        for one in told:  # The check compares with the target branch, so to lose it here the branch had to find it.
            one["again"] = one["again"] or not saved and bool(marks & one["marks"]) and "" < one["merged"] <= on
        told.append({"key": row["key"], "question": row["question"], "sources": row["sources"], "marks": marks, "on": on, "pull": number, "merged": merged,
                     "end": end, "open": pulls[number]["open"], "by": 0, "again": False})
    for one in told:
        if one["end"] not in ("missing", "unknown"):
            continue
        by = [number for number, marks in fixes if number != one["pull"] and one["marks"] <= marks and (pulls[number]["open"] or pulls[number]["merged"] > one["merged"])]
        done = [number for number in by if pulls[number]["merged"]]
        if done or one["again"]:
            one["end"], one["by"] = "later", min(done, key=lambda number: pulls[number]["merged"]) if done else 0
        elif by:
            one["end"], one["by"] = "missing", min(by)
        elif one["end"] == "missing":
            one["end"] = "missing" if one["marks"] & set(missing) else "unknown"
    return told


def found_now(told: list[dict], found: list[str], number: int, finds: dict[int, list[str]]) -> dict[int, list[str]]:
    """The same finds, with this pull request in the losses that it is the first to find again."""
    new = sorted({mark for one in told if one["end"] in ("missing", "unknown") and not one["by"] and one["pull"] != number for mark in one["marks"]} & set(found))
    return {**finds, number: sorted({*finds.get(number, []), *new})[:ROWS]} if new else finds


def again(told: list[dict], report: dict, number: int) -> dict:
    """The same report, where a question that already broke in another pull request says in which one."""
    before = {mark: one["pull"] for one in told if one["pull"] != number and one["merged"] for mark in one["marks"]}
    rows = [{**row, "again": row["again"] or next(({"because": "broke", "pull": before[mark]} for mark in row["marks"] if mark in before), None)} for row in report["broken"]]
    return {**report, "broken": rows}


# --- Showing it -------------------------------------------------------------------------------------------------------


def summary(told: list[dict], number: int, lang: str, url: str = "") -> str:
    """One line for the comment, once there is something from another pull request to add."""
    if not any(one["pull"] != number for one in told):
        return ""
    words = WORDS[lang]
    return words["line"].format(n=len(told), m=sum(one["end"] in ("back", "later") for one in told)) + (f" [{words['see']}]({url})" if url else "")


def _what(one: dict, words: dict, link: Callable[[int], str]) -> str:
    each = words["each"]
    kind = one["end"] if not one["by"] else "by" if one["end"] == "later" else "fixing"
    return each["found" if kind == "back" and one["open"] else kind].format(by=link(one["by"]))


def _source(one: dict, words: dict, show: Callable[[str], str]) -> str:
    return ", ".join(show(name) if name else words["pass"] for name in one["sources"]) or words["nothing"]


def page(told: list[dict], records: dict[int, dict], *, lang: str = "en", repo: str = "", watched: list[dict] | tuple = (), server: str = "https://github.com", foot: str = "", plain: bool = False) -> str:
    """The whole history, in Markdown or for a terminal."""
    words = WORDS[lang]
    if not told:
        return words["empty"] + "\n"
    # Through this address GitHub does not leave "mentioned this" in each of those pull requests every time the page changes.
    near = "https://redirect.github.com" if server == "https://github.com" else server
    link = (lambda number: f"#{number}") if plain or not repo else (lambda number: f"[#{number}]({near}/{urllib.parse.quote(repo)}/pull/{number})")
    say = lambda name, n: words[name][n != 1].format(n=n, on=told[0]["on"][:10])  # noqa: E731
    counts = [(name, sum(one["end"] == name for one in told)) for name in ENDS]
    parts = [say("told", len(told)) + "\n\n" + "\n".join(f"- {say(name, n)}" for name, n in counts if n)]
    groups: dict[str, list[dict]] = {}
    for one in sorted(told, key=lambda one: one["on"], reverse=True):
        groups.setdefault(one["key"], []).append(one)
    kept, shown = {one["key"] for one in watched}, list(groups.items())[:ROWS]
    if plain:
        parts += ["\n".join([f"{ones[0]['question']}  →  {_source(ones[0], words, str)}" + f"  ({words['head'][3].lower()})" * (key in kept),
                             *(f"  {link(one['pull'])} {_what(one, words, link)}" for one in reversed(ones))]) for key, ones in shown]
    else:
        cell = lambda text, code=False: comment.show(text, code=code).replace("|", "&#124;")  # noqa: E731
        width = 3 + bool(kept)
        rows = [[cell(ones[0]["question"]), _source(ones[0], words, lambda name: cell(name, True)),
                 "<br>".join(f"{link(one['pull'])} {_what(one, words, link)}" for one in reversed(ones)), words["yes"] if key in kept else ""][:width] for key, ones in shown]
        parts.append("\n".join(f"| {' | '.join(row)} |" for row in [words["head"][:width], ["---"] * width, *rows]))
    more, unnamed = len(groups) - len(shown), sum(record["more"] for number, record in records.items())
    parts += [words["rest"].format(n=more)] * bool(more) + [words["unnamed"].format(n=unnamed)] * bool(unnamed)
    if watched:
        others = [one["question"] for one in watched if one["key"] not in groups]
        parts.append(say("watched", len(watched)) + ("\n\n" + words["watch-names"] + "\n" + "\n".join(f"- {name if plain else comment.show(name)}" for name in others)) * bool(others))
    parts.append(words["scope"] if plain else f"<sub>{words['scope']}{foot}</sub>")
    text = "\n\n".join(parts) + "\n"
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", text.replace("**", "")) if plain else text


def find(api: Callable, repo: str) -> tuple[dict | None, dict[int, list[str]]]:
    """The issue with the history, if there is one, and in which pull requests it says that older losses came back."""
    for one in api.pages(f"/repos/{repo}/issues?state=all&creator={urllib.parse.quote(comment.BOT)}&sort=created&direction=asc", PAGES):
        if "pull_request" not in one and (one.get("body") or "").startswith(PAGE):
            try:
                data = json.loads(re.search(rf"^{re.escape(FINDS).replace(re.escape('{}'), '(.+)')}$", one["body"].replace("\r", ""), re.M)[1])
                return one, {int(number): [mark for mark in marks if _KEY.fullmatch(mark)] for number, marks in data.items()}
            except (ValueError, TypeError, AttributeError):
                return one, {}
    return None, {}


def keep(api: Callable, repo: str, mine: dict | None, text: str, finds: dict[int, list[str]], lang: str) -> tuple[str, str]:
    """Write the page in one issue of the project. Returns its address, and a line for the log. Closing the issue stops it."""
    body = f"{PAGE}\n{text}" + f"\n{FINDS.format(json.dumps(finds, separators=(',', ':')))}\n" * bool(finds)
    if mine and mine["state"] != "open":
        return "", "The issue with the history is closed, so it is left as it is."
    if mine and mine["body"].replace("\r\n", "\n").strip() == body.strip():
        return mine["html_url"], "The history has not changed."
    if mine:
        api("PATCH", f"/repos/{repo}/issues/{int(mine['number'])}", {"body": body})
        return mine["html_url"], f"Updated the history: {mine['html_url']}"
    made = api("POST", f"/repos/{repo}/issues", {"title": WORDS[lang]["title"], "body": body})
    return made["html_url"], f"Opened the history: {made['html_url']}"


def update(api: Callable, repo: str, number: int, report: dict, body: str, made: str, lang: str, issue: bool) -> tuple[str, dict, str]:
    """What a push of a pull request changes: the hidden line, the report that says what broke before, and a line for the comment.

    body: the comment that is there. made: when the check ran. issue: whether to keep the issue.
    The comment matters more than the history, so nothing that GitHub refuses here stops it.
    """
    earlier, now = read(body), made if _STAMP.fullmatch(made) else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if report["state"] != "compared" or report["numbers"]:
        return line(note(earlier, report, now, {})), report, ""
    seen, url = report["seen"] or {"found": [], "missing": []}, ""
    try:
        records = {key: record for key, record in load(api, repo).items() if key != number}
        record = note(earlier, report, now, records)
        records |= {number: record} if record else {}
        mine, finds = find(api, repo) if issue else (None, {})
        pulls = ends(api, repo, {*records, *finds, number})
        finds = found_now(tell(records, pulls, seen["missing"], finds), seen["found"], number, finds)
        told = tell(records, pulls, seen["missing"], finds)
    except urllib.error.URLError as error:
        print(f"::notice title=Memora Checks::GitHub answered {getattr(error, 'code', error.reason)}, so this does not say what broke before.")
        return line(note(earlier, report, now, {})), report, ""
    if issue and told:
        server = os.environ.get("GITHUB_SERVER_URL") or "https://github.com"
        text = page(told, records, lang=lang, repo=repo, watched=report["guarded"], server=server, foot=f" {WORDS[lang]['stop']}")
        try:
            url, said = keep(api, repo, mine, text, finds, lang)
            print(said)
        except urllib.error.HTTPError as error:
            why = {410: "this repository has no issues", 403: "add issues: write to the permissions of the workflow that comments"}.get(error.code, "it will try again on the next pull request")
            print(f"::warning title=Memora Checks::GitHub answered {error.code} and the history was not written: {why}.")
    return line(record), again(told, report, number), summary(told, number, lang, url)


# --- Command ----------------------------------------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    from . import start

    parser = argparse.ArgumentParser(prog="memora-checks history", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", metavar="OWNER/NAME", help="the repository on GitHub (default: the origin of this folder)")
    parser.add_argument("--lang", choices=sorted(WORDS), default="en", help="language of the page (default en)")
    parser.add_argument("--markdown", action="store_true", help="print it in Markdown")
    args = parser.parse_args(argv)
    here, watched = not args.repo, []
    repo = args.repo or (re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", (start._git(Path.cwd(), "remote", "get-url", "origin") or "").strip()) or ["", ""])[1]
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        parser.error("this folder has no origin on GitHub. Name the repository: --repo OWNER/NAME")
    try:
        if here:
            files = [(path.name, path.read_text(encoding="utf8")) for path in start._watched_files(Path.cwd() / start.FOLDER)]
            watched = [{"key": comment._key(one["question"]), "question": one["question"]} for one in start._watched(files)]
        api = comment.Api(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "", os.environ.get("GITHUB_API_URL") or "https://api.github.com")
        records = load(api, repo)
        told = tell(records, ends(api, repo, records))
    except start.Stop as stop:
        print(stop, file=sys.stderr)
        return 2
    except urllib.error.HTTPError as error:
        print(f"GitHub answered {error.code} for {repo}. For a private repository, or after many requests, give it a token that can read pull requests:\n"
              "  GITHUB_TOKEN=$(gh auth token) memora-checks history", file=sys.stderr)
        return 2
    except urllib.error.URLError as error:
        print(f"GitHub could not be reached: {error.reason}", file=sys.stderr)
        return 2
    print(page(told, records, lang=args.lang, repo=repo, watched=watched, plain=not args.markdown), end="")
    return 0
