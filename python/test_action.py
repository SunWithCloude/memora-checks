"""The GitHub Action: action.yml and scripts/action.py, which run the package of the same commit."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memora_checks import __version__, comment

TOP = Path(__file__).resolve().parent.parent
SCRIPT = TOP / "scripts" / "action.py"
BEFORE = '{"id":"refund","relevant":["a"],"retrieved":["a","b"]}\n{"id":"ship","relevant":["c"],"retrieved":["c"]}\n'
AFTER = BEFORE.replace('["a","b"]', '["b"]')


@unittest.skipUnless(SCRIPT.exists(), "only in the repository")
class Action(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.at = Path(place.name)

    def run_it(self, step, **env):
        keep = {key: value for key, value in os.environ.items() if not key.startswith(("GITHUB_", "MEMORA_"))}
        env = keep | {"RUNNER_TEMP": str(self.at), "GITHUB_OUTPUT": str(self.at / "out"), "GITHUB_STEP_SUMMARY": str(self.at / "summary")} | env
        return subprocess.run([sys.executable, "-I", str(SCRIPT), step], cwd=self.at, env=env, capture_output=True, text=True, encoding="utf8")

    def mode(self, event):
        done = self.run_it("start", GITHUB_EVENT_NAME=event)
        return done.returncode, dict(line.split("=") for line in (self.at / "out").read_text().split()) if done.returncode == 0 else None

    def test_each_event_does_one_thing(self):
        self.assertEqual(self.mode("pull_request"), (0, {"mode": "check", "checkout": "true"}))
        (self.at / "out").unlink()
        self.assertEqual(self.mode("workflow_run"), (0, {"mode": "comment", "checkout": "false"}))
        (self.at / "out").unlink()
        self.assertEqual(self.mode("push"), (0, {"mode": "none", "checkout": "false"}))
        self.assertEqual(self.mode("pull_request_target"), (2, None))

    def test_two_result_files(self):
        (self.at / "b.jsonl").write_text(BEFORE)
        (self.at / "a.jsonl").write_text(AFTER)
        files = {"MEMORA_BEFORE": "b.jsonl", "MEMORA_AFTER": "a.jsonl", "MEMORA_K": "2"}
        self.assertEqual(self.run_it("check", **files).returncode, 1)
        self.assertIn("1 of 2 search tests got worse", (self.at / "summary").read_text(encoding="utf8"))
        self.assertFalse(comment.read(self.at / "memora-comment.json")["passes"])
        self.assertEqual(self.run_it("check", **files, MEMORA_REPORT_ONLY="true").returncode, 0)
        told = comment.read(self.at / "memora-comment.json")
        self.assertEqual((told["passes"], told["why"], told["counts"]["broken"]), (True, "told", 1))
        (self.at / "a.jsonl").write_text(BEFORE)
        self.assertEqual(self.run_it("check", **files, MEMORA_REPORT_ONLY="true").returncode, 0)
        self.assertIn("🔵 Memora is only watching: none of the 2 search tests got worse", (self.at / "summary").read_text(encoding="utf8"))

    def test_the_history_is_only_kept_when_it_is_asked_for(self):
        code = ("import sys; sys.argv = ['x']; import importlib.util as u\n"
                f"spec = u.spec_from_file_location('action', {str(SCRIPT)!r}); action = u.module_from_spec(spec); spec.loader.exec_module(action)\n"
                "action.comment.main = lambda told: print(told) or 0\naction.publish()")
        for value, asked in (("true", True), ("false", False), ("", False)):
            done = subprocess.run([sys.executable, "-I", "-c", code], cwd=self.at, env={**os.environ, "RUNNER_TEMP": str(self.at), "MEMORA_HISTORY": value}, capture_output=True, text=True)
            self.assertEqual((done.returncode, "--history" in done.stdout), (0, asked), done.stderr)
        self.assertIn('MEMORA_HISTORY: ${{ inputs.history }}', (TOP / "action.yml").read_text(encoding="utf8"))

    def test_the_documents_of_their_own_questions_are_a_test(self):
        code = ("import sys, json; sys.argv = ['x']; import importlib.util as u; from pathlib import Path\n"
                f"spec = u.spec_from_file_location('action', {str(SCRIPT)!r}); action = u.module_from_spec(spec); spec.loader.exec_module(action)\n"
                "here = Path.cwd()\n"
                "print(json.dumps([action.documents(here, here, []), action.documents(here, here, ['set.json'])]))")
        (self.at / "set.json").write_text("{}")
        (self.at / "search.py").write_text('DOCUMENTS = json.loads((ROOT / "set.json").read_text(encoding="utf8"))["notes"]\n')
        done = subprocess.run([sys.executable, "-I", "-c", code], cwd=self.at, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [["set.json"], []])

    def test_what_stops_it_is_never_a_pass(self):
        for env in ({"MEMORA_BEFORE": "b.jsonl"}, {"MEMORA_BEFORE": "no", "MEMORA_AFTER": "no", "MEMORA_K": "2"}, {}):
            self.assertEqual(self.run_it("check", **env).returncode, 2, env)
            self.assertEqual(json.loads((self.at / "memora-comment.json").read_text())["state"], "failed")

    def test_what_it_uses_is_pinned_and_the_guides_name_this_version(self):
        uses = re.findall(r"uses: (\S+)", (TOP / "action.yml").read_text(encoding="utf8"))
        self.assertTrue(uses and all(re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", name) for name in uses), uses)
        for name in ("README.md", "docs/guides/github-action.md"):
            named = set(re.findall(r"memora-checks@v([\d.]+\d)", (TOP / name).read_text(encoding="utf8")))
            self.assertEqual(named, {__version__}, name)


if __name__ == "__main__":
    unittest.main()
