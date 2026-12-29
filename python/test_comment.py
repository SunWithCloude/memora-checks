import copy
import json
import os
import re
import tempfile
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from memora_checks import comment, ranked, start

OLD = {"refunds?": (["r.md"], ["r.md", "x"], False, None), "invoice?": (["b.md"], ["b.md"], False, None),
       "old one?": (["z.md"], ["x"], False, None), "quiet?": ([], [], True, None)}
NEW = {"refunds?": (["r.md"], ["x", "y", "r.md"], False, None), "invoice?": (["b.md"], ["b.md"], False, None),
       "old one?": (["z.md"], ["x"], False, None), "quiet?": ([], [], True, None)}


def report(old=OLD, new=NEW, k=2, **more):
    return comment.summarize(old, new, ranked.compare(old, new, k), **more)


class Reports(unittest.TestCase):
    def test_every_question_is_in_one_group(self):
        made = report()
        self.assertEqual(made["counts"], {"total": 4, "right": 2, "broken": 1, "accepted": 0, "retested": 0, "shaky": 0, "improved": 0, "already": 1})
        self.assertEqual(comment.check(json.loads(json.dumps(made))), made)

    def test_the_first_line_is_the_verdict_and_names_before_and_now(self):
        said = comment.render(report())
        self.assertIn("### 🔴 Memora: 1 of 4 search tests got worse", said)
        self.assertIn("**refunds?**<br>Before: <code>r&#46;md</code> came 1st<br>"
                      "Now: <code>r&#46;md</code> fell to 3rd, and only the first 2 are used. First comes <code>x</code>", said)

    def test_a_question_that_failed_before_is_not_blamed_on_the_change(self):
        said = comment.render(report(OLD, OLD))
        self.assertIn("🟢 Memora: none of the 4 search tests got worse", said)
        self.assertIn("1 was already missing its source", said)

    def test_a_green_check_says_when_it_only_watches(self):
        drafts = lambda run, *keep: {key: (*row[:3], None if key in keep else "draft") for key, row in run.items()}  # noqa: E731
        said = comment.render(report(drafts(OLD), drafts(OLD)), hello=True)
        self.assertIn("🔵 Memora is only watching: none of the 4 search tests got worse", said)
        self.assertIn("Confirmed: none yet. Drafts: 0 of 4 got worse. A draft never fails this check.", said)
        self.assertIn("the green check means that it looked, not that it protects you", said)
        said = comment.render(report(drafts(OLD), drafts(NEW)))
        self.assertIn("🔴 Memora: 1 of 4 search tests got worse, and this check did not stop it", said)
        self.assertIn("Confirmed: none yet. Drafts: 1 of 4 got worse.", said)
        said = comment.render(report(drafts(OLD, "invoice?"), drafts(NEW, "invoice?")))
        self.assertIn("Confirmed: 0 of 1 got worse. Drafts: 1 of 3 got worse.", said)
        self.assertIn("and this check did not stop it", said)
        self.assertIn("🟢 Memora: none of the 4 search tests got worse", comment.render(report(drafts(OLD, "invoice?"), drafts(OLD, "invoice?"))))
        said = comment.render(report())
        self.assertIn("Confirmed: all 4.", said)
        self.assertNotIn("did not stop it", said)
        said = comment.render(report(OLD, OLD, report_only=True))
        self.assertIn("🔵 Memora is only watching", said)
        self.assertIn("only asks to be told", said)
        said = comment.render(report(report_only=True, kept=False))
        self.assertIn("did not stop it", said)
        self.assertIn("not in the repository yet, so none of them can fail this check", said)
        for lang in comment.WORDS:
            self.assertNotIn("🟢", comment.render(report(drafts(OLD), drafts(OLD)), lang=lang))

    def test_the_confirmed_ones_come_first(self):
        old, new = ({f"q{n}?": (["s"], ["s"] * hit + ["x"], False, None if n == 60 else "draft") for n in range(61)} for hit in (1, 0))
        made = comment.check(json.loads(json.dumps(report(old, new, 1))))
        self.assertEqual((made["broken"][0]["question"], made["confirmed"], made["passes"]), ("q60?", [1, 1], False))
        said = comment.render(made)
        self.assertIn("**q60?**<br>", said)
        self.assertIn("Confirmed: 1 of 1 got worse. Drafts: 60 of 60 got worse.", said)

    def test_a_report_of_an_older_version_is_still_read(self):
        made = json.loads(json.dumps(report(OLD, OLD)))
        for name in ("confirmed", "watching", "kept", "offers", "watched", "place"):
            del made[name]
        said = comment.render(comment.check({**made, "drafts": 2}))
        self.assertIn("🟢 Memora: none of the 4", said)
        self.assertIn("2 questions are drafts that nobody has confirmed.", said)
        for wrong in ([2, 1], [1, 9], [1, 1, 1], "1", [True, 1]):
            with self.assertRaises(comment.Refused):
                comment.check({**made, "confirmed": wrong})

    def test_nothing_returned_or_nothing_labelled_is_not_a_pass(self):
        empty = {key: (row[0], [], False, None) for key, row in OLD.items()}
        self.assertEqual(report(OLD, {k: (r[0], [], *r[2:]) for k, r in NEW.items()})["state"], "failed")
        self.assertEqual(comment.failed("empty")["reason"], report({k: (r[0] or ["q"], r[1], False, None) for k, r in OLD.items()},
                                                                  {k: (r[0] or ["q"], *r[1:]) for k, r in empty.items()})["reason"])
        for reason in comment.REASONS:
            for lang in comment.WORDS:
                said = comment.render(comment.failed(reason), lang=lang)
                self.assertNotIn("🟢", said)

    def test_numbers_leave_out_questions_and_sources(self):
        made = report(numbers=True)
        self.assertIsNone(re.search(r"refunds|\.md|invoice|quiet", json.dumps(made) + comment.render(made)))

    def test_a_long_list_is_folded_and_fits_in_a_comment(self):
        old, new = ({"?" * 300 + str(n): (["s" * 300], ["s" * 300] * hit + ["x"], False, None) for n in range(500)} for hit in (1, 0))
        old, new = ({f"{n}" + key[:290]: row for n, (key, row) in enumerate(side.items())} for side in (old, new))
        made = comment.check(report(old, new, 1))
        said = comment.render(made)
        self.assertIn("And 497 more", said)
        self.assertIn("- and 487 more.", said)
        self.assertLess(len(said), 20_000)  # Even with the longest questions and sources that a comment shows.
        self.assertIn("and 487 more, named in the full run.", comment.render(made, run_url="https://x.test/1"))
        self.assertIn("- and 460 more.", comment.render(made, most=comment.NAMED))
        self.assertLess(len(comment.render(made, most=comment.NAMED)), 65536)

    def test_after_the_first_few_each_loss_takes_one_line(self):
        old, new = ({f"q{n}?": (["s.md"], ["s.md"] if hit else ["x", "y", "s.md"][:3 - n % 2], False, None) for n in range(6)} for hit in (1, 0))
        said = comment.render(comment.check(report(old, new, 2)))
        self.assertEqual(said.count("Before: "), 3)
        self.assertIn("<summary>And 3 more</summary>\n\n- **q3?**: <code>s&#46;md</code> 1st → not found\n- **q4?**: <code>s&#46;md</code> 1st → 3rd\n", said)
        self.assertIn("1 → no aparece", comment.render(report(old, new, 2), lang="es"))

    def test_pass_or_fail_from_your_own_tests(self):
        old, new = ({"a?": ([ranked.HIT], [ranked.HIT] * hit, False, None), "b?": ([ranked.HIT], [ranked.HIT], False, None)} for hit in (1, 0))
        said = comment.render(comment.check(report(old, new, 1)))
        self.assertIn("🔴 Memora: 1 of 2 tests got worse", said)
        self.assertIn("**a?**<br>Before: passed<br>Now: fails", said)
        self.assertIn("1 still passes.", said)
        self.assertIsNone(re.search("source|search", said))

    def test_both_languages_say_the_same_things(self):
        self.assertEqual(*({name: sorted(value) if isinstance(value, dict) else type(value) for name, value in words.items()}
                           for words in comment.WORDS.values()))


def side(hits, relevant="s"):
    """A run where question n finds its source or not."""
    return {f"q{n}?": ([relevant], [relevant] if hit else ["x"], False, None) for n, hit in enumerate(hits)}


class What(unittest.TestCase):
    def test_the_ones_that_still_find_their_source_are_a_number_and_not_a_list(self):
        made = report()
        self.assertNotIn("right", made)
        said = comment.render(made)
        self.assertIn("2 still find their source.", said)
        self.assertNotIn("invoice?", said)

    def test_it_says_which_commit_was_measured_and_against_what(self):
        api = GitHub()
        api.pull["base"] = {"ref": "main"}
        comment.publish(api, "o/r", RUN, report())
        self.assertIn("Measured commit aaaaaaa against <code>main</code>", api.writes[0][2])
        self.assertIn("Measured commit aaaaaaa ·", comment.render(report(), commit="a" * 40))

    def test_one_and_many_in_spanish(self):
        self.assertIn("🔴 Memora: empeoró 1 de 4 pruebas de búsqueda\n", comment.render(report(), lang="es"))
        self.assertIn("🔴 Memora: empeoraron 2 de 5 pruebas de búsqueda y mejoró 1\n", comment.render(report(side([1, 1, 0, 0, 0]), side([0, 0, 1, 0, 0]), 1), lang="es"))


class SeveralWays(unittest.TestCase):
    """The same question asked with keywords, with vectors and with both is one question."""

    def save(self, old, new, *more):
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for name, rows in (("old", old), ("new", new)):
                files.append(str(Path(folder, f"{name}.jsonl")))
                Path(files[-1]).write_text("\n".join(json.dumps({"id": q, "mode": way, "relevant": ["s"], "retrieved": found}) for q, way, found in rows))
            with redirect_stdout(StringIO()) as out, redirect_stderr(out):
                code = comment.main(["--save", f"{folder}/r.json", *files, "--k", "1", *more])
            return code, comment.read(f"{folder}/r.json"), out.getvalue()

    def test_a_question_counts_once(self):
        ways = ("words", "vectors", "both")
        old = [(q, way, ["s"]) for way in ways for q in ("a?", "b?", "c?")]
        new = [(q, way, ["x"] if q == "a?" and way != "both" else ["s"]) for q, way, _ in old]
        code, made, out = self.save(old, new, "--way", "mode")
        self.assertEqual((code, made["counts"]["total"], made["counts"]["broken"], made["counts"]["right"]), (1, 3, 1, 2))
        said = comment.render(made)
        self.assertIn("1 of 3 search tests got worse", said)
        self.assertIn("**a?** · in 2 of the 3 ways it was asked<br>Before", said)
        self.assertIn("a? (words)", out)  # The log still says which ones.

    def test_the_worst_way_counts(self):
        code, made, _ = self.save([("a?", "x", ["s"]), ("a?", "y", ["n"])], [("a?", "x", ["n"]), ("a?", "y", ["s"])], "--way", "mode")
        self.assertEqual((code, made["counts"]["broken"], made["counts"]["improved"]), (1, 1, 0))

    def test_new_ones_are_counted_as_questions(self):
        old = [("a?", "x", ["s"]), ("a?", "y", ["s"])]
        _, made, _ = self.save(old, [*old, ("a?", "z", ["s"]), ("b?", "x", ["s"]), ("b?", "y", ["s"])], "--way", "mode")
        self.assertEqual(made["added"], 1)

    def test_without_it_a_repeated_question_is_still_refused(self):
        code, made, out = self.save([("a?", "x", ["s"]), ("a?", "y", ["s"])], [("a?", "x", ["s"])])
        self.assertEqual((code, made["state"]), (2, "failed"))
        self.assertIn("repeats an id", out)
        self.assertEqual(self.save([("a?", None, ["s"])], [("a?", "x", ["s"])], "--way", "mode")[0], 2)


class WhatBlocks(unittest.TestCase):
    def test_gains_stand_next_to_losses_in_the_title(self):
        made = report(side([1, 1, 0, 0]), side([0, 0, 1, 1]), 1)
        self.assertIn("🔴 Memora: 2 of 4 search tests got worse, 2 improved", comment.render(made))
        self.assertFalse(made["passes"])

    def test_ten_gained_for_each_one_lost_is_told_and_does_not_block(self):
        for gained, more, passes, title in (
                (10, {}, True, "🟠 Memora: 10 of 11 search tests improved, 1 got worse"),
                (9, {}, False, "🔴 Memora: 1 of 10 search tests got worse, 9 improved"),
                (10, {"strict": True}, False, "🔴 Memora: 10 of 11 search tests improved, 1 got worse"),
                (10, {"saved": True}, False, "🔴 Memora: 10 of 11 search tests improved, 1 got worse")):
            made = report(side([1] + [0] * gained), side([0] + [1] * gained), 1, **more)
            said = comment.render(comment.check(made))
            self.assertEqual(made["passes"], passes)
            self.assertIn(title, said)
            self.assertIn("**q0?**<br>Before: <code>s</code> came 1st<br>Now:", said)
            self.assertEqual("It doesn't block the merge" in said, passes)

    def test_drafts_that_get_better_do_not_pay_for_a_checked_question(self):
        old, new = side([1] + [0] * 20), side([0] + [1] * 20)
        old, new = ({key: (*row[:3], None if key == "q0?" else "draft") for key, row in run.items()} for run in (old, new))
        self.assertFalse(report(old, new, 1)["passes"])

    def test_a_false_claim_of_much_better_is_refused(self):
        made = report()
        for change in ({"better": True}, {"why": "better"}):
            with self.assertRaises(comment.Refused):
                comment.check({**made, **change})

    def test_a_loss_that_only_the_new_tests_cause_does_not_blame_the_search(self):
        old, new = side([1, 1]), side([1, 0])
        case = ranked.compare(old, new, 1)["worse"][0]
        for more, passes, words in (({}, True, "this pull request's code still finds them"), ({"tests": "only"}, True, "changes only the tests"),
                                    ({"tests": "only", "resave": True, "saved": True}, False, "next pull request will look guilty")):
            made = report(old, old, 1, retested={"q1?": (case, new["q1?"])}, **more)
            said = comment.render(comment.check(made))
            self.assertEqual(made["passes"], passes)
            self.assertIn("🟡 Memora: the tests changed, not the search. 1 of 2 search tests got worse", said)
            self.assertIn(words, said)
            self.assertIn("**q1?**<br>Before: <code>s</code> came 1st<br>Now: <code>s</code> is not found", said)
            self.assertNotIn("🔴", said)

    def test_losses_of_both_kinds_are_told_apart(self):
        old, code, new = side([1, 1, 1]), side([0, 1, 1]), side([0, 0, 1])
        case = next(item for item in ranked.compare(old, new, 1)["worse"] if item["id"] == "q1?")
        said = comment.render(report(old, code, 1, retested={"q1?": (case, new["q1?"])}))
        self.assertIn("🔴 Memora: 1 of 3 search tests got worse", said)
        self.assertIn("<summary>1 got worse only because the tests changed</summary>\n\n- **q1?**: <code>s</code> 1st → not found", said)


class FromAStranger(unittest.TestCase):
    def test_text_makes_no_markdown_link_mention_or_tag(self):
        for text in ("@octocat", "see #12", "GH-12", "![x](https://e.example)", "<img src=x>", "</details>", "<!-- a -->", "`a`", "**b**",
                     "www.e.example", "http://e.example", "deadbeefcafe", ":tada:", "a\n\n# b", "| a | b |", "~~x~~", "1. one", "- one", "&lt;b&gt;"):
            said = comment.show(text)
            self.assertTrue(said.startswith("<code>") and said.endswith("</code>"), said)
            self.assertIsNone(re.search(r"[@#<>\[\]()`*|~_:!\n]", re.sub(r"&#\d+;", "", said[6:-7])), said)
        self.assertEqual(comment.show("¿Cuánto tarda mi pedido?"), "¿Cuánto tarda mi pedido?")
        self.assertNotIn("\u202e", comment.show("a\u202eb"))

    def test_only_the_shape_we_write_is_read(self):
        good = report()
        for path, value in ((("counts", "right"), 9), (("counts", "right"), True), (("k",), "5"), (("k",), 0), (("already",), ["x", "y"]), (("passes",), 1),
                            (("broken", 0, "question"), "a" * 301), (("broken", 0, "lost", 0, "before"), -1), (("broken", 0, "lost"), []),
                            (("broken", 0, "now"), 3), (("version",), 2), (("state",), "fine"), (("drafts",), None)):
            bad = copy.deepcopy(good)
            at = bad
            for step in path[:-1]:
                at = at[step]
            at[path[-1]] = value
            with self.assertRaises(comment.Refused, msg=path):
                comment.check(bad)
        self.assertNotIn("extra", comment.check({**good, "extra": "<b>"}))

    def test_links_and_large_files_are_not_read(self):
        with tempfile.TemporaryDirectory() as place:
            path = Path(place) / "r.json"
            self.assertEqual(comment.read(path)["reason"], "missing")
            os.symlink(__file__, path)
            with self.assertRaises(comment.Refused):
                comment.read(path)
            path.unlink()
            path.write_text(" " * (comment.MAX_BYTES + 1))
            with self.assertRaises(comment.Refused):
                comment.read(path)


class GitHub:
    """What the API answers, and what was written."""

    def __init__(self, head="a" * 40, files=(), comments=(), repo=2, earlier=3):
        self.pull = {"number": 7, "head": {"sha": head, "repo": {"id": repo}}}
        self.files, self.comments, self.writes, self.earlier = files, list(comments), [], earlier

    def __call__(self, method, path, body=None):
        if method == "GET":
            return {"total_count": self.earlier}
        self.writes.append((method, path, body["body"]))

    def pages(self, path, most):
        if "/files" in path:
            return [{"filename": name} for name in self.files]
        return self.comments if "/comments" in path else [self.pull]


RUN = {"event": "pull_request", "conclusion": "failure", "head_sha": "a" * 40, "head_branch": "x", "html_url": "https://github.com/o/r/actions/runs/1",
       "head_repository": {"id": 2, "owner": {"login": "ana"}}}
OURS = {"id": 5, "user": {"login": comment.BOT}, "body": comment.MARKER + "\nold"}


class Publishing(unittest.TestCase):
    def test_one_comment_that_is_updated(self):
        api = GitHub()
        comment.publish(api, "o/r", RUN, report())
        self.assertEqual([write[:2] for write in api.writes], [("POST", "/repos/o/r/issues/7/comments")])
        api = GitHub(comments=[OURS])
        comment.publish(api, "o/r", RUN, report())
        self.assertEqual([write[:2] for write in api.writes], [("PATCH", "/repos/o/r/issues/comments/5")])

    def test_a_copy_of_our_marker_by_someone_else_is_left_alone(self):
        api = GitHub(comments=[{**OURS, "user": {"login": "someone"}}])
        comment.publish(api, "o/r", RUN, report())
        self.assertEqual(api.writes[0][0], "POST")

    def test_an_older_push_another_repository_or_a_cancelled_run_write_nothing(self):
        for api, run in ((GitHub(head="b" * 40), RUN), (GitHub(repo=3), RUN), (GitHub(), {**RUN, "conclusion": "cancelled"}), (GitHub(), {**RUN, "event": "push"})):
            comment.publish(api, "o/r", run, report())
            self.assertEqual(api.writes, [])

    def test_no_result_an_unreadable_one_or_a_false_pass_is_not_checked(self):
        for made in (comment.failed("missing"), None, report(OLD, OLD)):
            api = GitHub(comments=[OURS])
            comment.publish(api, "o/r", RUN, made)
            self.assertIn("not checked", api.writes[0][2])

    def test_a_change_to_the_check_itself_is_said(self):
        for name, said in (("retrieval-check/questions.json", True), (".github/workflows/retrieval-check.yml", True), (".github/workflows/deploy.yml", False), ("app/a.py", False)):
            api = GitHub(files=[name])
            comment.publish(api, "o/r", RUN, report())
            self.assertEqual("edits the check itself" in api.writes[0][2], said)

    def test_it_speaks_when_something_breaks_gets_better_or_is_new_and_is_silent_otherwise(self):
        fine = {**RUN, "conclusion": "success"}
        calm = report(OLD, OLD)
        for made, comments, earlier, writes in ((calm, [], 3, 0), (calm, [OURS], 3, 1), (calm, [], 0, 1), (report(report_only=True), [], 3, 1),
                                                (report(NEW, OLD), [], 3, 1), (comment.failed("crashed"), [], 3, 1)):
            api = GitHub(comments=comments, earlier=earlier)
            comment.publish(api, "o/r", fine, made)
            self.assertEqual(len(api.writes), writes)
            self.assertEqual("first check" in "".join(write[2] for write in api.writes), not earlier)
        api = GitHub()
        comment.publish(api, "o/r", fine, calm, always=True)
        self.assertEqual(len(api.writes), 1)

    def test_a_loss_that_the_pull_request_accepts_is_not_red(self):
        said = comment.render(report(accepted={"refunds?"}))
        self.assertIn("🟠 Memora: 1 of 4 search tests got worse, and this pull request accepts it", said)
        self.assertNotIn("🔴", said)


DRAFTS = [{key: (*row[:3], "draft") for key, row in run.items()} for run in (OLD, NEW)]


def links(said):
    """The files that the links of a comment would make: {name: content}."""
    found = [urllib.parse.urlparse(url) for url in re.findall(r"\]\((https://github\.com/o/r/new/[^)]*)\)", said)]
    return [(url.path, *(urllib.parse.parse_qs(url.query)[name][0] for name in ("filename", "value"))) for url in found]


class WatchForGood(unittest.TestCase):
    """What broke once can be watched for good, with one link and nothing to write."""

    def publish(self, made, comments=(), head=None, files=(), **run):
        api = GitHub(comments=comments, files=files)
        api.pull["head"] |= {"ref": "new/search (2)"} | (head or {})
        api.pull["head"]["repo"] |= {"full_name": "o/r"} if head is None else {"full_name": "ana/r"}
        api.pull["base"] = {"ref": "main"}
        comment.publish(api, "o/r", {**RUN, "conclusion": "success", "created_at": "2027-01-05T10:00:00Z", **run}, comment.check(json.loads(json.dumps(made))))
        return api.writes[0][2] if api.writes else ""

    def test_a_draft_that_breaks_comes_with_the_file_that_watches_it(self):
        said = self.publish(report(*DRAFTS, offer=True, place="apps/api/"))
        self.assertIn("Should it always find <code>r&#46;md</code>? [Watch it for good](", said)
        [(path, name, text)] = links(said)
        self.assertEqual(path, "/o/r/new/new/search%20%282%29")
        self.assertRegex(name, r"^apps/api/retrieval-check/watched/refunds-[0-9a-f]{12}\.json$")
        self.assertEqual(json.loads(text), {"question": "refunds?", "expected": ["r.md"], "watched": {"because": "broke", "pull": 7, "on": "2027-01-05"}})
        self.assertNotIn("without its <code>draft</code> line", said)
        self.assertEqual(links(self.publish(report(*DRAFTS, offer=True), head={}))[0][0], "/o/r/new/main")  # From a fork.

    def test_when_it_comes_back_the_same_comment_remembers(self):
        broke = self.publish(report(*DRAFTS, offer=True))
        fine = report(DRAFTS[0], DRAFTS[0], offer=True)
        self.assertEqual(links(self.publish(fine, [OURS])), [])  # Nothing broke here before, so there is nothing to offer.
        said = self.publish(fine, [{**OURS, "body": broke}])
        self.assertIn("**1 question broke here and came back.**", said)
        self.assertEqual(len(links(said)), 1)
        crashed = self.publish(comment.failed("crashed"), [{**OURS, "body": said}])
        self.assertEqual(len(links(self.publish(fine, [{**OURS, "body": crashed}]))), 1)  # It still knows after a push that could not be checked.
        self.assertEqual(self.publish(fine, [{**OURS, "body": broke, "user": {"login": "someone"}}]), "")

    def test_a_pull_request_that_fixes_one_can_watch_it(self):
        said = self.publish(report(*reversed(DRAFTS), offer=True))
        self.assertIn("**This pull request fixes 1 question.**", said)
        self.assertEqual(json.loads(links(said)[0][2])["watched"]["because"], "fixed")
        self.assertEqual(links(self.publish(report(*reversed(DRAFTS), offer=True, saved=True))), [])  # The saved results still say it is missing.

    def test_the_next_time_it_says_that_it_broke_before(self):
        watched = {"refunds?": {"because": "broke", "pull": 12}}
        old, new = ({**run, "refunds?": (*run["refunds?"][:3], None)} for run in DRAFTS)
        made = report(old, new, offer=True, watched=watched)
        self.assertEqual((made["passes"], made["offers"][0]["question"]), (False, "invoice?"))
        said = self.publish(made, conclusion="failure")
        self.assertIn("**refunds?** · broke before, in pull request 12<br>", said)
        self.assertIn("1 broke once and is watched for good.", said)
        here = report(old, new, watched={"refunds?": {"because": "broke", "pull": 7}})
        self.assertNotIn("broke before", self.publish(here, conclusion="failure"))  # It was watched from this same pull request.
        self.assertIn("ya se había roto, en el pull request 12", comment.render(made, lang="es"))

    def test_with_nothing_else_in_the_repository_only_the_watched_one_can_fail(self):
        for watched, passes in (({"refunds?": {"because": "broke", "pull": 0}}, False), ({"invoice?": {"because": "broke", "pull": 0}}, True)):
            made = report(kept=False, watched=watched, offer=True)
            self.assertEqual((made["passes"], made["confirmed"][1], made["watching"]), (passes, 1, False))
            said = comment.render(comment.check(made))
            self.assertIn(f"Watched for good: {int(not passes)} of 1 got worse. The other 3 are not in the repository yet", said)
            self.assertEqual("did not stop it" in said, passes)

    def test_what_is_not_offered(self):
        for made in (report(offer=True), report(*DRAFTS), report(*DRAFTS, offer=True, numbers=True), report(*DRAFTS, offer=True, place="../x/")):
            self.assertEqual((made["offers"], made["place"]), ([], ""))
        long = [{"?" * 301: row for row in [run["refunds?"]]} for run in DRAFTS]  # The report cuts it, so a file would not say the same.
        self.assertEqual(report(*long, offer=True)["offers"], [])
        many = [{f"{n}" + "é" * 290: (["s" * 250], ["s" * 250] * hit + ["x"], False, "draft") for n in range(300)} for hit in (1, 0)]
        made = report(*many, 1, offer=True)
        self.assertEqual(len(made["offers"]), comment.OFFERS)
        self.assertLess(len(json.dumps(made, ensure_ascii=False).encode()), comment.MAX_BYTES)
        self.assertLess(len(self.publish(made)), 65536)

    def test_text_from_a_stranger_stays_inside_the_link(self):
        bad = "x](https://e.example) @octocat </a>\n&filename=.github/workflows/a.yml"
        runs = [{bad: (["r)[a](b"], *run["refunds?"][1:2], False, "draft")} for run in DRAFTS]
        runs[0][bad] = (["r)[a](b"], ["r)[a](b"], False, "draft")
        said = self.publish(report(*runs, offer=True))
        [(path, name, text)] = links(said)
        self.assertRegex(name, r"^retrieval-check/watched/[a-z0-9-]+\.json$")
        self.assertEqual(json.loads(text)["question"], bad)
        self.assertNotIn("e.example)", re.sub(r"\]\(https://github\.com/o/r/new/[^)]*\)", "", said))
        good = report(*DRAFTS, offer=True)
        for path, value in ((("offers", 0, "state"), "sure"), (("offers", 0, "expected"), []), (("offers", 0, "question"), "a" * 301), (("offers",), "x"),
                            (("place",), "../"), (("place",), ".github/"), (("place",), "/etc/"), (("watched",), 9), (("broken", 0, "again"), {"because": "<b>", "pull": 1}),
                            (("broken", 0, "again"), {"because": "broke", "pull": "1"})):
            wrong = copy.deepcopy(good)
            at = wrong
            for step in path[:-1]:
                at = at[step]
            at[path[-1]] = value
            with self.assertRaises(comment.Refused, msg=path):
                comment.check(wrong)

    def test_a_question_added_to_be_watched_is_not_a_change_to_look_at_twice(self):
        for status, warned in (("added", False), ("modified", True), ("removed", True)):
            api = GitHub()
            api.pages = lambda path, most, status=status: ([{"filename": "retrieval-check/watched/a-1.json", "status": status}] if "/files" in path
                                                           else [] if "/comments" in path else [api.pull])
            comment.publish(api, "o/r", RUN, report())
            self.assertEqual("edits the check itself" in api.writes[0][2], warned, status)


class Command(unittest.TestCase):
    def test_a_report_from_two_files(self):
        with tempfile.TemporaryDirectory() as place, redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            old, new, made = (str(Path(place) / name) for name in ("a.jsonl", "b.jsonl", "r.json"))
            for path, ids in ((old, ["r.md"]), (new, ["x"])):
                Path(path).write_text(json.dumps({"id": "refunds?", "relevant": ["r.md"], "retrieved": ids}) + "\n")
            self.assertEqual(comment.main(["--save", made, old, new, "--k", "1"]), 1)
            self.assertEqual(comment.main([made, "--preview"]), 0)
            self.assertIn("1 of 1 search tests got worse", out.getvalue())
            Path(new).write_text("nope")
            self.assertEqual(comment.main(["--save", made, old, new, "--k", "1"]), 2)
            self.assertEqual(comment.read(made)["reason"], "crashed")

    def test_two_files_with_other_questions_do_not_accuse_the_search(self):
        """As in a real pull request that changed its code and the documents of its benchmark: the search was the same."""
        rows = lambda place, *found: place.write_text("".join(  # noqa: E731
            json.dumps({"id": name, "relevant": [source], "retrieved": ids}) + "\n" for name, source, ids in found))
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            old, new, control, made = (Path(folder) / name for name in ("a", "b", "c", "r"))
            rows(old, ("hyde?", "rewrite", ["weather", "rewrite"]), ("gone?", "parser", ["parser"]), ("moved?", "a", ["a"]))
            rows(new, ("hyde?", "rewrite", ["weather", "tables", "rewrite"]), ("new?", "tables", ["tables"]), ("moved?", "b", ["b"]))
            save = ["--save", str(made), str(old), str(new), "--k", "2"]
            self.assertEqual(comment.main(save), 1)
            said = comment.render(comment.read(made))
            self.assertIn("🟡 Memora: 1 of 1 search tests got worse, and it can't tell if the search or the tests did it", said)
            self.assertIn("1 question now expects another source.", said)
            rows(control, ("hyde?", "rewrite", ["weather", "rewrite"]), ("gone?", "parser", ["parser"]), ("moved?", "a", ["a"]))
            self.assertEqual(comment.main([*save, "--control", str(control)]), 0)
            said = comment.render(comment.read(made))
            self.assertIn("the tests changed, not the search. 1 of 3 search tests got worse", said)
            self.assertIn("1 new question has nothing to compare with yet. This pull request takes 1 question out of the check.", said)
            rows(control, ("hyde?", "rewrite", ["weather", "rewrite"]), ("gone?", "parser", ["x"]), ("moved?", "a", ["a"]))
            self.assertEqual(comment.main([*save, "--control", str(control)]), 0)  # It broke the question that it takes out.
            self.assertIn("🟠 Memora: 1 of 3 search tests got worse, and this pull request accepts it", comment.render(comment.read(made)))

    def test_the_workflow_that_writes_never_takes_the_code(self):
        said = start.poster()
        self.assertNotIn("checkout", said)
        self.assertNotIn("pull_request_target", said)
        self.assertEqual(re.findall(r"^ +([\w-]+): (read|write)", said, re.M), [("actions", "read"), ("pull-requests", "write")])


if __name__ == "__main__":
    unittest.main()
