# SPDX-License-Identifier: Apache-2.0
import json
import unittest

from forbidden_ranks import report
from memora_dify.policy import evaluate


def row(q, retrieved, forbidden):
    return {"id": q, "relevant": ["new"], "forbidden": forbidden,
            "retrieved": retrieved, "abstain": False}


class ForbiddenRanksTest(unittest.TestCase):
    def check(self, rows, k, *, strict=False):
        before = json.dumps([{**r, "retrieved": ["new"]} for r in reversed(rows)])
        after = json.dumps(rows)
        result = report(before, after, k, require_known_sources=strict)
        self.assertEqual(result["decision"], evaluate(before, after, k, strict))
        return result

    def test_ranks_follow_candidate_order_including_repeated_hits_and_gaps(self):
        result = self.check([row("shipping", ["new", "z", None, "a", "z", "a"], ["a", "z"]),
                             row("hours", ["new", "z"], ["a"])], 5, strict=True)
        self.assertEqual(result["decision"]["verdict"], "BLOCK")
        self.assertEqual(result["decision"]["findings"][0]["null_positions"], [3])
        self.assertEqual(result["forbidden_ranks"], [
            {"id": "shipping", "source": "z", "rank": 2},
            {"id": "shipping", "source": "a", "rank": 4},
            {"id": "shipping", "source": "z", "rank": 5},
        ])

    def test_cutoff_and_exact_ids(self):
        result = self.check([row("q", ["new", "policy@10", "policy@1#x", "policy@1"],
                                 ["policy@1", "policy@1#*"])], 3)
        self.assertEqual(result["decision"]["verdict"], "PASS")
        self.assertEqual(result["forbidden_ranks"], [])

    def test_strict_unknown_is_not_a_forbidden_hit(self):
        result = self.check([row("q", ["new", None], ["old"])], 2, strict=True)
        self.assertEqual(result["decision"]["verdict"], "INVALID")
        self.assertEqual(result["decision"]["findings"][0]["null_positions"], [2])
        self.assertEqual(result["forbidden_ranks"], [])

    def test_malformed_candidate_keeps_the_policy_error(self):
        before = json.dumps([row("q", ["new"], ["old"])])
        self.assertEqual(report(before, "{", 2),
                         {"decision": evaluate(before, "{", 2), "forbidden_ranks": []})


class RevisionRuleTest(unittest.TestCase):
    def run_pair(self, hits, k=3, *, label="policy@1#*", strict=False, enabled=True):
        before = [row("a", ["new"], [label])]
        after = [row("a", hits, [label])]
        return report(json.dumps(before), json.dumps(after), k, require_known_sources=strict,
                      revision_rules=enabled)

    def test_opt_in_only_and_cannot_match_revision_ten(self):
        hits = ["new", "policy@1#returns", "policy@10#returns"]
        self.assertEqual(self.run_pair(hits, enabled=False)["decision"]["verdict"], "PASS")
        result = self.run_pair(hits)
        self.assertEqual(result["decision"]["verdict"], "BLOCK")
        self.assertEqual(result["forbidden_ranks"],
                         [{"id": "a", "source": "policy@1#returns", "rank": 2}])
        self.assertEqual(self.run_pair(["new", "policy@10#x"])["decision"]["verdict"], "PASS")
        self.assertEqual(self.run_pair(hits, k=1)["decision"]["verdict"], "PASS")

    def test_nulls_and_repeated_passages(self):
        result = self.run_pair(["new", None, "policy@1#y", "policy@1#y", "policy@1#b"],
                               k=5, strict=True)
        self.assertEqual(result["decision"]["findings"][0]["null_positions"], [2])
        self.assertEqual([h["rank"] for h in result["forbidden_ranks"]], [3, 4, 5])
        self.assertEqual(self.run_pair(["new", None], strict=True)["decision"]["verdict"],
                         "INVALID")

    def test_policy_is_frozen_across_reordered_captures(self):
        rule = ["policy@1#*"]
        a = row("a", ["new", "policy@1#x"], rule)
        b = row("b", ["new"], ["other@1#*"])
        result = report(json.dumps([a, b]), json.dumps([b, row("a", ["new"], rule)]),
                        2, revision_rules=True)
        self.assertEqual(result["decision"]["verdict"], "PASS")
        result = report(json.dumps([a]), json.dumps([row("a", ["new"], [])]),
                        2, revision_rules=True)
        self.assertEqual(result["decision"]["verdict"], "INVALID")

    def test_bad_rule_or_conflicting_label_stops_comparison(self):
        with self.assertRaises(ValueError):
            self.run_pair(["new"], label="#*")
        with self.assertRaises(ValueError):
            self.run_pair(["new"], enabled="false")
        labels = row("a", ["policy@1#current"], ["policy@1#*"])
        labels["relevant"] = ["policy@1#current"]
        raw = json.dumps([labels])
        with self.assertRaises(ValueError):
            report(raw, raw, 1, revision_rules=True)

    def test_expansion_cannot_bypass_size_or_capped_id_limits(self):
        result = self.run_pair(["policy@1#" + str(i) for i in range(100)])
        self.assertEqual(result["decision"]["verdict"], "INVALID")
        self.assertEqual(result["forbidden_ranks"], [])
        self.assertFalse(result["decision"]["allow_release"])


if __name__ == "__main__":
    unittest.main()
