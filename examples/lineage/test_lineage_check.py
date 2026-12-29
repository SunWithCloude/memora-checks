import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def run(gold, before, after, lineage=None, reloaded=None, k=3):
    with tempfile.TemporaryDirectory() as folder:
        def put(name, value):
            path = os.path.join(folder, name)
            with open(path, "w") as file:
                json.dump(value, file)
            return path
        args = [put("g", gold), put("b", before), put("a", after), "--k", str(k)]
        if lineage is not None:
            args += ["--lineage", put("l", lineage)]
        if reloaded is not None:
            args += ["--reloaded", put("r", reloaded)]
        done = subprocess.run([sys.executable, os.path.join(HERE, "lineage_check.py"), *args], capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr


G, B = {"q": [["a", "b"]]}, {"q": ["a", "x", "b"]}


class LineageCheck(unittest.TestCase):
    def test_any_of_one_alternative_is_enough(self):
        self.assertEqual(run(G, B, {"q": ["x", "y", "b"]})[0], 0)
        self.assertEqual(run(G, B, {"q": ["x", "y", "z", "b"]})[0], 1)

    def test_all_of_every_piece_is_needed(self):
        code, out = run({"q": [["a"], ["b"]]}, B, {"q": ["a", "x", "y"]})
        self.assertEqual(code, 1)
        self.assertIn("LOST   q / evidence 2: b, rank 3 -> not returned", out)

    def test_split_chunk_counts_through_a_verified_child(self):
        self.assertEqual(run(G, B, {"q": ["a2", "x"]}, {"a": {"a1": "verified", "a2": "verified"}})[0], 0)

    def test_without_the_lineage_the_same_run_looks_lost(self):
        self.assertEqual(run(G, B, {"q": ["a2", "x"]})[0], 1)

    def test_inferred_only_asks_for_review(self):
        code, out = run(G, B, {"q": ["a2", "x"]}, {"a": {"a2": "inferred"}})
        self.assertEqual(code, 3)
        self.assertIn("REVIEW q / evidence 1", out)

    def test_removed_chunk_is_lost(self):
        self.assertEqual(run({"q": [["a"]]}, B, {"q": ["x"]}, {"a": {}})[0], 1)

    def test_loss_only_after_reload(self):
        code, out = run(G, B, B, reloaded={"q": ["x", "y"]})
        self.assertEqual(code, 1)
        self.assertIn("after: 0 lost", out)
        self.assertIn("reloaded: 1 lost", out)

    def test_files_that_do_not_fit(self):
        self.assertEqual(run(G, B, {"other": ["a"]})[0], 2)
        self.assertEqual(run(G, B, {"q": ["a", "a"]})[0], 2)
        self.assertEqual(run(G, B, B, {"a": {"a1": "maybe"}})[0], 2)
        self.assertEqual(run({"q": []}, B, B)[0], 2)

    def test_missing_before_is_said_and_is_not_a_loss(self):
        code, out = run({"q": [["n"]]}, B, {"q": ["x"]})
        self.assertEqual(code, 0)
        self.assertIn("Already missing before the update: q / evidence 1", out)


if __name__ == "__main__":
    unittest.main()
