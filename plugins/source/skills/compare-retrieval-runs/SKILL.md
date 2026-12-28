---
name: compare-retrieval-runs
description: Compare two saved files of search or RAG results, before and after a change, and name each question that lost its source. Use when the user already has results from two versions, in any language or format, and asks which questions got worse, better or changed.
---

# Compare two result files

[[claude]]
The user runs the comparison. Do not run memora-checks yourself. You prepare the files and explain the report.
[[/claude]]
[[codex]]
Ask before you install memora-checks.
[[/codex]]

1. Look at both files. They need the same questions, and for each one the sources that were found, in rank order. JSON Lines with one question per line works best:

   ```json
   {"id": "How long do I have to return a jacket?", "expected": ["returns.md"], "retrieved": ["returns.md", "shipping.md"]}
   ```

   If theirs are different, write converted copies and leave the originals alone. For long files write a small converter. Leave out `expected` when nobody knows the right source: the report then lists what changed and does not call it worse.

2. Ask how many results reach the model, if you cannot find it in the project. That number is k.

[[claude]]
3. Give the user the comparison to run with memora-checks 0.1.19: the earlier file, the later file, and the option k with that number. The page "Run it by hand", linked in this plugin's README, has the exact line. Ask them to share the report.
[[/claude]]
[[codex]]
3. Compare, the earlier file first:

   ```sh
   python -m pip install memora-checks==0.1.19
   memora-checks before.jsonl after.jsonl --k 5
   ```

   It ends with 0 when no question got worse, 1 when at least one did, and 2 when the files cannot be compared. `--max-lost 2` allows two.
[[/codex]]

4. Lead with the questions that got worse and the source each one lost, and say if the average hid it. The report only counts the ones that got better: find them in the two files. If the documents are in the project, open them and suggest a cause, marked as likely.

This compares sources. A different source is not always a worse one, and it says nothing about the wording of an answer. The user decides whether to ship.
