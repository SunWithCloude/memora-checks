# Guide for coding agents

Memora Checks is an open source tool for retrieval regression testing. It runs the same questions through a search or RAG application before and after a change, and names each question that lost its source.

This file has two parts: how to add the check to someone's project, and how to work on this repository. It is for people too.

## Add the check to a project

### When it fits

Use it when the project looks up documents and something about that search is about to change: the embedding model, chunking, reranker, index, filters or the documents themselves.

It does not judge the wording of a generated answer, and it is not a monitoring service. For those, the project needs another tool.

### Ask first

- Ask before adding the package to the project.
- Find out whether one search costs money. Recording runs every question once per version. `memora-checks init` can call the search up to 80 times with its default 12 questions.
- Use a test or local index. Result files contain the questions and the source names, so ask before committing them to a public repository.

### 1. Install

```sh
pip install memora-checks                  # Python 3.10 or later
npm install --save-dev memora-checks       # Node.js 20 or later
```

For Python, use the project's own environment. If `pip` answers `externally-managed-environment`, create one first: `python3 -m venv .venv && . .venv/bin/activate`.

There are no other dependencies, no account and no API key. `memora-checks --demo` (or `npx memora-checks --demo`) shows the output on two made-up questions.

### 2. Find the search function

Use the function that takes a question and returns ranked passages, before a model writes the answer. If there are several, ask which one real users reach.

Name each source with something that survives rebuilding the index, such as a file path, a page address or a document ID. A random chunk ID does not work.

### 3. Agree on the questions

Write five to ten questions and the source each one should find. Open the document and check that it answers the question. Do not copy the expected source from what the search returns today, because that approves its mistakes. Ask the person to confirm the list.

### 4. Record before and after

```python
# record_search.py
import sys

from memora_checks import record
from my_app import search  # the project's own search function

questions = {
    "What is the refund window?": ["returns-v2"],
    "Where do I download an invoice?": ["billing"],
}

record(sys.argv[1], questions, lambda q: [hit.id for hit in search(q)])
```

`hit.id` is an example. Return a list of source names in rank order, however the project's results hold them, such as `hit["source"]`.

```sh
python record_search.py before.jsonl    # before the change
python record_search.py after.jsonl     # after the change
```

If the change is not made yet, record `before.jsonl` first and leave the change to the person, unless they asked you to make it. If it is already made, record the earlier version from a separate copy, such as `git worktree`.

In Node.js, `import { record } from "memora-checks/ranked"` and `await` it. The [README](https://github.com/danielfullsite/memora-checks/blob/main/README.md#usage) has the full script.

### 5. Compare

Set `--k` to the number of results that reach the model. If the change alters that number, use the larger of the two and let each version return only what it sends to the model.

```sh
memora-checks before.jsonl after.jsonl --k 5
```

```text
recall@5: 1.0 before, 0.5 after (2 questions)
1 worse, 0 better, 0 mixed, 0 lower
  WORSE What is the refund window?: lost returns-v2 (rank 1 -> not returned)
```

| Exit code | Meaning |
| ---: | --- |
| 0 | No question got worse, or no more than `--max-lost` allows |
| 1 | At least one question lost its source |
| 2 | The files cannot be compared |

The options of this comparison are in `memora-checks before.jsonl after.jsonl --help`. The plain `memora-checks --help` describes another mode, for files with one answer per question.

Add `--json` to read the result from a script. The `worse` list has each question and the source it lost.

### 6. Run it on every pull request

`memora-checks init --search module:function` writes draft questions, a baseline and a GitHub Actions workflow. It never replaces a file that exists. It drafts the questions from an evaluation file or from the headings of the documents. If it answers that it could not draft questions, give it yours: repeat `--ask "a question"`, or pass `--questions questions.txt` with one per line. The expected source of each draft is what the search finds first today, so check every one against its document before you remove its `"draft"` line. Details: [Python](https://github.com/danielfullsite/memora-checks/blob/main/python/README.md#set-it-up-in-your-own-repository) and [Node.js](https://github.com/danielfullsite/memora-checks/blob/main/javascript/README.md#set-it-up-in-your-own-project).

To compare both versions of a pull request without keeping a baseline, use the [GitHub Actions](https://github.com/danielfullsite/memora-checks/blob/main/examples/github-actions/README.md) or [GitLab CI](https://github.com/danielfullsite/memora-checks/blob/main/examples/gitlab-ci/README.md) example.

### 7. Leave the project tidy

Keep the recording script and `before.jsonl` in the repository only if the check will run again there, and only if the person agrees. Otherwise delete them. `after.jsonl` never needs to be committed.

### Report what you found

- Name every question that got worse and the source it lost, even when the average went up.
- Say how many questions you used. A few questions can miss a regression: in one [study](https://github.com/danielfullsite/memora-checks/blob/main/lab/02-smoke-tests/README.md), 20 questions picked at random missed all eight losses more than half of the time.
- Do not raise `--max-lost`, remove a question or accept a new baseline to make the check pass. Those are the person's decisions.

## Work on this repository

- `python/memora_checks`: the Python package. `javascript`: the Node.js package. Neither has runtime dependencies.
- Both must produce identical reports. `test_integrity.py` checks it.
- `python/memora_checks/ranked.py` and `examples/ranked/ranked_diff.py` must stay byte-identical.
- Do not change package versions or `release.yml`.

```sh
python -m pip install -e ./python pytest
(cd python && python -m unittest discover -s . -p 'test_*.py')
python test_integrity.py
node --test javascript/test/*.test.mjs
cmp examples/ranked/ranked_diff.py python/memora_checks/ranked.py
```

[CONTRIBUTING.md](https://github.com/danielfullsite/memora-checks/blob/main/CONTRIBUTING.md) has what a pull request needs.
