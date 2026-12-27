"""Regression tests for recording ranked source IDs."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from uuid import UUID

from memora_checks import record


class RecordTests(unittest.TestCase):
    def test_expected_text_is_one_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            record(path, {"invoice?": "billing"}, lambda _: ["billing", "faq"])
            self.assertEqual(json.loads(path.read_text()), {
                "id": "invoice?", "relevant": ["billing"], "retrieved": ["billing", "faq"],
            })

    def test_uuid_sources_are_saved_as_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            first, second = UUID(int=1), UUID(int=2)
            record(path, {"q": [first]}, lambda _: [second, first])
            self.assertEqual(json.loads(path.read_text()), {
                "id": "q", "relevant": [str(first)], "retrieved": [str(second), str(first)],
            })

    def test_invalid_retriever_output_names_question(self):
        invalid = ["billing", None, b"billing", {"id": "billing"}, [object()], [False], [1.5], [""], 42]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            for value in invalid:
                with self.subTest(value=value):
                    with self.assertRaisesRegex(ValueError, "invoice[?].*retrieved"):
                        record(path, {"invoice?": ["billing"]}, lambda _: value)
                    self.assertFalse(path.exists())

    def test_invalid_expected_sources_name_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            for value in ([None], [False], [object()], {"id": "x"}, b"x", [""]):
                with self.subTest(value=value):
                    with self.assertRaisesRegex(ValueError, "invoice[?].*relevant"):
                        record(path, {"invoice?": value}, lambda _: ["x"])
                    self.assertFalse(path.exists())

    def test_preserves_text_integers_and_rank_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            record(path, {"q": ["billing", 0], "unlabeled": None, "empty": []},
                   lambda q: iter(["billing", None, 0]) if q == "q" else [])
            self.assertEqual([json.loads(line) for line in path.read_text().splitlines()], [
                {"id": "q", "relevant": ["billing", 0], "retrieved": ["billing", None, 0]},
                {"id": "unlabeled", "retrieved": []},
                {"id": "empty", "relevant": [], "retrieved": []},
            ])

    def test_async_retriever_writes_the_same_file_as_a_regular_function(self):
        with tempfile.TemporaryDirectory() as tmp:
            sync_path = Path(tmp) / "sync.jsonl"
            async_path = Path(tmp) / "async.jsonl"
            cases = {"invoice?": ["billing"], "refund?": "returns"}

            async def search(question):
                return ["billing", "faq"] if question == "invoice?" else ["returns", "faq"]

            record(sync_path, cases, lambda question: ["billing", "faq"] if question == "invoice?" else ["returns", "faq"])
            record(async_path, cases, search)
            self.assertEqual(async_path.read_text(), sync_path.read_text())

    def test_async_retriever_uses_one_event_loop_for_all_questions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            loops = []

            async def search(question):
                loops.append(id(asyncio.get_running_loop()))
                return [question]

            record(path, ["first", "second", "third"], search)
            self.assertEqual(len(loops), 3)
            self.assertEqual(len(set(loops)), 1)
            self.assertEqual([json.loads(line)["retrieved"] for line in path.read_text().splitlines()],
                             [["first"], ["second"], ["third"]])

    def test_regular_retriever_never_starts_an_event_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            with mock.patch("asyncio.run", side_effect=AssertionError("event loop started")):
                record(path, {"q": ["billing"]}, lambda _: ["billing"])
            self.assertEqual(json.loads(path.read_text())["retrieved"], ["billing"])

    def test_async_retriever_inside_a_running_loop_asks_for_a_regular_function(self):
        async def search(question):
            return ["billing"]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"

            async def in_running_loop():
                with self.assertRaisesRegex(ValueError, "regular function"):
                    record(path, {"q": ["billing"]}, search)
                self.assertFalse(path.exists())
                record(path, {"q": ["billing"]}, lambda _: ["billing"])

            asyncio.run(in_running_loop())
            self.assertEqual(json.loads(path.read_text())["retrieved"], ["billing"])

    def test_invalid_async_retriever_output_names_question(self):
        async def search(question):
            return "billing"

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            with self.assertRaisesRegex(ValueError, "invoice[?].*retrieved"):
                record(path, {"invoice?": ["billing"]}, search)
            self.assertFalse(path.exists())

    def test_invalid_second_question_does_not_replace_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.jsonl"
            path.write_text("existing report")
            with self.assertRaisesRegex(ValueError, "second.*retrieved"):
                record(path, ["first", "second"], lambda q: ["x"] if q == "first" else "x")
            self.assertEqual(path.read_text(), "existing report")


if __name__ == "__main__":
    unittest.main()
