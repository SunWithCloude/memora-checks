---
name: add-search-test
description: Keep a list of questions with their right sources as a test in the project's own test suite, so a change that makes the search lose one of them fails and names it. Use when the user wants to test retrieval, catch regressions from new chunking, embeddings, reranking or documents, or have that checked on every pull request in a RAG, search or assistant project. Not for judging the wording of generated answers.
---

# Keep the questions as a test in the project

Write two files in the user's project: a list of questions with the source that answers each one, and a test that asks the project's own search every question and names the ones that miss their source. It uses the test tool the project already has. It adds no package, no service and no new automation: if the project runs its tests on pull requests, this one runs there too.

The user runs the tests, and decides what to commit.

## 1. Look at what is there

Find the search, the name of each source and K, as steps 2 and 3 of the `check-this-change` skill describe. Then look at how the project tests: the tool, the folder, how other tests get an index or a fake key, and whether tests run on pull requests. Follow that. If a test already asks this same search real questions with the same K, extend it. Otherwise add a new one and leave the others alone.

If the search needs a paid service or a hosted index, say what each run would call and ask before you go on. A test that spends money on every pull request is the user's decision.

If the project has no tests at all, say so and ask whether they want this to be the first.

## 2. Write the questions

One file that people can read and edit, next to the other test data:

```json
[
  {
    "question": "How long do I have to return a jacket?",
    "expected": ["docs/returns.md"],
    "why": "docs/returns.md: Items can be sent back for 30 days"
  }
]
```

If the project has labelled questions in a data file, have the test read them there and add only new ones here. If they are written inside other tests, leave them there. Otherwise write eight to twelve by the rules in step 3 of `check-this-change`. Show every question that you wrote to the user and wait for corrections: from here on they decide whether a change passes.

The questions and source names will be in the repository. If it is public, anyone can read them.

## 3. Write the test

- Call the search the way the application does and read its settings from the application instead of copying them, so a change to a default is noticed too.
- A question passes when at least one expected source is in the first K. One that expects no source has an empty `expected` list and passes when the search returns nothing.
- Ask every question before failing, so one run names all of them.
- Make the failure say what a person needs: "2 of 12 questions lost their source", then each question, the source it should find, and what came first instead.
- Questions that already miss their source on the branch this one merges into must not block anyone. Mark those with `"known_miss": true`. The test lists them without failing, and says so when one starts to pass, so the mark can be removed. Never mark a question that only misses its source on the user's current branch: that is the loss this test exists to show. If the user decides that the loss is intended, they change that question or take it out, on purpose.
- If the search returns nothing at all for every question, fail with that message: the index is probably missing, not the sources.

## 4. Prove that it catches something

Ask the user to run it on the branch this one merges into, in a temporary copy of the project with the new files added, to find the known misses. Then on their current branch: if it fails there, the branch broke something, and that is a finding, not a problem with the test.

Then suggest one small change that should hurt, such as a stricter filter or one document removed, in a temporary copy of the project. The test must name questions there that it did not name before the change. If it stays silent, find out why before you call it done: the test may read a saved index, or the source may be a whole file that still ranks through its other text.

## 5. Report

Start with what they can now see: which questions already miss their source, and which ones the trial change broke. Then the files that were written, that nothing is committed, and whether the project's tests already run on pull requests.

Say what this does not do: it checks which sources are found, not the wording of an answer, and only for the questions in the list.
