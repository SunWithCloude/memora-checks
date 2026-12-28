---
name: add-retrieval-check
description: Set up a check that names the questions a change would break in a RAG, search or assistant project, before it is merged. Use when the user wants to test retrieval, catch regressions from new chunking, embeddings, reranking or documents, or run that check on every pull request. Not for judging the wording of generated answers.
---

# Add a check that names the questions a change breaks

The project's own search answers the same questions before and after a change. Each question that loses its source is named. It looks at which sources are found, never at the wording of the answer. Tell the user this once.

Your part is what a tool cannot guess: where the search is, how to call it, and which source really answers each question. memora-checks, an open source Python package from the maker of this plugin, does the comparison and the pull request comment.

[[claude]]
You read the project and write two files. The user runs everything: do not run the project, its tests or memora-checks yourself, and do not install, commit or push anything.
[[/claude]]
[[codex]]
Ask before you install memora-checks, and before the first run if a search costs money or reaches a live service. Do not commit or push. Do not change the application's code.
[[/codex]]

## 1. Find the search

Find the function or method that takes a question and returns ranked passages, before a model writes the answer. It may be a method of a class, need a built index, or sit behind a command or an endpoint. Follow the code from what users touch down to it. If several exist, say which one real users reach and why, and ask when you are not sure.

Note three things:

- **The name of each source.** Use one that survives rebuilding the index: a file path, a page address, a document ID. Never a random chunk ID. If a result also has a section or heading, use file and section together, so a lost passage is noticed while the rest of its file still ranks.
- **How many results reach the model.** This is K. Take it from the application's own setting.
- **What it needs:** an index, a database, a key, a paid service.

Look for what is already there: an earlier memora-checks setup and the version it pins, a test that already covers search, and any project rule about automatic checks or comments on pull requests. If something conflicts, tell the user before you go on.

- **A library with no documents of its own:** use its labelled benchmark or example documents, and its defaults as the application's setting.
- **Documents that are not in the repository:** ask for a sample they may use. If there is none, use the project's own documentation as a stand-in and say so.
- **Too few documents:** if there are not several times more sources than K, almost nothing can drop out. Add the project's own documentation next to them as a stand-in, or say that the check is weak until there are more.

If the project is not Python, say that this setup is for Python and offer the `compare-retrieval-runs` skill, which works with files from any language.

## 2. Write `retrieval-check/search.py`

Put the folder where the application runs from. The file needs a number `K` and a function `search(question)` that returns source names, best first, each once:

```python
"""How memora-checks asks this project's search a question."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shop.retrieval import Retriever

K = 5  # how many results reach the model

retriever = Retriever.from_folder(ROOT / "docs")


def search(question):
    hits = retriever.top(question, limit=max(K, 10))
    return list(dict.fromkeys(hit.path for hit in hits))
```

Call the search the way the application does, with its own settings. Read them from the application instead of copying the values, so a change to a default is noticed too. Ask for ten results if that leaves the first K as they are, so the report can say that a source fell to eighth place. Otherwise keep the application's limit.

`search` receives only the question. If the project's search also needs a topic, a customer or a collection, look it up from the question inside this file.

The older version of the project must be able to run this file too, so import nothing that only the new version has.

## 3. Write `retrieval-check/questions.json`

**The project already has questions with expected sources,** in its tests or a benchmark: use those labels as they are, with no `draft`. They are worth more than new ones. Leave out questions that expect no source, say how many, and say that this check will not notice if the search starts returning something for them. Tell the user that these questions will fail the check when they break, and ask if they would rather only be told.

**It has none, or only a few:** write enough to reach eight to twelve:

```json
{
  "questions": [
    {
      "question": "How long do I have to return a jacket?",
      "expected": ["docs/returns.md"],
      "draft": true,
      "from": "docs/returns.md: Items can be sent back for 30 days"
    }
  ]
}
```

- Open the document and read the passage before you name it. Quote it in `from`. Never take the expected source from what the search returns today: that would approve its mistakes.
- Write what a person would ask, not a heading copied from the document. Mix full sentences, some with other words than the document uses, and two or three bare searches such as a setting name, a code or one word.
- `expected` uses exactly the names that `search` returns.
- Use support tickets or logs only if the user points you to them, and leave out personal details.
- Keep `"draft": true` on every question that you wrote. A draft is named when it breaks but does not block. The user removes that line from the ones they agree with.

Show new questions to the user and wait for corrections.
[[claude]]

You may check that both files have no syntax errors, without importing the project.
[[/claude]]

## 4. Turn it on

[[claude]]
The user does the next step, from the folder that holds `retrieval-check`, in the project's own environment: get memora-checks 0.1.19 and run its `init` command. The page "Run it by hand", linked in this plugin's README, has the exact lines. It keeps your two files, asks every question, saves today's results and tries the check in a clean copy. Then it writes two GitHub Actions workflows: one runs the check with read access only, the other writes one comment on the pull request.

Tell the user about the option that fits:

- the index is built from files in the repository: `--no-baseline`. Each pull request then compares against its target branch and there are no saved results to maintain;
- the index is built by a command: `--build`, followed by that command in quotes;
- they only want to be told: `--report-only`, which can go with either one.

Ask them to share what it prints. If it stops, fix your file from the message and ask them to run it again.
[[/claude]]
[[codex]]
In the project's own environment, from the folder that holds `retrieval-check`:

```sh
python -m pip install memora-checks==0.1.19
memora-checks init
```

It keeps your two files, asks every question, saves today's results in `baseline.jsonl` and tries the check in a clean copy. Then it writes two GitHub Actions workflows: one runs the check with read access only, the other writes one comment on the pull request.

- The index is built from files in the repository: add `--no-baseline`. Each pull request then compares against its target branch, and there are no saved results to maintain.
- The index is built by a command: add `--build "python ingest.py"`.
- They only want to be told: add `--report-only`. It can go with either one.

If it stops, read the message and fix your file. Never edit the application to make the check pass.
[[/codex]]

## 5. Prove that it catches something

A check that has never failed proves nothing.

[[claude]]
Suggest one small change that should hurt, such as a stricter filter, a different ranking or one document removed, made in a temporary copy. The user runs the check there. It must name the questions that lost their source.
[[/claude]]
[[codex]]
In a temporary copy of the project, never in the user's own files, make one small change that should hurt: a stricter filter, a different ranking or one document removed. If the project's notes mention a change that once hurt, use that. Run the check there. It must name the questions that lost their source. Delete the copy afterwards.
[[/codex]]

If it stays silent, find out why: both sides may read the same hosted index, or the source is a whole file that still ranks through its other text.

## 6. Report

Start with what they can now see: which questions already miss their source today, and which ones the trial change broke. Then:

- the files that were written, and that nothing is committed. The comment starts to appear once they are on the main branch;
- that a question which already fails today does not block anyone;
- that anyone who can read the repository can read the questions and source names;
- that a hosted index shared by both versions shows no difference, so they need a separate one;
- that a key the search needs has to be added as a repository secret, and pull requests from forks do not receive it.

Do not call the project safe, certified or tested beyond these questions.
