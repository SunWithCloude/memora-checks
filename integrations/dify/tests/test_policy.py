# SPDX-License-Identifier: Apache-2.0
import json
import unittest
from memora_dify.policy import evaluate

def row(id, wanted, got, forbidden=None, abstain=False):
    return {"id":id,"relevant":wanted,"retrieved":got,"forbidden":forbidden or [],"abstain":abstain}
def run(old, new, k=2, **options):
    return evaluate(json.dumps(old), json.dumps(new), k, **options)

class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.old = [row("shipping",["policy@2"],["policy@2","faq@1"],["policy@1"]),
                    row("invoice",["billing@1"],["faq@1","terms@1","billing@1"]),
                    row("hours",["hours@1"],["hours@1"])]
        self.bad = [row("shipping",["policy@2"],["policy@1","faq@1","policy@2"],["policy@1"]),
                    row("invoice",["billing@1"],["billing@1","faq@1"]),self.old[2]]
        self.good = [self.old[0],self.bad[1],self.old[2]]
    def test_tied_aggregate_blocks(self):
        value=run(self.old,self.bad)
        self.assertEqual(value["verdict"],"BLOCK")
        self.assertEqual(value["comparison"]["recall_before"],0.6667)
        self.assertEqual(value["comparison"]["recall_after"],0.6667)
        self.assertEqual(value["findings"][0]["missing"],["policy@2"])
        self.assertEqual(value["findings"][0]["forbidden_retrieved"],["policy@1"])
    def test_corrected_pass(self):
        self.assertEqual(run(self.old,self.good)["verdict"],"PASS")
    def test_stale_but_required_found(self):
        newer=[row("shipping",["policy@2"],["policy@2","policy@1"],["policy@1"])]
        self.assertEqual(run(self.old[:1],newer)["verdict"],"BLOCK")
    def test_existing_missing_blocks(self):
        self.assertEqual(run(self.old,self.old)["verdict"],"BLOCK")
    def test_null_only_abstain(self):
        old=[row("unknown",[],[],abstain=True)]
        new=[row("unknown",[],[None,None,"outside"],abstain=True)]
        val=run(old,new)
        self.assertEqual(val["verdict"],"PASS")
        self.assertEqual(val["comparison"]["worse"],[])

    def test_null_check_defaults_to_off(self):
        candidate = [row("hours", ["hours@1"], ["hours@1", None])]
        result = run(self.old[2:], candidate)
        self.assertEqual(result, run(self.old[2:], candidate, require_known_sources=False))
        self.assertEqual(result["verdict"], "PASS")
        self.assertTrue(result["allow_release"])
        self.assertEqual(result["findings"], [])

    def test_null_alone_is_invalid_and_keeps_its_rank(self):
        candidate = [self.good[0], self.good[1], row("hours", ["hours@1"], [None, "hours@1", None])]
        result = run(self.old, candidate, k=3, require_known_sources=True)
        self.assertEqual(result["verdict"], "INVALID")
        self.assertFalse(result["allow_release"])
        self.assertIn("exporter", result["error"])
        self.assertEqual(result["comparison"], run(self.old, candidate, k=3)["comparison"])
        self.assertEqual(result["findings"], [{
            "id": "hours", "missing": [], "forbidden_retrieved": [],
            "unexpected_retrieval": False, "null_positions": [1, 3],
        }])

    def test_confirmed_failure_wins_over_a_null(self):
        one = lambda got, want=("a@1",), k=3, **row_options: run(
            [row("q", list(want), list(want), **row_options)], [row("q", list(want), got, **row_options)],
            k=k, require_known_sources=True)
        forbidden = one(["a@1", None, "a@0"], forbidden=["a@0"])
        self.assertEqual((forbidden["verdict"], forbidden["error"]), ("BLOCK", None))
        self.assertEqual(forbidden["findings"][0]["null_positions"], [2])
        # A null could be the one absent source, but it cannot be two of them.
        self.assertEqual(one([None, "b@1"])["verdict"], "INVALID")
        self.assertEqual(one([None, "b@1"], want=("a@1", "c@1"))["verdict"], "BLOCK")
        self.assertEqual(one([None, None], want=("a@1", "c@1"))["verdict"], "INVALID")
        # The forbidden source below k was never served.
        self.assertEqual(one(["a@1", None, "a@0"], k=2, forbidden=["a@0"])["verdict"], "INVALID")

    def test_a_confirmed_failure_on_another_question_wins(self):
        candidate = [row("shipping", ["policy@2"], ["policy@2", None], ["policy@1"]), self.good[1],
                     row("hours", ["hours@1"], ["faq@1"])]
        for ordered in (candidate, candidate[::-1]):
            result = run(self.old, ordered, require_known_sources=True)
            self.assertEqual(result["verdict"], "BLOCK")
            self.assertEqual({f["id"] for f in result["findings"]}, {"shipping", "hours"})

    def test_comparison_says_when_a_loss_is_unconfirmed(self):
        old = [row("shipping", ["policy@1"], ["policy@1", "faq@1"], ["policy@2"]),
               row("hours", ["hours@1"], ["hours@1"])]
        candidate = [row("shipping", ["policy@1"], [None, "faq@1"], ["policy@2"]),
                     row("hours", ["hours@1"], ["faq@1"])]
        off = run(old, candidate)["comparison"]
        self.assertNotIn("unconfirmed_losses", off)
        result = run(old, candidate, require_known_sources=True)["comparison"]
        self.assertEqual(result.pop("unconfirmed_losses"), ["shipping"])
        self.assertIn("not confirmed", result.pop("note"))
        self.assertEqual(result, off)

    def test_a_loss_is_confirmed_when_nulls_cannot_hide_it(self):
        want = ["a@1", "c@1"]
        both = [row("q", want, want)]
        note = lambda old, got, k=2: run(old, [row("q", want, got)], k=k, require_known_sources=True)["comparison"].get("unconfirmed_losses")
        self.assertIsNone(note(both, [None, "b@1"]))
        self.assertEqual(note(both, [None, None]), ["q"])
        self.assertEqual(note(both, ["a@1", None]), ["q"])
        self.assertIsNone(note(both, ["a@1", "b@1", None]))
        # c@1 was already absent before, so the one loss could still be the null.
        self.assertEqual(note([row("q", want, ["a@1"])], [None, "b@1"]), ["q"])
        # One source gained and one lost.
        self.assertEqual(note([row("q", want, ["a@1"])], ["c@1", None]), ["q"])

    def test_some_losses_are_real_but_not_which(self):
        def check(want, got, k, verdict="BLOCK", before=None):
            old, new = [row("q", want, before or want)], [row("q", want, got)]
            result = run(old, new, k=k, require_known_sources=True)
            self.assertEqual(result["verdict"], verdict)
            comparison = result["comparison"]
            partly = comparison.pop("partly_confirmed_losses", None)
            if partly:
                self.assertNotIn("unconfirmed_losses", comparison)
                self.assertEqual(comparison, run(old, new, k=k)["comparison"])
            return partly
        self.assertEqual(check(["a@1", "c@1"], [None, "faq@1"], 2), [{
            "id": "q", "lost": ["a@1", "c@1"], "at_least": 1,
            "note": "At least 1 of these 2 sources is missing. The null could account for either one."}])
        three = ["a@1", "c@1", "d@1"]
        self.assertEqual(check(three, [None, "faq@1", "b@1"], 3)[0]["note"],
                         "At least 2 of these 3 sources are missing. The null could account for any one of them.")
        self.assertEqual(check(three, [None, None, "b@1"], 3)[0]["note"],
                         "At least 1 of these 3 sources is missing. The 2 nulls could account for any 2 of them.")
        # Two nulls could hide both losses, and without a null in the top k both are real.
        both = ["a@1", "c@1"]
        self.assertIsNone(check(both, [None, None], 2, "INVALID"))
        self.assertIsNone(check(both, ["faq@1", "b@1", None], 2))
        self.assertIsNone(check(both, both, 2, "PASS"))
        self.assertIsNone(check(both, [*both, None], 3, "INVALID"))
        # d@1 was found and two others were lost: one of those two is still missing.
        found = check(three, ["d@1", None], 2, before=both)
        self.assertEqual((found[0]["lost"], found[0]["at_least"]), (both, 1))
        # With one row of each kind, each question gets its own explanation.
        old = [row("one", ["a@1"], ["a@1"]), row("two", both, both)]
        new = [row("one", ["a@1"], [None]), row("two", both, [None, "faq@1"])]
        mixed = run(old, new, require_known_sources=True)["comparison"]
        self.assertEqual(mixed["unconfirmed_losses"], ["one"])
        self.assertEqual([case["id"] for case in mixed["partly_confirmed_losses"]], ["two"])

    def test_null_in_baseline_or_beyond_k_is_ignored(self):
        old = [row("hours", ["hours@1"], [None, "hours@1"])]
        candidate = [row("hours", ["hours@1"], ["hours@1", "faq@1", None])]
        result = run(old, candidate, k=2, require_known_sources=True)
        self.assertEqual(result["verdict"], "PASS")
        self.assertTrue(result["allow_release"])
        self.assertEqual(result["findings"], [])

    def test_abstention_distinguishes_empty_from_null(self):
        empty = [row("unknown", [], [], abstain=True)]
        self.assertEqual(run(empty, empty, require_known_sources=True)["verdict"], "PASS")
        candidate = [row("unknown", [], [None], abstain=True)]
        result = run(empty, candidate, require_known_sources=True)
        self.assertEqual(result["verdict"], "INVALID")
        self.assertFalse(result["allow_release"])
        self.assertEqual(result["findings"][0]["null_positions"], [1])
        self.assertFalse(result["findings"][0]["unexpected_retrieval"])

    def test_null_preserves_other_findings_and_ranks(self):
        candidate = [row("shipping", ["policy@2"], [None, "policy@1", "policy@2"], ["policy@1"])]
        original = run(self.old[:1], candidate)
        self.assertNotIn("null_positions", original["findings"][0])
        result = run(self.old[:1], candidate, require_known_sources=True)
        self.assertEqual(result["findings"], [dict(original["findings"][0], null_positions=[1])])
        self.assertEqual(result["findings"][0]["missing"], ["policy@2"])
        self.assertEqual(result["findings"][0]["forbidden_retrieved"], ["policy@1"])

    def test_option_requires_a_boolean(self):
        for invalid in ("false", 0, 1, None):
            with self.subTest(value=invalid):
                result = run(self.old, self.good, require_known_sources=invalid)
                self.assertEqual(result["verdict"], "INVALID")
                self.assertFalse(result["allow_release"])

    def test_nonnull_abstain(self):
        old=[row("unknown",[],[None],abstain=True)]
        new=[row("unknown",[],[None,"bad@1"],abstain=True)]
        val=run(old,new)
        self.assertEqual(val["verdict"],"BLOCK")
        self.assertEqual(len(val["comparison"]["worse"]),1)
    def test_no_rank_compaction(self):
        old=[row("x",["ok@1"],["ok@1"])]
        new=[row("x",["ok@1"],[None,None,"ok@1"])]
        self.assertEqual(run(old,new)["verdict"],"BLOCK")
    def test_label_changes_invalid(self):
        self.assertEqual(run(self.old[:1],[row("shipping",["policy@1"],["policy@1"])])["verdict"],"INVALID")
    def test_duplicate_id_invalid(self):
        self.assertEqual(run(self.old+self.old[:1], self.old)["verdict"],"INVALID")
    def test_dropped_case_invalid(self):
        self.assertEqual(run(self.old,self.good[:2])["verdict"],"INVALID")
    def test_unlabeled_invalid(self):
        self.assertEqual(run([row("x",[],[])],[row("x",[],[])])["verdict"],"INVALID")
    def test_invalid_json_never_releases(self):
        for bad in ["{", '[{"id":"a","id":"b"}]',"[]", "[NaN]","null"]:
            self.assertFalse(evaluate(bad,bad,2)["allow_release"])
    def test_bad_k(self):
        for k in [True,0,-1,2.1,"2",101]:
            self.assertEqual(run(self.old,self.good,k)["verdict"],"INVALID")
    def test_conflicting_policy(self):
        both=[row("x",["s"],["s"],["s"])]
        self.assertEqual(run(both,both)["verdict"],"INVALID")

if __name__ == "__main__":
    unittest.main()
