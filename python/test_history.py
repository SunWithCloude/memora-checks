# SPDX-License-Identifier: Apache-2.0
"""The history of one project, read from its own comments."""
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from memora_checks import comment, history, ranked, start

SOURCES = {"refunds?": "r.md", "invoice?": "b.md", "canada?": "s.md"}


def report(before="", after="", **more):
    """A report where the named questions miss their source before or after the change."""
    side = lambda lost, group: {q: ([s], ["x"] if q.split("?")[0] in lost.split() else [s], False, group) for q, s in SOURCES.items()}  # noqa: E731
    old, new = (side(lost, more.pop("group", "draft") if n else "draft") for n, lost in enumerate((before, after)))
    made = comment.summarize(old, new, ranked.compare_runs([old], [new], 2), **more)
    return comment.check(json.loads(json.dumps(made)))


class Project:
    """A repository on GitHub with its pull requests, comments and issues. Each request can be refused."""

    def __init__(self):
        self.pulls, self.comments, self.issues, self.clock, self.refuse, self.writes = {}, [], [], 0, {}, 0

    def __call__(self, method, path, body=None):
        for part, code in self.refuse.items():
            if re.search(part, f"{method} {path}"):
                raise urllib.error.HTTPError(path, code, "no", {}, None)
        self.writes += method != "GET"
        if method == "GET":
            return {"total_count": 9} if "/workflows/" in path else self.pulls[int(path.rpartition("/")[2])]
        if "/comments" in path:
            if method == "POST":
                self.comments.append({"id": len(self.comments) + 1, "user": {"login": comment.BOT}, "issue_url": f"https://api.github.com/repos/o/r/issues/{path.split('/')[5]}", **body})
            else:
                self.comments[int(path.rpartition("/")[2]) - 1].update(body)
            return None
        if method == "POST":
            self.issues.append({"number": 90 + len(self.issues), "state": "open", "html_url": f"https://github.com/o/r/issues/{90 + len(self.issues)}", **body})
            return self.issues[-1]
        self.issues[int(path.rpartition("/")[2]) - 90].update(body)

    def pages(self, path, most):
        for part, code in self.refuse.items():
            if re.search(part, f"GET {path}"):
                raise urllib.error.HTTPError(path, code, "no", {}, None)
        if "/files" in path:
            return []
        if "/issues/comments" in path:
            return list(reversed(self.comments))
        if found := re.search(r"/issues/(\d+)/comments", path):
            return [one for one in self.comments if one["issue_url"].endswith(f"/{found[1]}")]
        return self.issues if "/issues?" in path else [one for one in self.pulls.values() if one["state"] == "open"]

    def push(self, number, made, **more):
        self.clock += 1
        head = f"{self.clock:040x}"
        for one in self.pulls.values():
            one["head"]["sha"] = "0" * 40
        self.pulls[number] = {"number": number, "state": "open", "merged_at": None, "head": {"sha": head, "repo": {"id": 2}, "ref": "x"}, "base": {"ref": "main"}}
        run = {"event": "pull_request", "conclusion": "success" if made["state"] == "compared" and made["passes"] else "failure", "head_sha": head, "head_branch": "x", "created_at": self.now(),
               "html_url": "https://github.com/o/r/actions/runs/1", "head_repository": {"id": 2, "owner": {"login": "ana"}}}
        with redirect_stdout(StringIO()) as out:
            comment.publish(self, "o/r", run, made, **{"history": True, **more})
        self.log = out.getvalue()
        return "".join(one["body"] for one in self.comments if one["issue_url"].endswith(f"/{number}"))

    def now(self):
        return f"2027-01-{self.clock:02d}T10:00:00Z"

    def end(self, number, merged=True):
        self.clock += 1
        self.pulls[number] |= {"state": "closed", "merged_at": self.now() if merged else None}

    @property
    def page(self):
        return self.issues[0]["body"] if self.issues else ""


class History(unittest.TestCase):
    def test_a_loss_that_comes_back_before_merging(self):
        one = Project()
        self.assertEqual((one.push(1, report()), one.page), ("", ""))  # Nothing was lost, so there is no empty page.
        said = one.push(2, report(after="refunds"))
        self.assertIn("A question lost its source in a pull request **once**, on 2027-01-02.", one.page)
        self.assertIn("**not back yet**, still open", one.page)
        self.assertNotIn("Losses Memora has seen", said)  # The comment already says all there is.
        said = one.push(2, report())
        self.assertIn("came back, still open", one.page)
        self.assertEqual(len(one.comments), 1)
        one.end(2)
        self.assertEqual(one.push(3, report()), "")  # Silent there, and the page knows how it ended.
        self.assertIn("- 1 came back in the same pull request", one.page)
        writes = one.writes
        one.push(4, report())
        self.assertEqual((one.writes, len(one.issues)), (writes, 1))  # Nothing changed, so nothing is written.

    def test_the_next_time_the_comment_says_where_it_broke_before(self):
        one = Project()
        one.push(2, report(after="refunds")), one.push(2, report()), one.end(2)
        said = one.push(5, report(after="refunds canada"))
        self.assertIn("**refunds?** · draft · broke before, in pull request 2<br>", said)
        self.assertIn("**canada?** · draft<br>", said)
        self.assertIn("Losses Memora has seen in this project: 3. Came back: 1. [See them all](https://github.com/o/r/issues/90)", said)
        self.assertNotIn("See them all", one.push(5, report(after="refunds canada"), history=False))  # Without the issue there is no link.

    def test_what_was_merged_anyway(self):
        for saved in (False, True):
            one = Project()
            one.push(2, report(after="refunds", saved=saved)), one.end(2)
            again = report(after="refunds", saved=True) if saved else report(before="refunds", after="refunds")
            one.push(3, again)  # With saved results the check names it again in the next pull request. It is the same loss.
            self.assertIn("lost its source in a pull request **once**", one.page)
            self.assertIn("merged anyway, **still missing** |", one.page)
            one.push(4, report(before="" if saved else "refunds", saved=saved))
            self.assertIn("**still missing**. [#4](https://redirect.github.com/o/r/pull/4) finds it and is still open", one.page)
            one.end(4), one.push(5, report(saved=saved))
            self.assertIn("- 1 was merged anyway and came back later", one.page)
            self.assertIn("merged anyway, came back in [#4]", one.page)
            one.push(6, report(after="refunds", saved=saved))  # Now it is a new one.
            self.assertIn("**2 times** since 2027-01-01", one.page)

    def test_a_fix_that_was_never_merged_fixes_nothing(self):
        one = Project()
        one.push(2, report(after="refunds")), one.end(2)
        one.push(3, report(before="refunds")), one.end(3, merged=False)
        one.push(4, report(before="refunds", after="refunds"))
        self.assertIn("- 1 was merged anyway and is still missing", one.page)
        self.assertNotIn("came back", one.page.split("<sub>")[0])

    def test_closed_accepted_and_no_longer_asked(self):
        one = Project()
        one.push(2, report(after="refunds")), one.end(2, merged=False)
        one.push(3, report(after="invoice", accepted={"invoice?"})), one.end(3)
        one.push(4, report(after="canada")), one.end(4)
        with mock.patch.dict(SOURCES):
            del SOURCES["canada?"]
            one.push(5, report())
        for said in ("- 1 was accepted on purpose", "- 1 was in a pull request that was closed without merging", "- 1 was merged anyway, and nothing here says whether it came back"):
            self.assertIn(said, one.page)

    def test_only_what_the_search_did_is_told(self):
        one = Project()
        said = one.push(2, report(after="refunds", tests="doubt")) + one.push(3, comment.failed("crashed")) + one.push(4, report(after="refunds", numbers=True))
        self.assertNotIn("memora-checks:history", said)
        self.assertEqual(one.issues, [])
        one.push(5, report(after="refunds"))
        page = one.page
        said = one.push(5, comment.failed("crashed"))  # It stopped, so it knows nothing new and forgets nothing.
        self.assertIn("memora-checks:history", said)
        self.assertEqual(one.page, page)
        self.assertNotIn("memora-checks:history", one.push(5, report(after="refunds", numbers=True)))

    def test_closing_the_issue_stops_it_and_a_refusal_does_not_stop_the_comment(self):
        one = Project()
        one.push(2, report(after="refunds"))
        one.issues[0]["state"], page = "closed", one.page
        said = one.push(3, report(after="invoice"))
        self.assertEqual((len(one.issues), one.page), (1, page))
        self.assertNotIn("See them all", said)
        for part, code, told in (("POST .*/issues$", 403, "add issues: write"), ("POST .*/issues$", 410, "has no issues"), (r"GET .*/issues/comments", 403, "does not say what broke before"), (r"GET .*/pulls/\d+$", 500, "does not say")):
            one = Project()
            one.refuse = {part: code}
            self.assertIn("🔴", one.push(2, report(after="refunds")), part)
            self.assertIn(told, one.log)

    def test_without_the_issue_nothing_is_opened_and_silence_costs_nothing(self):
        one = Project()
        self.assertIn("memora-checks:history", one.push(2, report(after="refunds"), history=False))
        one.refuse = {"/issues/comments": 500}
        one.push(3, report(), history=False)
        self.assertEqual((one.issues, one.log), ([], ""))

    def test_only_our_own_line_is_read(self):
        one = Project()
        one.push(2, report(after="refunds"))
        copied = one.comments[0]
        one.comments += [{**copied, "user": {"login": "someone"}, "issue_url": "https://api.github.com/repos/o/r/issues/7"}]
        self.assertEqual(sorted(history.load(one, "o/r")), [2])
        line = next(text for text in copied["body"].splitlines() if "checks:history" in text)
        for wrong in (line.replace('"state":"lost"', '"state":"<b>"'), line.replace('"more":0', '"more":-1'), line.replace('"lost":[', '"lost":[3,'), line[:60] + " -->", line.replace('"marks":["', '"marks":["z')):
            self.assertNotEqual(wrong, line)
            self.assertIsNone(history.read(f"{comment.MARKER}\n{wrong}\n"), wrong)

    def test_text_from_a_stranger_stays_text(self):
        bad = "--> <img src=x> @octocat | [x](https://e.example)\n# T `a` #1 \u202e"
        with mock.patch.dict(SOURCES, {bad: "a|b--><b>.md"}):
            side = [{bad: ([SOURCES[bad]], [SOURCES[bad]] * hit + ["x"], False, "draft")} for hit in (1, 0)]
            made = comment.check(json.loads(json.dumps(comment.summarize(*side, ranked.compare_runs([side[0]], [side[1]], 1)))))
        one = Project()
        [line] = [text for text in one.push(2, made).splitlines() if "checks:history" in text]
        self.assertEqual((line.count("-->"), line.count("<"), "@" in line), (1, 1, False))
        self.assertEqual(history.read(line)["lost"][0]["question"], bad)
        [row] = [text for text in one.page.splitlines() if text.startswith("| <code>")]
        self.assertEqual(row.count("|"), 4)
        self.assertNotRegex(re.sub(r"<code>.*?</code>", "", row), r"img|octocat|e\.example")
        with redirect_stdout(StringIO()):
            records = history.load(one, "o/r")
            self.assertNotRegex(history.page(history.tell(records, history.ends(one, "o/r", records)), records, plain=True), "[\u202e\x1b]")

    def test_many_long_questions_fit(self):
        many = {f"{n} " + "é<" * 140: "s" * 290 for n in range(90)}
        with mock.patch.dict(SOURCES, many, clear=True):
            one = Project()
            for number in range(2, 6):
                old, new = ({q: ([s], [s] * hit + ["x"], False, "draft") for q, s in SOURCES.items()} for hit in (1, 0))
                said = one.push(number, comment.check(json.loads(json.dumps(comment.summarize(old, new, ranked.compare_runs([old], [new], 1), offer=True)))))
                self.assertLess(len(said), 65536)
            self.assertLess(len(one.page), 65536)
            self.assertRegex(one.page, r"\d+ more losses were counted in their pull requests and are not named here")

    def test_a_report_of_an_older_version_has_no_history(self):
        made = report(after="refunds")
        for name in ("seen", "gained", "guarded"):
            del made[name]
        for row in made["broken"]:
            del row["key"], row["marks"]
        said = Project().push(2, comment.check(made))
        self.assertIn("🔴", said)
        self.assertNotIn("checks:history", said)
        for name, value in (("seen", {"found": ["x"], "missing": []}), ("seen", 3), ("gained", ["<b>"]), ("guarded", [{"key": "a" * 12, "question": 3}])):
            with self.assertRaises(comment.Refused):
                comment.check({**report(), name: value})

    def test_a_question_that_should_find_nothing(self):
        old, new = ({"weather?": ([], ["x"] * talks, True, "draft"), "a?": (["a"], ["a"], False, "draft")} for talks in (0, 1))
        one = Project()
        made = lambda *sides: comment.check(json.loads(json.dumps(comment.summarize(*sides, ranked.compare_runs([sides[0]], [sides[1]], 1)))))  # noqa: E731
        one.push(2, made(old, new))
        self.assertIn("| weather? | nothing |", one.page)
        one.push(2, made(old, old))
        self.assertIn("came back, still open", one.page)

    def test_both_languages_say_the_same_things(self):
        self.assertEqual(*({name: sorted(value) if isinstance(value, dict) else type(value) for name, value in words.items()} for words in history.WORDS.values()))
        one = Project()
        one.push(2, report(after="refunds"), lang="es"), one.end(2)
        self.assertIn("Pérdidas que Memora ha visto en este proyecto: 2. Volvieron: 0. [Verlas todas]", one.push(3, report(before="refunds", after="refunds canada"), lang="es"))
        self.assertIn("- 1 se unió así y sigue faltando", one.page)

    def test_the_workflow_asks_for_more_only_with_it(self):
        usual, more = start.poster(), start.poster(history=True)
        self.assertNotIn("issues:", usual)
        self.assertIn("      issues: write  #", more)
        self.assertIn('memora-comment.json" --history\n', more)

    def test_the_command(self):
        one = Project()
        one.push(2, report(after="refunds")), one.push(2, report()), one.end(2)
        with tempfile.TemporaryDirectory(), mock.patch.object(comment, "Api", lambda token, base: one), redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as wrong:
            self.assertEqual(history.main(["--repo", "o/r"]), 0)
            self.assertIn("refunds?  →  r.md\n  #2 came back in the same pull request\n", out.getvalue())
            one.refuse = {"comments": 404}
            self.assertEqual(history.main(["--repo", "o/r"]), 2)
            self.assertIn("gh auth token", wrong.getvalue())
            with self.assertRaises(SystemExit):
                history.main(["--repo", "o/r/../x"])


if __name__ == "__main__":
    sys.exit(unittest.main())
