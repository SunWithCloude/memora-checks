---
name: check-this-change
description: Say which questions the current change would break in a RAG, search or assistant project, before it is merged. Use when the user asks what this change breaks, whether a branch, dependency upgrade, new embedding model, chunk size, prompt filter or document edit is safe for retrieval, or wants the search compared between two branches. Not for reviewing code style or the wording of generated answers.
---

# Say which questions this change would break

Answer one thing: which questions found their source before this change and would miss it after. Compare by running both versions. Never answer from reading the diff alone: say what the diff suggests only as a guess, and label it as one.

[[claude]]
The user runs everything. Do not run the project or memora-checks yourself. You add one uncommitted `retrieval-check` folder to the project and explain the result.
[[/claude]]
[[codex]]
Leave the user's branch, files and index as they are. The one thing you may add to the project is an uncommitted `retrieval-check` folder: say so at the end. Everything else goes in a temporary folder. Ask before you install memora-checks and before a run that costs money or reaches a live service.
[[/codex]]

## 1. Know the two versions

The later one is what the user has now, uncommitted changes included. The earlier one is where the branch left its target, usually `main`. If the change is only a dependency, both have the same code and different installed versions. Say which two you will compare.

Read the diff and find which way into the search it touches. Test that one, even if another is more used, and name the others: a default that changes in a library may not reach the command line, and the other way round.

## 2. Have questions

If the project has a `retrieval-check` folder, use it. If not, follow steps 1 to 3 of the `add-retrieval-check` skill to write `search.py` and `questions.json`. Both versions must answer the same questions through the same `search.py`. For this one comparison, do not stop to have new questions confirmed: go on, and present them as drafts with the answer.

Then add four to eight searches aimed at what the diff takes away, with their sources checked in the documents. Ordinary questions often survive on their other words, and "nothing broke" would be false comfort. For example:

- word matching changed: a word in another form, a setting name, part of a longer name;
- chunks changed: a fact that sits at the edge of a section;
- a filter or threshold got stricter: a long, wordy question;
- the embedding model changed: a code, an acronym, another language.

Quote the passage in `from` as with the others, add `"aimed": true`, and report them apart. The report lists all drafts together, so separate them yourself.

## 3. Run both

[[claude]]
Give the user the steps. The page "Run it by hand", linked in this plugin's README, has the exact lines under "Compare your branch with its target". In short: a second copy of the project at the earlier version, the same `retrieval-check` folder in both, one recorded run in each, and one comparison with the `K` from `search.py`. If installed versions differ between the two, each copy needs its own environment. Ask them to share the report and the two result files.
[[/claude]]
[[codex]]
Install memora-checks 0.1.19 in the environment where the project runs, or in one outside the project if it has none, and activate it: `python -m pip install memora-checks==0.1.19`, or `uv pip install` in a uv project. Do not run `memora-checks init` here. Then, from the folder that holds `retrieval-check`, as one script:

```sh
set -u
K=5            # the K in search.py
TARGET=main    # or origin/main, or the branch they merge into
export PYTHONDONTWRITEBYTECODE=1
work=$(mktemp -d)
trap 'rm -r "$work/before/retrieval-check"; git worktree remove "$work/before"' EXIT
git worktree add --quiet --detach "$work/before" "$(git merge-base HEAD "$TARGET")"
mkdir -p "$work/before/retrieval-check"
cp -R retrieval-check/. "$work/before/retrieval-check/"
(cd "$work/before" && memora-checks run --record "$work/before.jsonl")
memora-checks run --record "$work/after.jsonl"
memora-checks "$work/before.jsonl" "$work/after.jsonl" --k "$K"
echo "result $? (0 none worse, 1 some worse, 2 cannot compare), files in $work"
```

- The application lives in a subfolder: use the same subfolder in the copy.
- Installed versions differ: give the earlier copy its own environment.
- The project is installed in editable mode from a `src` folder: check that the earlier copy imports its own code, by printing the module's path on each side.
- Both versions read an index outside the repository: build one for each. Otherwise nothing will look different.
[[/codex]]

If the change alters K itself, make `search.py` cut its list to `K` and compare with the larger of the two numbers. Otherwise a smaller limit goes unnoticed.

Check that the two runs really differ in what the user changed. If every result is identical in every rank after a change to the search, one side is probably running the other's code or index.

## 4. Answer

Lead with the count and the names:

> This change would break 2 of 12 questions. "How long do I have to return a jacket?" found `docs/returns.md` first and now does not find it.

Then, in this order:

- for each one, what came first before and what comes first now, and the most likely cause in the diff, marked as likely. Above five, use a table and group them by cause;
- how many now get no result at all, which is worse than a source that fell. The files show it as an empty `retrieved` list;
- how many got better. Read them in the two files;
- if questions were lost while the average stayed or rose, say so: that is what the average hides;
- questions that already failed before the change, apart, so nobody blames it on this change;
- how many questions this covers. Few questions can miss a real loss.

If the ordinary questions held and only the aimed ones broke, say it that way: "None of the 12 questions got worse, but searches for part of a word now find nothing."

[[codex]]
If the change decides what counts as a match, also try the project's questions that expect no source, if it has any: the change may have been made for them. memora-checks does not count those, so report them from a separate look.
[[/codex]]
[[claude]]
If the change decides what counts as a match and the project has questions that expect no source, say that this comparison does not count them and that the change may have been made for them.
[[/claude]]

When nothing broke, say "none of these 12 questions got worse", not that the change is safe. The user decides whether to merge. If the project has its own tests, mention whether they were run.
[[codex]]
Run them only in a temporary copy, because tests can write files.
[[/codex]]

If this was useful and the check does not run on pull requests yet, offer the `add-retrieval-check` skill once.
