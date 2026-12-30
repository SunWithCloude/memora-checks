# SPDX-License-Identifier: Apache-2.0
"""One comment per pull request that says which questions would break. Standard library only.

memora-checks comment REPORT --preview          show the comment, publish nothing
memora-checks comment REPORT                    in GitHub Actions: write it on the pull request, or update it
memora-checks comment --save REPORT BEFORE AFTER --k 5   make the report from two result files of your own

The report is made by a job that runs the code of the pull request, so everything in it is treated as text from a
stranger: it is checked field by field, and shown so that it cannot make links, mentions, images or headings.
Who gets the comment is read from GitHub, never from the report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from . import ranked

FORMAT = "memora-comment"
MARKER = "<!-- memora-checks:comment -->"
BOT = "github-actions[bot]"
HOME = "https://github.com/danielfullsite/memora-checks"
MAX_BYTES, MAX_QUESTIONS = 1_000_000, 100_000
SHOWN, BRIEF, NAMED = 3, 10, 40  # Questions with their before and now, in one line each after those, and kept in the report.
TEXT = 300  # Characters kept of a question or a source.
REASONS = ("crashed", "empty", "no-baseline", "no-labels", "missing")
LOST = ("broken", "accepted", "retested")  # Lost by the search, lost and accepted by the pull request, lost only because the tests changed.
COUNTS = ("total", "right", *LOST, "shaky", "improved", "already")
WORST = (*LOST, "shaky", "improved", "already", "right")  # Which one counts, for a question asked in several ways.
# The tests on both sides are the same; the same because the old code got the new ones; the only thing that changed; or it can't tell.
TESTS = ("same", "both", "only", "doubt")
WHY = ("", "drafts", "better", "told")  # Why a loss does not block.
MUCH_BETTER = 10  # Questions gained for each one lost, for a loss to be told and not to block.
PLACE = re.compile(r"(?:[\w@+ -][\w.@+ -]*/)*")  # A folder of the repository, such as apps/api/
WATCHED = "retrieval-check/watched"  # One file for each question that broke once and that somebody chose to watch for good.
MEMORY = "<!-- memora-checks:lost {} -->"  # At the end of the comment: which questions broke in this pull request, so that it knows when they come back.
STATES = ("lost", "found", "better")
OFFERS, ROOM = 150, 1000  # Questions kept in the report to offer, and characters of each with its sources.
LINK = 5000  # Longer than this, GitHub may not open it.
TRACED = 5000  # Sources of all the questions, up to which the report also says which ones are found, for the history.
CHECK_FILES = re.compile(r"(^|/)retrieval-check/|^\.github/workflows/(retrieval-check|memora-comment)\.yml$")


class Refused(ValueError):
    """A report that does not have the shape that memora-checks writes."""


# --- The report: written next to the code of the pull request ---------------------------------------------------------


def _short(value: object) -> str:
    return str(value)[:TEXT]


def _key(question: str) -> str:
    return hashlib.sha256(question.encode("utf8", "replace")).hexdigest()[:12]


def _mark(question: str, source: str = "") -> str:
    """One source that a question should find, as a short key: it says whether that one came back, and names nothing."""
    return _key(f"{question}\0{'' if source == ranked.HIT else source}")


def watch_file(question: str, expected: list[str], abstain: bool, because: str, pull: int, on: str) -> tuple[str, str]:
    """The name and the content of the file that watches a question for good. The same question always gets the same name."""
    plain = unicodedata.normalize("NFKD", question).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain)[:40].strip("-")
    data = {"question": question, "expected": expected, **({"abstain": True} if abstain else {}),
            "watched": {"because": because, **({"pull": pull} if pull else {}), "on": on}}
    return f"{slug}-{_key(question)}.json".lstrip("-"), json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _traced(value: object) -> bool:
    return isinstance(value, list) and len(value) <= TRACED and all(isinstance(one, str) and re.fullmatch("[0-9a-f]{12}", one) for one in value)


def _whole(value: object) -> bool:
    """Text that fits in the report without being cut, so that a file made from it says the same."""
    return isinstance(value, str) and 0 < len(value) <= TEXT and value == value.encode("utf8", "replace").decode("utf8")


def _lost_row(name: str, case: dict, row: tuple, k: int, labels: dict, numbers: bool, ways: list | None, again: dict | None = None) -> dict:
    first = next((s for s in row[1] if s is not None), None)
    return {
        "question": name, "draft": case["group"] == "draft", "abstain": bool(case.get("abstain")), "ways": ways, "again": again,
        "lost": [{"source": labels.get(item["source"], ""), "before": item["before"], "after": item["after"],
                  "runs": item.get("runs")} for item in case["lost"]],
        "now": labels.get(first, "other" if numbers else _short(first)) if first is not None else None, "key": "", "marks": [],
    }


def summarize(before: dict, after: dict, result: dict, *, shaky: set[str] | None = None, numbers: bool = False, saved: bool = False,
              accepted: set[str] | None = None, retested: dict | None = None, tests: str = "same", removed: int | None = None,
              relabeled: int = 0, resave: bool = False, max_lost: int = 0, strict: bool = False, report_only: bool = False,
              ways: dict[str, str] | None = None, kept: bool = True, watched: dict[str, dict] | None = None, offer: bool = False,
              place: str = "", trace: bool = True) -> dict:
    """Sort every compared question into one group, so that the groups always add up to the total.

    before and after are runs as ranked.load returns them, asked with the same tests, so that only the code differs.
    saved: "before" is a file kept in the repository. accepted: questions that the pull request itself saves, relabels or
    takes out. retested: {question: (case, row)} for the ones that only the new tests lose. tests: see TESTS.
    resave: the saved results still come from the old tests, so without new ones the next pull request would be blamed.
    ways: {id: question} when each question was asked in several ways. It counts once, in the worst of its groups.
    kept: whether the questions are in the repository. Until then none of them blocks, except the ones that are watched.
    watched: {question: why} for the ones that broke once and that somebody chose to watch for good.
    trace: say which sources are found now, so that the history knows what came back. Never with numbers.
    offer: name the ones that can't fail the check yet, so that the comment can offer to watch them. place: the folder of the app.
    """
    k, ways = result["k"], ways or {}
    shaky, accepted, retested = (shaky or set()) | set(result.get("unstable", [])), accepted or set(), retested or {}
    watched, offer = watched or {}, offer and not numbers and not ways and len(place) <= TEXT and bool(PLACE.fullmatch(place))
    kinds = {case["id"]: (kind, case) for kind in ("worse", "mixed", "better") for case in result[kind]}
    firm = lambda key, group: group != "draft" and (kept or not watched or key in watched)  # noqa: E731  Whether losing it can fail the check.
    asked: dict[str, list[tuple]] = {}
    for key, (expected, _, abstain, group) in before.items():
        expected = after[key][0] if expected is None else expected
        if not expected and not abstain:
            continue
        kind, case = kinds.get(key, (None, None))
        row, top = after[key], [source for source in after[key][1][:k] if source is not None]
        if key in shaky:
            where = "shaky"
        elif kind in ("worse", "mixed"):
            where = "accepted" if key in accepted else "broken"
        elif key in retested:
            where, (case, row) = "retested", retested[key]
        elif kind == "better":
            where = "improved"
        elif not top if abstain else set(expected) <= set(top):
            where = "right"
        else:
            where = "already"
        asked.setdefault(ways.get(key, key), []).append((where, case, row, expected, firm(key, group), group == "draft"))
    counts = dict.fromkeys(COUNTS, 0)
    listed: dict[str, list] = {kind: [] for kind in COUNTS[2:]}  # Finding a source does not prove a right answer: of those, only how many.
    offers: list[dict] = []
    trace, traced = trace and not numbers and not ways, {"found": [], "missing": [], "gained": []}
    sure = gained = known = 0  # Without the drafts: nobody has said yet that those matter.
    for number, (question, tries) in enumerate(asked.items(), 1):
        name = f"Q{number}" if numbers else _short(question)
        where = min((one[0] for one in tries), key=WORST.index)
        same = [one for one in tries if one[0] == where]
        confirmed = any(one[4] for one in same)
        counts["total"] += 1
        counts[where] += 1
        known += any(one[4] for one in tries)
        sure += where == "broken" and confirmed
        gained += where == "improved" and confirmed
        # Saved results still say that a question which gets better now was missing, so watching it would not notice a new loss.
        state = {"broken": "lost", "right": "found", "improved": "" if saved else "better"}.get(where)
        if where == "already" and set(tries[0][3]) & set(tries[0][2][1][:k]):
            state = "found"  # It finds some of its sources, as it did before. One of those may have been lost and come back.
        if offer and state and (tries[0][5] or not kept and question not in watched):
            wanted, quiet = tries[0][3], before[question][2]
            if all(map(_whole, [question, *wanted])) and len("".join([question, *wanted])) <= ROOM and ranked.HIT not in wanted:
                offers.append({"question": question, "expected": list(wanted), "abstain": quiet, "state": state})
        if trace and where != "shaky":
            now, was = (set() if side[question][1] is None else {source for source in side[question][1][:k] if source is not None} for side in (after, before))
            for source in tries[0][3] or [""]:
                here, there = (source in top if source else not top for top in (now, was))
                traced["found" if here else "missing"].append(_mark(question, source))
                if here and not there:
                    traced["gained"].append(_mark(question, source))
        if where == "right":
            continue
        _, case, row, expected, *_ = same[0]
        labels = {source: ("" if source == ranked.HIT else f"S{order}" if numbers else _short(source))
                  for order, source in enumerate(expected or [], 1)}
        listed[where].append(_lost_row(name, case, row, k, labels, numbers, [len(same), len(tries)] if len(tries) > 1 else None, watched.get(question))
                             if where in LOST else name)
        if trace and where in LOST:
            listed[where][-1] |= {"key": _key(question), "marks": [_mark(question, item["source"]) for item in case["lost"][:100]] or [_mark(question)]}
    if not counts["total"]:
        return failed("no-labels")
    if not any(source is not None for row in after.values() for source in row[1]) and not all(row[2] for row in after.values()):
        return failed("empty")
    for name in COUNTS[2:]:  # The confirmed ones first: those are the ones that count.
        listed[name] = (sorted(listed[name], key=lambda row: (row["again"] is None, row["draft"])) if name in LOST else listed[name])[:NAMED]
    broken = counts["broken"]
    better = broken > 0 and counts["improved"] >= MUCH_BETTER * broken and gained >= MUCH_BETTER * sure
    # With saved results, a loss that passes would be blamed on the next pull request. There, saving the new ones is the way.
    why = "" if not broken else "told" if report_only else "drafts" if not sure else "better" if better and not (saved or strict) else ""
    once = lambda keys: len({ways.get(key, key) for key in keys} - asked.keys()) if ways else len(set(keys))  # noqa: E731
    return {
        "format": FORMAT, "version": 1, "state": "compared", "k": k, "counts": counts, **listed,
        "drafts": len({ways.get(key, key) for key, row in after.items() if row[3] == "draft"}), "added": once(result.get("new", [])),
        "removed": once(result.get("gone", [])) if removed is None else removed, "relabeled": relabeled, "numbers": numbers,
        "passfail": all(row[0] == [ranked.HIT] for row in before.values() if row[0]) and any(row[0] for row in before.values()), "saved": saved, "tests": tests, "better": better, "why": why, "resave": resave,
        "passes": not resave and (bool(why) or sure <= max_lost),
        # How many confirmed questions got worse, and how many there are. watching: nothing here can fail the check.
        "confirmed": [sure, known], "watching": report_only or not known, "kept": kept,
        "offers": sorted(offers, key=lambda one: ("lost", "better", "found").index(one["state"]))[:OFFERS],
        "watched": sum(question in watched for question in asked), "place": place if offer else "",
        "seen": {name: traced[name] for name in ("found", "missing")} if trace and len(traced["found"] + traced["missing"]) <= TRACED else None,
        "gained": traced["gained"][:TRACED], "guarded": [{"question": _short(name), "key": _key(name)} for name in asked if name in watched][:NAMED] * trace,
    }


def failed(reason: str) -> dict:
    return {"format": FORMAT, "version": 1, "state": "failed", "reason": reason}


def write(path: str | Path, report: dict) -> None:
    Path(path).write_text(json.dumps(report, ensure_ascii=False), encoding="utf8")


# --- Reading it back: from here on it is text from a stranger ---------------------------------------------------------


def _need(good: object, what: str) -> None:
    if not good:
        raise Refused(f"the report has a wrong {what}")


def _count(value: object, what: str, most: int = MAX_QUESTIONS) -> int:
    _need(type(value) is int and 0 <= value <= most, what)
    return value


def _text(value: object, what: str) -> str:
    _need(isinstance(value, str) and len(value) <= TEXT, what)
    return value


def check(data: object) -> dict:
    """The same report with only the known fields, each of the right type and size. Anything else is refused."""
    _need(isinstance(data, dict) and data.get("format") == FORMAT and data.get("version") == 1, "format")
    if data.get("state") == "failed":
        _need(data.get("reason") in REASONS, "reason")
        return failed(data["reason"])
    _need(data.get("state") == "compared" and isinstance(data.get("counts"), dict), "state")
    counts = {name: _count(data["counts"].get(name), f"count of {name}") for name in COUNTS}
    _need(counts["total"] and counts["total"] == sum(counts[name] for name in COUNTS[1:]), "total")
    clean = {"format": FORMAT, "version": 1, "state": "compared", "k": _count(data.get("k"), "k"), "counts": counts}
    _need(clean["k"], "k")
    for name in COUNTS[2:]:
        rows = data.get(name)
        _need(isinstance(rows, list) and len(rows) == min(counts[name], NAMED), f"list of {name}")
        clean[name] = [_lost(row) if name in LOST else _text(row, name) for row in rows]
    for name in ("drafts", "added", "removed", "relabeled"):
        clean[name] = _count(data.get(name), name)
    for name in ("numbers", "passfail", "saved", "better", "resave", "passes"):
        _need(type(data.get(name)) is bool, name)
        clean[name] = data[name]
    for name, known in (("tests", TESTS), ("why", WHY)):
        _need(data.get(name) in known, name)
        clean[name] = data[name]
    # A report of an older version does not have these: the two workflows can be of different versions while one is updated.
    clean["confirmed"] = None
    if data.get("confirmed") is not None:
        pair = data["confirmed"]
        _need(isinstance(pair, list) and len(pair) == 2 and _count(pair[0], "confirmed") <= _count(pair[1], "confirmed"), "confirmed")
        _need(pair[0] <= counts["broken"] and pair[1] <= counts["total"], "confirmed")
        clean["confirmed"] = list(pair)
    for name, usual in (("watching", False), ("kept", True)):
        _need(type(data.get(name, usual)) is bool, name)
        clean[name] = data.get(name, usual)
    offers = data.get("offers", [])
    _need(isinstance(offers, list) and len(offers) <= OFFERS, "offers")
    clean["offers"] = [_offer(one) for one in offers]
    clean["watched"], clean["place"] = _count(data.get("watched", 0), "watched", counts["total"]), _text(data.get("place", ""), "place")
    _need(PLACE.fullmatch(clean["place"]), "place")
    # What the history is made of. An older version does not send it.
    seen = data.get("seen")
    _need(seen is None or isinstance(seen, dict) and all(_traced(seen.get(name)) for name in ("found", "missing")), "seen")
    clean["seen"] = {name: list(seen[name]) for name in ("found", "missing")} if seen else None
    _need(_traced(data.get("gained", [])), "gained")
    clean["gained"], guarded = list(data.get("gained", [])), data.get("guarded", [])
    _need(isinstance(guarded, list) and len(guarded) <= NAMED and all(isinstance(one, dict) and _traced([one.get("key")]) for one in guarded), "guarded")
    clean["guarded"] = [{"question": _text(one.get("question"), "guarded"), "key": one["key"]} for one in guarded]
    _need(not clean["better"] or counts["improved"] >= MUCH_BETTER * counts["broken"] > 0, "better")
    _need(clean["why"] != "better" or clean["better"], "why")
    return clean


def _offer(one: object) -> dict:
    _need(isinstance(one, dict) and _whole(one.get("question")) and one.get("state") in STATES and type(one.get("abstain")) is bool, "offer")
    wanted = one.get("expected")
    _need(isinstance(wanted, list) and all(map(_whole, wanted)) and bool(wanted) != one["abstain"], "offer")
    _need(len("".join([one["question"], *wanted])) <= ROOM, "offer")
    return {"question": one["question"], "expected": list(wanted), "abstain": one["abstain"], "state": one["state"]}


def _again(value: object) -> dict | None:
    if value is None:
        return None
    _need(isinstance(value, dict) and value.get("because") in ("broke", "fixed"), "again")
    return {"because": value["because"], "pull": _count(value.get("pull", 0), "pull request", 10**9)}


def _lost(row: object) -> dict:
    _need(isinstance(row, dict) and isinstance(row.get("lost"), list) and len(row["lost"]) <= 100, "question")
    _need(type(row.get("draft")) is bool and type(row.get("abstain")) is bool, "question")
    _need(row["lost"] or row["abstain"], "question")
    lost = []
    for item in row["lost"]:
        _need(isinstance(item, dict), "source")
        ranks = {side: None if item.get(side) is None else _count(item[side], "rank") for side in ("before", "after")}
        runs = item.get("runs")
        if runs is not None:
            _need(isinstance(runs, list) and len(runs) == 2 and all(isinstance(side, list) and len(side) == 2 for side in runs), "runs")
            runs = [[_count(value, "runs") for value in side] for side in runs]
        lost.append({"source": _text(item.get("source"), "source"), **ranks, "runs": runs})
    now = None if row.get("now") is None else _text(row["now"], "source")
    ways = row.get("ways")
    if ways is not None:
        _need(isinstance(ways, list) and len(ways) == 2 and 0 < _count(ways[0], "ways") <= _count(ways[1], "ways"), "ways")
    key, marks = row.get("key", ""), row.get("marks", [])
    _need(_traced(marks) and len(marks) <= 100 and (_traced([key]) and marks or key == ""), "key")
    return {"key": key, "marks": list(marks), "question": _text(row.get("question"), "question"), "ways": ways, "again": _again(row.get("again")), "draft": row["draft"], "abstain": row["abstain"], "lost": lost, "now": now}


def read(path: str | Path) -> dict:
    """Read a report from disk. A file that is not there means that the check did not finish."""
    path = Path(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return failed("missing")
    _need(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_BYTES, "file")
    try:
        return check(json.loads(path.read_text(encoding="utf8")))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise Refused("the report is not valid JSON") from None


# --- The comment ------------------------------------------------------------------------------------------------------

# Text that GitHub leaves alone: no Markdown, and nothing it turns into a link, a mention, an issue or a commit.
_CALM = re.compile(r"(?:[^\W_]|[ ,;?!'’()%$€£¿¡=+\-–—.:“”«»])+")
_LINKS = re.compile(r"www\.|https?:|\bGH-\d|\b[0-9a-f]{7,40}\b|:[\w+-]+:|--|^[\s\d.)+\-=]+", re.I)


def show(value: str, *, code: bool = False) -> str:
    """Text from a stranger, on one line. In <code>, GitHub makes no links and notifies nobody."""
    value = "".join(" " if unicodedata.category(char)[0] in "CZ" else char for char in value)
    value = " ".join(value.split())
    value = value[:157] + "..." if len(value) > 160 else value
    if not value:
        return "<code>?</code>"
    if not code and _CALM.fullmatch(value) and not _LINKS.search(value):
        return value
    return "<code>" + re.sub(r"[!-/:-@\[-`{-~]", lambda char: f"&#{ord(char[0])};", value) + "</code>"


def _ordinal(rank: int) -> str:
    return f"{rank}{'th' if 10 <= rank % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(rank % 10, 'th')}"


WORDS = {
    "en": {
        "broken": "🔴 Memora: {n} of {total} {what} got worse",
        "both": "🔴 Memora: {n} of {total} {what} got worse, {m} improved",
        "better": "Memora: {m} of {total} {what} improved, {n} got worse",
        "doubt": "🟡 Memora: {n} of {total} {what} got worse, and it can't tell if the search or the tests did it",
        "retested": "🟡 Memora: the tests changed, not the search. {n} of {total} {what} got worse",
        "fine": "🟢 Memora: none of the {total} {what} got worse",
        "watching": "🔵 Memora is only watching: none of the {total} {what} got worse",
        "let": "{title}, and this check did not stop it",
        "shaky": "🟡 Memora: {n} of {total} {what} can't be judged",
        "nothing": "⚪ Memora: none of the {total} {what} finds its source, before or now",
        "failed": "⚪ Memora: not checked",
        "accepted": "🟠 Memora: {n} of {total} {what} got worse, and this pull request accepts it",
        "hello": "This is the first check since Memora was added. From now on it comments only when something gets worse, gets better or can't be checked.",
        "right": ("{n} still finds its source.", "{n} still find their source."),
        "improved": ("{n} now finds a source it was missing.", "{n} now find a source they were missing."),
        "already": ("{n} was already missing its source and still is.", "{n} were already missing their source and still are."),
        "unsure": ("{n} changes when asked twice, so it isn't counted.", "{n} change when asked twice, so they aren't counted."),
        "what": "search tests",
        "pass-fail": {  # Your own tests said only pass or fail, so nothing here is about sources.
            "what": "tests", "right": ("{n} still passes.", "{n} still pass."), "improved": ("{n} now passes.", "{n} now pass."),
            "already": ("{n} already failed and still does.", "{n} already failed and still do."),
            "nothing": "⚪ Memora: all {total} tests fail, before and now", "scope": "Compares what your own tests said, pass or fail.",
            "same-code": "With the tests from before, this pull request's code still passes them.",
        },
        "before": "Before", "now": "Now", "draft": "draft",
        "found": "{source} came {rank}", "gone": "{source} is not found", "fell": "{source} fell to {rank}, and only the first {k} are used",
        "times": "{source} in {hits} of {runs} runs", "instead": "First comes {source}", "nothing-now": "nothing is found",
        "passed": "passed", "fails": "fails", "quiet": "found nothing, as it should", "talks": "returns {source}", "a-source": "a source",
        "more": "and {n} more.", "more-run": "and {n} more, named in the full run.", "rest": "And {n} more", "to": "not found", "ways": "in {n} of the {m} ways it was asked",
        "removed": ("This pull request takes {n} question out of the check.", "This pull request takes {n} questions out of the check."),
        "added": ("{n} new question has nothing to compare with yet.", "{n} new questions have nothing to compare with yet."),
        "edits": "This pull request also edits the check itself. Read that part too.",
        "relabeled": ("{n} question now expects another source.", "{n} questions now expect another source."),
        "same-code": "With the tests from before, this pull request's code still finds them.",
        "only-tests": "This pull request changes only the tests.",
        "cant-tell": "This pull request changes the code and the tests, and the saved results come from the old tests. Change them in two pull requests, or set Memora up with --no-baseline, and it will say which one did it.",
        "cant-tell-files": "The two files don't hold the same questions. Run the new code with the old tests and add that file with --control, and it will say which one did it.",
        "resave": "Save the results of the new tests here, with <code>memora-checks run --accept</code>, or the next pull request will look guilty.",
        "both-asked": "Before and now were both asked with this pull request's tests.",
        "much-better": "It doesn't block the merge, because at least {much} improved for each one that got worse. Look at what got worse before you merge.",
        "also": {"accepted": ("{n} got worse and this pull request accepts it", "{n} got worse and this pull request accepts them"),
                 "retested": ("{n} got worse only because the tests changed", "{n} got worse only because the tests changed")},
        "drafts-pass": "It doesn't block the merge: nobody has confirmed these questions yet.",
        "confirm": "To make one count, keep it in <code>retrieval-check/questions.json</code> without its <code>draft</code> line.",
        "none-yet": "Confirmed: none yet.", "all-confirmed": "Confirmed: all {n}.",
        "confirmed": "Confirmed: {n} of {m} got worse.", "of-drafts": "Drafts: {n} of {m} got worse.", "never": "A draft never fails this check.",
        "rest-loose": "Watched for good: {n} of {m} got worse. The other {r} are not in the repository yet, so they can't fail this check: {w} got worse.",
        "not-kept-rest": "The page of the run has the files to add the rest.",
        "again": {"broke": ("broke before", "broke before, in pull request {pull}"), "fixed": ("fixed before", "fixed before, in pull request {pull}")},
        "watched": ("{n} broke once and is watched for good.", "{n} broke once and are watched for good."),
        "should": "Should it always find {source}?", "should-quiet": "Should it always find nothing?", "watch": "Watch it for good",
        "how": "Each link opens GitHub with the file ready. Press **Commit changes**, and from then on losing that question fails this check.",
        "back": ("**{n} question broke here and came back.** Until somebody watches it, the next change that breaks it is only told.",
                 "**{n} questions broke here and came back.** Until somebody watches them, the next change that breaks them is only told."),
        "fixed": ("**This pull request fixes {n} question.** Until somebody watches it, the next change that breaks it is only told.",
                  "**This pull request fixes {n} questions.** Until somebody watches them, the next change that breaks them is only told."),
        "not-kept": "These questions are not in the repository yet, so none of them can fail this check. The page of the run has the files to add.",
        "only-told": "This project only asks to be told, so nothing here can fail this check.",
        "looked": "While it is only watching, the green check means that it looked, not that it protects you.",
        "on-purpose": "It saves these results as the new normal, or changes what those questions expect, so the check passes. Merge it only if you agree.",
        "pass": "It doesn't block the merge: this project only asks to be told.",
        "unconfirmed": ("{n} question is a draft that nobody has confirmed.", "{n} questions are drafts that nobody has confirmed."),
        "others": "The ones that improved or can't be blamed on this change", "groups": {"improved": "Now better", "already": "Already missing", "shaky": "Changes when asked twice"},
        "meant": "Is this change on purpose?",
        "accept": "Run <code>memora-checks run --accept</code> and commit <code>retrieval-check/baseline.jsonl</code>. The reviewer will see both.",
        "numbers": "Q1 is the first question in the project's own list and S1 its first expected source.",
        "reasons": {
            "crashed": "The check stopped with an error, so nothing here says that this change is safe.",
            "missing": "The check didn't finish, so nothing here says that this change is safe.",
            "empty": "The search returned nothing for every question. The index was probably not built. If it was, this change breaks all of them.",
            "no-baseline": "There are no saved results to compare with. Save them with <code>memora-checks run --accept</code>.",
            "no-labels": "No question says which source it should find, so there is nothing to judge.",
            "refused": "The result can't be read, so nothing here says that this change is safe.",
        },
        "scope": "Looks at which source the search finds, not at how the answer is worded.", "commit": "Measured commit {commit}", "against": "Measured commit {commit} against {base}", "log": "Full run", "by": "Checked with",
    },
    "es": {
        "broken": "🔴 Memora: empeor{aron} {n} de {total} {what}",
        "both": "🔴 Memora: empeor{aron} {n} de {total} {what} y mejor{maron} {m}",
        "better": "Memora: mejor{maron} {m} de {total} {what} y empeor{aron} {n}",
        "doubt": "🟡 Memora: empeor{aron} {n} de {total} {what}, y no se sabe si fue la búsqueda o las pruebas",
        "retested": "🟡 Memora: cambiaron las pruebas, no la búsqueda. Empeor{aron} {n} de {total} {what}",
        "fine": "🟢 Memora: no empeoró ninguna de las {total} {what}",
        "watching": "🔵 Memora sólo observa: no empeoró ninguna de las {total} {what}",
        "let": "{title}, y esta revisión no lo frenó",
        "shaky": "🟡 Memora: no se puede juzgar {n} de {total} {what}",
        "nothing": "⚪ Memora: ninguna de las {total} {what} encuentra su fuente, ni antes ni ahora",
        "failed": "⚪ Memora: sin revisar",
        "accepted": "🟠 Memora: empeor{aron} {n} de {total} {what}, y este pull request lo acepta",
        "hello": "Es la primera revisión desde que se agregó Memora. Desde ahora sólo comenta cuando algo empeora, mejora o no se puede revisar.",
        "right": ("{n} sigue encontrando su fuente.", "{n} siguen encontrando su fuente."),
        "improved": ("{n} ahora encuentra una fuente que le faltaba.", "{n} ahora encuentran una fuente que les faltaba."),
        "already": ("A {n} ya le faltaba su fuente y le sigue faltando.", "A {n} ya les faltaba su fuente y les sigue faltando."),
        "unsure": ("{n} cambia al preguntar dos veces, así que no cuenta.", "{n} cambian al preguntar dos veces, así que no cuentan."),
        "what": "pruebas de búsqueda",
        "pass-fail": {
            "what": "pruebas", "right": ("{n} sigue pasando.", "{n} siguen pasando."), "improved": ("{n} ahora pasa.", "{n} ahora pasan."),
            "already": ("{n} ya fallaba y sigue igual.", "{n} ya fallaban y siguen igual."),
            "nothing": "⚪ Memora: fallan las {total} pruebas, antes y ahora", "scope": "Compara lo que dijeron tus propias pruebas, pasa o falla.",
            "same-code": "Con las pruebas de antes, el código de este pull request las sigue pasando.",
        },
        "before": "Antes", "now": "Ahora", "draft": "borrador",
        "found": "{source} salía en el lugar {rank}", "gone": "{source} ya no aparece", "fell": "{source} bajó al lugar {rank}, y sólo se usan los primeros {k}",
        "times": "{source} en {hits} de {runs} corridas", "instead": "Primero sale {source}", "nothing-now": "no encuentra nada",
        "passed": "pasaba", "fails": "falla", "quiet": "no encontraba nada, como debe ser", "talks": "devuelve {source}", "a-source": "una fuente",
        "more": "y {n} más.", "more-run": "y {n} más, con su nombre en la corrida completa.", "rest": "Y {n} más", "to": "no aparece", "ways": "en {n} de las {m} formas en que se preguntó",
        "removed": ("Este pull request quita {n} pregunta de la revisión.", "Este pull request quita {n} preguntas de la revisión."),
        "added": ("{n} pregunta nueva todavía no tiene con qué compararse.", "{n} preguntas nuevas todavía no tienen con qué compararse."),
        "edits": "Este pull request también cambia la propia revisión. Lee esa parte.",
        "relabeled": ("{n} pregunta ahora espera otra fuente.", "{n} preguntas ahora esperan otra fuente."),
        "same-code": "Con las pruebas de antes, el código de este pull request las sigue encontrando.",
        "only-tests": "Este pull request sólo cambia las pruebas.",
        "cant-tell": "Este pull request cambia el código y las pruebas, y los resultados guardados son de las pruebas viejas. Cámbialos en dos pull requests, o instala Memora con --no-baseline, y dirá cuál fue.",
        "cant-tell-files": "Los dos archivos no tienen las mismas preguntas. Corre el código nuevo con las pruebas viejas y agrega ese archivo con --control, y dirá cuál fue.",
        "resave": "Guarda aquí los resultados de las pruebas nuevas, con <code>memora-checks run --accept</code>, o el siguiente pull request parecerá culpable.",
        "both-asked": "Antes y ahora se preguntó con las pruebas de este pull request.",
        "much-better": "No bloquea la unión, porque mejoraron al menos {much} por cada una que empeoró. Mira lo que empeoró antes de unirlo.",
        "also": {"accepted": ("{n} empeoró y este pull request lo acepta", "{n} empeoraron y este pull request lo acepta"),
                 "retested": ("{n} empeoró sólo porque cambiaron las pruebas", "{n} empeoraron sólo porque cambiaron las pruebas")},
        "drafts-pass": "No bloquea la unión: nadie ha confirmado estas preguntas todavía.",
        "confirm": "Para que una cuente, déjala en <code>retrieval-check/questions.json</code> sin su línea <code>draft</code>.",
        "none-yet": "Confirmadas: ninguna todavía.", "all-confirmed": "Confirmadas: las {n}.",
        "confirmed": "Confirmadas con pérdida: {n} de {m}.", "of-drafts": "Borradores con pérdida: {n} de {m}.", "never": "Un borrador nunca hace fallar esta revisión.",
        "rest-loose": "Vigiladas con pérdida: {n} de {m}. Las otras {r} todavía no están en el repositorio y no pueden hacer fallar esta revisión: empeoraron {w}.",
        "not-kept-rest": "La página de la corrida tiene los archivos para agregar las demás.",
        "again": {"broke": ("ya se había roto", "ya se había roto, en el pull request {pull}"), "fixed": ("ya se había arreglado", "ya se había arreglado, en el pull request {pull}")},
        "watched": ("{n} ya se rompió una vez y queda vigilada para siempre.", "{n} ya se rompieron una vez y quedan vigiladas para siempre."),
        "should": "¿Siempre debe encontrar {source}?", "should-quiet": "¿Siempre debe salir vacía?", "watch": "Vigílala para siempre",
        "how": "Cada liga abre GitHub con el archivo listo. Oprime **Commit changes** y, desde ahí, perder esa pregunta hace fallar esta revisión.",
        "back": ("**{n} pregunta se rompió aquí y ya volvió.** Mientras nadie la vigile, el siguiente cambio que la rompa sólo avisa.",
                 "**{n} preguntas se rompieron aquí y ya volvieron.** Mientras nadie las vigile, el siguiente cambio que las rompa sólo avisa."),
        "fixed": ("**Este pull request arregla {n} pregunta.** Mientras nadie la vigile, el siguiente cambio que la rompa sólo avisa.",
                  "**Este pull request arregla {n} preguntas.** Mientras nadie las vigile, el siguiente cambio que las rompa sólo avisa."),
        "not-kept": "Estas preguntas todavía no están en el repositorio, así que ninguna puede hacer fallar esta revisión. La página de la corrida tiene los archivos para agregarlas.",
        "only-told": "Este proyecto sólo pide que se le avise, así que nada aquí puede hacer fallar esta revisión.",
        "looked": "Mientras sólo observa, el verde significa que miró, no que te protege.",
        "on-purpose": "Guarda estos resultados como lo normal, o cambia lo que esas preguntas esperan, así que la revisión pasa. Únelo sólo si estás de acuerdo.",
        "pass": "No bloquea la unión: este proyecto sólo pide que se le avise.",
        "unconfirmed": ("{n} pregunta es un borrador que nadie ha confirmado.", "{n} preguntas son borradores que nadie ha confirmado."),
        "others": "Las que mejoraron o no son culpa de este cambio", "groups": {"improved": "Mejoraron", "already": "Ya fallaban", "shaky": "Cambian al preguntar dos veces"},
        "meant": "¿El cambio es a propósito?",
        "accept": "Corre <code>memora-checks run --accept</code> y sube <code>retrieval-check/baseline.jsonl</code>. Quien revise verá los dos.",
        "numbers": "Q1 es la primera pregunta de la lista del proyecto y S1 su primera fuente esperada.",
        "reasons": {
            "crashed": "La revisión se detuvo con un error, así que nada aquí dice que este cambio sea seguro.",
            "missing": "La revisión no terminó, así que nada aquí dice que este cambio sea seguro.",
            "empty": "La búsqueda no devolvió nada en ninguna pregunta. Es probable que no se haya construido el índice. Si se construyó, este cambio las rompe todas.",
            "no-baseline": "No hay resultados guardados con qué comparar. Guárdalos con <code>memora-checks run --accept</code>.",
            "no-labels": "Ninguna pregunta dice qué fuente debe encontrar, así que no hay qué juzgar.",
            "refused": "El resultado no se puede leer, así que nada aquí dice que este cambio sea seguro.",
        },
        "scope": "Mira qué fuente encuentra la búsqueda, no cómo está escrita la respuesta.", "commit": "Se midió el commit {commit}", "against": "Se midió el commit {commit} contra {base}", "log": "Corrida completa", "by": "Revisado con",
    },
}


def _named(row: dict, words: dict) -> str:
    again = [words["again"][row["again"]["because"]][row["again"]["pull"] > 0].format(pull=row["again"]["pull"])] if row["again"] else []
    return " · ".join([f"**{show(row['question'])}**", *([words["draft"]] if row["draft"] else []), *again,
                       *([words["ways"].format(n=row["ways"][0], m=row["ways"][1])] if row["ways"] else [])])


def _brief(row: dict, words: dict, lang: str) -> str:
    """The same loss in one line, for the ones after the first few."""
    place = _ordinal if lang == "en" else str
    if row["abstain"]:
        return f"- {_named(row, words)}: {words['talks'].format(source=show(row['now'], code=True) if row['now'] else words['a-source'])}"
    item = row["lost"][0]
    if not item["source"]:
        return f"- {_named(row, words)}"
    if item["runs"]:
        before, now = (f"{hits}/{runs}" for hits, runs in item["runs"])
    else:
        before, now = (place(item[side]) if item[side] else words["to"] for side in ("before", "after"))
    return f"- {_named(row, words)}: {show(item['source'], code=True)} {before} → {now}"


def _case(row: dict, k: int, words: dict, lang: str) -> list[str]:
    place = _ordinal if lang == "en" else str
    lines = [_named(row, words)]
    source = show(row["now"], code=True) if row["now"] else words["a-source"]
    if row["abstain"]:
        return [*lines, f"{words['before']}: {words['quiet']}", f"{words['now']}: {words['talks'].format(source=source)}"]
    if not row["lost"][0]["source"]:  # Your own test said only pass or fail.
        return [*lines, f"{words['before']}: {words['passed']}", f"{words['now']}: {words['fails']}"]
    before, now = [], []
    for item in row["lost"][:3]:
        name = show(item["source"], code=True)
        if item["runs"]:
            for side, (hits, runs) in zip((before, now), item["runs"]):
                side.append(words["times"].format(source=name, hits=hits, runs=runs))
            continue
        if item["before"]:
            before.append(words["found"].format(source=name, rank=place(item["before"])))
        now.append(words["fell"].format(source=name, rank=place(item["after"]), k=k) if item["after"] and item["after"] > k
                   else words["gone"].format(source=name))
    if row["lost"][0]["runs"]:
        pass  # One of several runs says little about what usually comes first.
    elif row["now"] is None:
        now = [words["nothing-now"]]
    elif row["now"] not in [item["source"] for item in row["lost"]]:
        now.append(words["instead"].format(source=source))
    return [*lines, *([f"{words['before']}: {'. '.join(before)}"] if before else []), f"{words['now']}: {'. '.join(now)}"]


def _watch(one: dict, words: dict, add: str, place: str, pull: int, on: str) -> str:
    """The question to whoever reviews, and the link that says yes: GitHub's own page for a new file, with everything written."""
    name, text = watch_file(one["question"], one["expected"], one["abstain"], "fixed" if one["state"] == "better" else "broke", pull, on)
    url = f"{add}?" + "&".join(f"{key}={urllib.parse.quote(value, safe='')}" for key, value in (("filename", f"{place}{WATCHED}/{name}"), ("value", text)))
    if not add or len(url) > LINK:
        return ""
    ask = words["should-quiet"] if one["abstain"] else words["should"].format(source=", ".join(show(name, code=True) for name in one["expected"][:3]) + ", ..." * (len(one["expected"]) > 3))
    return f"{ask} [{words['watch']}]({url})"


def _standing(report: dict, words: dict) -> str:
    """How many questions somebody has confirmed and how many are drafts, so that a green check is not taken for more than it is."""
    worse, known = report["confirmed"]
    total, broken = report["counts"]["total"], report["counts"]["broken"]
    if report["watched"] and not report["kept"]:
        return words["rest-loose"].format(n=worse, m=known, r=total - known, w=broken - worse)
    since = [words["watched"][report["watched"] != 1].format(n=report["watched"])] if report["watched"] else []
    if known == total:
        return " ".join([words["all-confirmed"].format(n=known), *since])
    return " ".join([words["confirmed"].format(n=worse, m=known) if known else words["none-yet"], words["of-drafts"].format(n=broken - worse, m=total - known),
                     *([] if report["why"] == "drafts" or not report["kept"] else [words["never"]]), *since])


def render(report: dict, *, lang: str = "en", commit: str = "", base: str = "", run_url: str = "", edits: bool = False, link: bool = True, hello: bool = False, most: int = BRIEF,
           add: str = "", pull: int = 0, on: str = "", seen: set[str] | frozenset = frozenset(), past: str = "") -> str:
    """The Markdown of the comment. The first line is the verdict, and says only what was really checked.

    most: questions named in one line each, in every list. The page of the run has room for more than a comment.
    add: GitHub's page for a new file, to offer to watch a question for good. seen: the questions that broke earlier in this pull request.
    past: a line about the whole project, from its history.
    """
    words = {**WORDS[lang], **(WORDS[lang]["pass-fail"] if report.get("passfail") else {})}
    say = lambda name, n: words[name][n != 1].format(n=n)  # noqa: E731
    parts: list[str] = []
    if report["state"] == "failed":
        parts += [f"### {words['failed']}", words["reasons"][report["reason"]]]
    else:
        # One that was watched from this same pull request did not break "before".
        report = {**report, **{name: [{**row, "again": None} if pull and row["again"] and row["again"]["pull"] == pull else row for row in report[name]] for name in LOST}}
        counts, total = report["counts"], report["counts"]["total"]
        first = next((name for name in LOST if counts[name]), None)  # The loss that the title is about.
        lost, gained = counts[first] if first else 0, counts["improved"]
        name, n = "fine", 0
        if first == "broken":
            name, n = "doubt" if report["tests"] == "doubt" else "better" if report["better"] else "both" if gained else "broken", lost
        elif first:
            name, n = first, lost
        elif not counts["right"] and not gained and counts["already"] and not counts["shaky"]:
            name = "nothing"
        elif counts["shaky"]:
            name, n = "shaky", counts["shaky"]
        elif report["watching"]:
            name = "watching"
        title = ("🟠 " if report["passes"] else "🔴 ") * (name == "better") + words[name].format(
            n=n, m=gained, total=total, what=words["what"], aron="ó" if n == 1 else "aron", maron="ó" if gained == 1 else "aron")
        if name in ("broken", "both") and report["passes"]:
            title = words["let"].format(title=title)
        parts.append(f"### {title}")
        if report["confirmed"]:
            parts.append(_standing(report, words))
        if first == "retested":
            parts.append(words["only-tests" if report["tests"] == "only" else "same-code"])
        elif first == "broken" and report["tests"] == "doubt":
            parts.append(words["cant-tell" if report["saved"] else "cant-tell-files"])
        groups = (("right", "right"), ("improved", "improved"), ("already", "already"), ("unsure", "shaky"))
        parts.append(" ".join(say(word, counts[name]) for word, name in groups if counts[name]))
        left = lambda name, shown: [f"- {words['more-run' if run_url and not report['numbers'] else 'more'].format(n=counts[name] - shown)}"] * (counts[name] > shown)  # noqa: E731
        ask = {one["question"]: _watch(one, words, add, report["place"], pull, on) for one in report["offers"]} if add else {}
        yes = lambda row, name: [ask[row["question"]]] if name == "broken" and ask.get(row["question"]) else []  # noqa: E731
        cases = lambda name, rows: ["<br>".join([*_case(row, report["k"], words, lang), *yes(row, name)]) for row in rows]  # noqa: E731
        fold = lambda title, name, rows: "\n\n".join([  # noqa: E731
            f"<details><summary>{title}</summary>", "\n".join([*(". ".join([_brief(row, words, lang), *yes(row, name)]) for row in rows[:most]), *left(name, len(report[name]) - len(rows[most:]))]), "</details>"])
        if first:
            parts += cases(first, report[first][:SHOWN])
            if lost > SHOWN:
                parts.append(fold(words["rest"].format(n=lost - SHOWN), first, report[first][SHOWN:]))
        for name in LOST:
            if counts[name] and name != first:
                parts.append(fold(words["also"][name][counts[name] != 1].format(n=counts[name]), name, report[name]))
        offered = counts["broken"] and any(ask.get(row["question"]) for row in report["broken"][:SHOWN + most])
        for name, good in (("back", lambda one: one["state"] == "found" and _key(one["question"]) in seen), ("fixed", lambda one: one["state"] == "better")):
            came = [one for one in report["offers"] if ask.get(one["question"]) and good(one)]
            if came:
                offered = True
                parts.append(say(name, len(came)) + "\n\n" + "\n".join(f"- **{show(one['question'])}**<br>{ask[one['question']]}" for one in came[:most]))
        if offered:
            parts.append(words["how"])
        notes = []
        if not report["kept"]:
            notes.append(words["not-kept-rest" if report["watched"] else "not-kept"])
        elif counts["broken"] and report["why"]:
            notes.append(words[{"drafts": "drafts-pass", "better": "much-better", "told": "pass"}[report["why"]]].format(much=MUCH_BETTER))
        elif first == "accepted":
            notes.append(words["on-purpose"])
        elif report["watching"] and (report["confirmed"] is None or report["confirmed"][1]):
            notes.append(words["only-told"])
        elif report["drafts"] and not report["confirmed"]:
            notes.append(say("unconfirmed", report["drafts"]))
        if report["kept"] and report["confirmed"] and not report["confirmed"][1] and not offered:
            notes.append(words["confirm"])
        notes += [say(name, report[name]) for name in ("added", "removed", "relabeled") if report[name]]
        if report["resave"]:
            notes.append(words["resave"])
        if report["tests"] == "both":
            notes.append(words["both-asked"])
        if report["numbers"]:
            notes.append(words["numbers"])
        parts.append(" ".join(notes))
    if hello:
        parts.append(words["hello"] + f" {words['looked']}" * bool(report.get("watching")))
    if edits:
        parts.append(f"⚠️ {words['edits']}")
    if report["state"] == "compared":
        rest = []
        for name, title in words["groups"].items():
            if report[name]:
                rest += [f"**{title}**", "\n".join([*(f"- {show(text)}" for text in report[name][:most]), *left(name, len(report[name][:most]))])]
        if rest:
            parts.append("\n\n".join([f"<details><summary>{words['others']}</summary>", *rest, "</details>"]))
        if report["counts"]["broken"] and report["saved"] and not report["passes"]:
            parts.append(f"<details><summary>{words['meant']}</summary>\n\n{words['accept']}\n\n</details>")
    parts.append(past)
    foot = [words["scope"]] if report["state"] == "compared" else []
    foot += [words["against" if base else "commit"].format(commit=commit[:7], base=show(base, code=True))] if commit else []
    foot += [f"[{words['log']}]({run_url})"] if run_url else []
    foot += [f"{words['by']} [Memora Checks]({HOME})"] if link else []
    parts.append(f"<sub>{' · '.join(foot)}</sub>" if foot else "")
    return "\n\n".join([MARKER, *filter(None, parts)]) + "\n"


# --- GitHub -----------------------------------------------------------------------------------------------------------


class Api:
    """The few calls to GitHub's REST API that this needs."""

    def __init__(self, token: str, base: str = "https://api.github.com") -> None:
        self.token, self.base = token, base.rstrip("/")

    def __call__(self, method: str, path: str, body: dict | None = None) -> object:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(f"{self.base}{path}", data=data, method=method, headers={
            **({"Authorization": f"Bearer {self.token}"} if self.token else {}), "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "memora-checks", "Content-Type": "application/json",
        })
        for wait in (2, 6, None) if method != "POST" else (None,):  # A POST that did arrive must not be sent twice.
            try:
                with urllib.request.urlopen(request, timeout=30) as answer:
                    return json.loads(answer.read() or b"null")
            except urllib.error.HTTPError as error:
                if wait is None or error.code < 500:
                    raise
            except urllib.error.URLError:
                if wait is None:
                    raise
            time.sleep(wait)
        raise AssertionError

    def pages(self, path: str, most: int):
        for page in range(1, most + 1):
            rows = self("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
            yield from rows
            if len(rows) < 100:
                return


def _same(api: Callable, repo: str, run: dict) -> dict | None:
    """The one open pull request whose latest commit is the one that was checked."""
    head = run["head_repository"]
    query = urllib.parse.urlencode({"state": "open", "head": f"{head['owner']['login']}:{run['head_branch']}"})
    found = [pull for pull in api.pages(f"/repos/{repo}/pulls?{query}", 1)
             if pull["head"]["sha"] == run["head_sha"] and (pull["head"]["repo"] or {}).get("id") == head["id"]]
    return found[0] if len(found) == 1 else None


def _new_file(pull: dict, repo: str) -> str:
    """GitHub's page for a new file: on the branch of the pull request, or on its target when it comes from a fork."""
    head, base = pull["head"], pull.get("base") or {}
    branch = head.get("ref") if (head.get("repo") or {}).get("full_name") == repo else base.get("ref")
    server = os.environ.get("GITHUB_SERVER_URL") or "https://github.com"
    return f"{server}/{urllib.parse.quote(repo)}/new/{urllib.parse.quote(branch)}" if branch else ""


def _remembered(body: str) -> set[str]:
    """The questions that an earlier push of this pull request broke, as our own comment says."""
    found = re.search(re.escape(MEMORY).replace(r"\{\}", r"([0-9a-f]{12}(?: [0-9a-f]{12})*)") + r"\s*$", body)
    return set(found[1].split()) if found else set()


def _first(api: Callable, repo: str, workflow: str) -> bool:
    """Whether no earlier run of this workflow reached its end: the first pull request since it was added."""
    try:
        return not api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?status=success&per_page=1")["total_count"]
    except urllib.error.HTTPError:
        return False


def publish(api: Callable, repo: str, run: dict, report: dict | None, *, lang: str = "en", link: bool = True, always: bool = False,
            workflow: str = "memora-comment.yml", tests: list[str] | tuple = (), history: bool = False) -> str:
    """Write the comment, or update the one that is there. Returns what it did, in a line for the log.

    history: also keep one issue of the project with everything that its comments say was lost.
    """
    from . import history as caught

    if run.get("event") != "pull_request" or not run.get("head_repository"):
        return "Nothing to do: that run was not for a pull request."
    if run.get("conclusion") not in ("success", "failure", "timed_out", "startup_failure"):
        return f"Nothing to do: that run ended as {run.get('conclusion')}."
    pull = _same(api, repo, run)
    if pull is None:
        return "Nothing to do: no open pull request ends in that commit. A newer push has its own check."
    number = int(pull["number"])
    # A question that is added to be watched makes the check ask for more, so it is not a change to look at twice.
    more = lambda file: file.get("status") == "added" and re.search(rf"(^|/){WATCHED}/[^/]+\.json$", file["filename"])  # noqa: E731
    edits = any(CHECK_FILES.search(name) or name == run.get("path") or any(f"{name}/".startswith(f"{path.strip('/')}/") for path in tests) for file in api.pages(f"/repos/{repo}/pulls/{number}/files", 30) if not more(file)
                for name in (file["filename"], file.get("previous_filename") or ""))
    refused = report is None
    report = failed("missing") if refused else report
    if run["conclusion"] != "success" and report["state"] == "compared" and report["passes"]:
        report = failed("missing")  # It says that it passed, and GitHub says that the job did not.
    if refused:
        report["reason"] = "refused"
    hello = _first(api, repo, workflow)
    # Anybody can write our marker in a comment. Only the bot's own is ours to change.
    mine = next((comment for comment in api.pages(f"/repos/{repo}/issues/{number}/comments", 30)
                 if (comment["user"] or {}).get("login") == BOT and comment["body"].startswith(MARKER)), None)
    seen = _remembered(mine["body"]) if mine else set()
    day = str(run.get("created_at") or "")[:10]
    calm = report["state"] == "compared" and not any(report["counts"][name] for name in (*LOST, "improved"))
    # When there will be no comment, only the issue can change.
    record, report, past = ("", report, "") if calm and not mine and not history else caught.update(
        api, repo, number, report, mine["body"] if mine else "", str(run.get("created_at") or ""), lang, history)
    body = render(report, hello=hello, lang=lang, commit=run["head_sha"], base=(pull.get("base") or {}).get("ref", ""), run_url=run["html_url"], edits=edits, link=link,
                  add=_new_file(pull, repo), pull=number, on=day if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else time.strftime("%Y-%m-%d", time.gmtime()), seen=seen, past=past)
    lost = [_key(one["question"]) for one in report.get("offers", []) if one["state"] == "lost"]
    if record:
        body += "\n" + record + "\n"
    if lost or seen:
        body += "\n" + MEMORY.format(" ".join([*lost, *sorted(seen - set(lost))][:NAMED])) + "\n"
    if mine and mine["body"].strip() == body.strip():
        return f"The comment on pull request {number} already says this."
    if mine:
        api("PATCH", f"/repos/{repo}/issues/comments/{int(mine['id'])}", {"body": body})
        return f"Updated the comment on pull request {number}."
    if calm and not hello and not edits and not always:
        return "No comment: no question broke or got better. The green check says it. For a comment every time, add --always."
    api("POST", f"/repos/{repo}/issues/{number}/comments", {"body": body})
    return f"Commented on pull request {number}."


# --- Command ----------------------------------------------------------------------------------------------------------


def _save(args: argparse.Namespace) -> int:
    fields = ranked._pairs(args.fields) if args.fields else {}
    k = 1 if args.k is None and "hit" in fields else args.k
    if len(args.files) != 2 or not k or k < 1:
        raise ValueError("--save needs two result files and --k")
    ways: dict[str, str] = {}
    read_runs = lambda name: [_load(file, fields, args.way, ways) for file in ranked._files(name)]  # noqa: E731
    before, after = map(read_runs, args.files)
    control = read_runs(args.control) if args.control else None
    try:
        *pair, result, moved = _compared(before, control or after, k)
        retested, more = {}, {}
        if control:
            _, last, other, moved = _compared(control, after, k)
            retested = {case["id"]: (case, last[0][case["id"]]) for kind in ("worse", "mixed") for case in other[kind]}
            gone = before[0].keys() - after[0].keys()
            more = {"retested": retested, "accepted": moved | gone, "removed": len({ways.get(key, key) for key in gone})}
            result["new"] = sorted(after[0].keys() - before[0].keys())
    except ValueError as error:
        if "names an expected source" not in str(error):
            raise
        write(args.save, failed("no-labels"))
        return 2
    tests = "doubt" if not control and (moved or result["new"] or result["gone"]) else "same"
    report = summarize(pair[0][0], pair[1][0], result, numbers=args.numbers, max_lost=args.max_lost, strict=args.strict,
                       tests=tests, relabeled=len({ways.get(key, key) for key in moved}), ways=ways, trace=len(before) == len(after) == 1, **more)
    if not report.get("drafts"):
        report |= {"confirmed": None, "watching": False} if report["state"] == "compared" else {}  # Your own tests: there is nothing to tell apart.
    write(args.save, report)
    print("\n".join(ranked._summary_lines(result)) if args.numbers else ranked.text(result))
    return 2 if report["state"] == "failed" else int(not report["passes"])


def _load(path: Path, fields: dict, way: str | None, ways: dict[str, str]) -> dict:
    """A run as ranked.load reads it. With way, the same id may come once for each value of that field."""
    if not way:
        return ranked.load(path, fields)
    rows = []
    for number, row in ranked._document(path, fields)[0]:
        if isinstance(row, dict) and row.get("event", "question") == "question":
            question, value = ranked._at(row, fields.get("id", "id")), ranked._at(row, way)
            if not isinstance(question, str) or not question or not isinstance(value, (str, int)):
                raise ValueError(f"line {number} needs a text id and a value in {way}")
            key = f"{question} ({value})"
            ways[key] = question
            rows.append({**row, "memora_way": key})
    with tempfile.TemporaryDirectory() as folder:
        one = Path(folder, "run.json")
        one.write_text(json.dumps(rows), encoding="utf8")
        return ranked.load(one, {**{name: at for name, at in fields.items() if name != "rows"}, "id": "memora_way"})


def _compared(before: list[dict], after: list[dict], k: int) -> tuple[list[dict], list[dict], dict, set[str]]:
    """The questions that both sides hold and expect the same from, and the ones that now expect another source."""
    before, after, extra = ranked.shared(before, after)
    moved = {key for key, row in before[0].items() if None not in (row[0], after[0][key][0]) and row[0] != after[0][key][0]}
    before, after = ([{key: row for key, row in run.items() if key not in moved} for run in side] for side in (before, after))
    if not before[0]:
        raise ValueError("no question names an expected source that both sides share")
    return before, after, {**ranked.compare_runs(before, after, k), **extra}, moved


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="memora-checks comment", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", metavar="REPORT", help="the report of memora-checks run --pr-comment")
    parser.add_argument("--preview", action="store_true", help="print the comment and publish nothing")
    parser.add_argument("--lang", choices=sorted(WORDS), default="en", help="language of the comment (default en)")
    parser.add_argument("--no-link", action="store_true", help="leave out the line that names Memora Checks")
    parser.add_argument("--always", action="store_true", help="comment also when no question broke or got better")
    parser.add_argument("--history", action="store_true", help="also keep one issue of the project with every loss that its comments told and what became of it. The workflow needs issues: write")
    parser.add_argument("--save", metavar="REPORT", help="make a report from two result files instead")
    parser.add_argument("--k", type=int, help="with --save: how many results reach your model")
    parser.add_argument("--fields", help="with --save: names in your own files, as in memora-checks before after --fields")
    parser.add_argument("--way", metavar="FIELD", help="with --save: the field that says how a question was asked, when the files ask each one in several ways, such as keyword and vector. Each question then counts once")
    parser.add_argument("--control", metavar="FILE", help="with --save: the new code asked with the old tests, when the tests changed too")
    parser.add_argument("--strict", action="store_true", help="with --save: fail also when many more questions get better than worse")
    parser.add_argument("--tests", action="append", default=[], metavar="PATH", help="a file or folder of yours that is part of the tests; repeat it")
    parser.add_argument("--max-lost", type=int, default=0, help="with --save: questions allowed to get worse (default 0)")
    parser.add_argument("--numbers", action="store_true", help="with --save: Q1 and S1 instead of questions and sources")
    args = parser.parse_args(argv)
    try:
        if args.save:
            return _save(args)
    except (ValueError, OSError) as error:
        write(args.save, failed("crashed"))
        print(f"Cannot compare: {error}", file=sys.stderr)
        return 2
    if len(args.files) != 1:
        parser.error("name one report")
    try:
        report = read(args.files[0])
    except (Refused, OSError) as error:
        print(f"Not shown: {error}", file=sys.stderr)
        report = None
    if args.preview:
        if report is None:
            return 2
        print(render(report, lang=args.lang, link=not args.no_link), end="")
        return 0
    token, place = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_EVENT_PATH")
    if not token or not place or os.environ.get("GITHUB_EVENT_NAME") != "workflow_run":
        parser.error("this publishes only from the memora-comment.yml workflow. To see the comment here, add --preview")
    event = json.loads(Path(place).read_text(encoding="utf8"))
    api = Api(token, os.environ.get("GITHUB_API_URL") or "https://api.github.com")
    try:
        print(publish(api, event["repository"]["full_name"], event["workflow_run"], report,
                      lang=args.lang, link=not args.no_link, always=args.always, tests=args.tests, history=args.history,
                      workflow=os.environ.get("GITHUB_WORKFLOW_REF", "").partition("@")[0].rpartition("/")[2] or "memora-comment.yml"))
    except urllib.error.HTTPError as error:
        why = "the workflow needs pull-requests: write" if error.code in (401, 403, 404) else "try the job again"
        print(f"::error title=Memora Checks::GitHub answered {error.code} and the comment was not written: {why}.")
        return 1
    except urllib.error.URLError as error:
        print(f"::error title=Memora Checks::GitHub could not be reached: {error.reason}")
        return 1
    return 0
