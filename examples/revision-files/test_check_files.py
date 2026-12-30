# SPDX-License-Identifier: Apache-2.0
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from check_files import Stop, check, main

HERE = Path(__file__).parent


def load(name):
    return json.loads((HERE / name).read_text())


class RevisionFilesTest(unittest.TestCase):
    def setUp(self):
        self.record, self.saved = load("indexed.json"), load("hits.json")

    def run_hits(self, *hits, k=3):
        self.saved["questions"][0]["hits"] = list(hits)
        self.saved["k"] = k
        report = check(self.record, self.saved)
        return report["verdict"], [(hit["rank"], hit["state"]) for hit in report["hits_to_review"]]

    def test_rollback_with_a_retired_second_hit_blocks_at_rank_two(self):
        report = check(self.record, self.saved)
        self.assertEqual(report["verdict"], "BLOCK")
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["hits_to_review"], [{"question": "shipping-cost", "rank": 2, "state": "retired",
                                                     "passage": "s2-returns", "page": "shipping", "revision": "2"}])

    def test_same_files_before_the_rollback(self):
        self.record["current"]["shipping"] = "2"
        self.assertEqual(self.run_hits("s2-cost", "s2-returns"), ("PASS", []))
        self.assertEqual(self.run_hits("s2-cost", "s1-returns"), ("BLOCK", [(2, "retired")]))

    def test_all_hits_current_passes(self):
        self.assertEqual(check(self.record, load("hits-fixed.json"))["verdict"], "PASS")

    def test_unrecorded_and_missing_ids_are_incomplete(self):
        self.assertEqual(self.run_hits("s1-cost", "s0-old"), ("INVALID", [(2, "unknown")]))
        self.assertEqual(self.run_hits("s1-cost", None), ("INVALID", [(2, "unknown")]))

    def test_retired_hit_beats_an_unknown_one(self):
        self.assertEqual(self.run_hits("s1-cost", "x", "s2-cost"), ("BLOCK", [(2, "unknown"), (3, "retired")]))

    def test_only_the_first_k_hits_count(self):
        self.assertEqual(self.run_hits("s1-cost", "s2-returns", "x", k=1), ("PASS", []))

    def test_page_missing_from_the_hits_blocks(self):
        self.assertEqual(self.run_hits("h1-week"), ("BLOCK", []))
        self.assertEqual(self.run_hits(), ("BLOCK", []))

    def test_one_id_in_two_revisions_needs_equal_text(self):
        extra = {"id": "s1-returns", "page": "shipping", "revision": "2"}
        self.record["passages"].append(extra)
        self.assertEqual(self.run_hits("s1-cost", "s1-returns"), ("INVALID", [(2, "unknown")]))
        for row in self.record["passages"]:
            if row["id"] == "s1-returns":
                row["text_sha256"] = "aa"
        self.assertEqual(self.run_hits("s1-cost", "s1-returns"), ("PASS", []))
        extra["text_sha256"] = "bb"  # edited under the same ID: the hit must say which text it had
        self.assertEqual(self.run_hits("s1-cost", "s1-returns"), ("INVALID", [(2, "unknown")]))
        for seen, expected in (("aa", "PASS"), ("bb", "BLOCK"), ("cc", "INVALID")):
            self.assertEqual(self.run_hits("s1-cost", {"id": "s1-returns", "text_sha256": seen})[0], expected)

    def test_revision_ten_is_not_revision_one(self):
        self.record["passages"].append({"id": "s10", "page": "shipping", "revision": "10"})
        self.assertEqual(self.run_hits("s1-cost", "s10"), ("BLOCK", [(2, "retired")]))

    def test_broken_files_stop(self):
        def broken(change):
            record, saved = copy.deepcopy(self.record), copy.deepcopy(self.saved)
            change(record, saved)
            with self.assertRaises(Stop):
                check(record, saved)

        broken(lambda record, saved: record["current"].pop("shipping"))
        broken(lambda record, saved: record["current"].pop("hours"))
        broken(lambda record, saved: record["passages"][0].pop("revision"))
        broken(lambda record, saved: record["passages"].append({"id": "s1-cost", "page": "hours", "revision": "1"}))
        broken(lambda record, saved: saved["questions"][0].pop("hits"))
        broken(lambda record, saved: saved["questions"][0].update(pages=[]))
        broken(lambda record, saved: saved["questions"][0].update(pages=["shiping"]))
        for value in (0, "3", None, True):
            self.saved["k"] = value
            with contextlib.suppress(Stop):
                self.assertEqual(check(self.record, self.saved)["verdict"], "INVALID", value)

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.json"
            bad.write_text((HERE / "hits-fixed.json").read_text().replace('"k": 3', '"k": 3, "k": 1'))
            for name, code in ((HERE / "hits.json", 1), (HERE / "hits-fixed.json", 0), (bad, 2), ("nowhere.json", 2)):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main([str(HERE / "indexed.json"), str(name)]), code)


if __name__ == "__main__":
    unittest.main()
