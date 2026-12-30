# The GitHub Action

Someone changes the search, the chunking or the embedding model. One comment on the pull request names the questions that lost their source, with what the search found before and what it finds now. When nothing gets worse or better, there is no comment, only the green check. No account, no API key, and Memora receives nothing.

You can add it from the GitHub website, without installing anything on your computer. It is for Python projects.

## Add two files

Change `my_app.search:search` to your own search function, written as `module:function`. It has to take a question and return the results, before a model writes the answer. You can leave out `with:` and `search:` when your project has a single search that only reads files. If it can't tell, or the search could cost money, the check stops and says what to write.

```yaml
# .github/workflows/retrieval-check.yml
name: Retrieval check
on: pull_request
permissions:
  contents: read
jobs:
  retrieval:
    runs-on: ubuntu-latest
    steps:
      - uses: danielfullsite/memora-checks@v0.1.23
        with:
          search: my_app.search:search
```

```yaml
# .github/workflows/memora-comment.yml
name: Memora comment
on:
  workflow_run:
    workflows: [Retrieval check]
    types: [completed]
permissions:
  actions: read
  pull-requests: write
jobs:
  comment:
    if: github.event.workflow_run.event == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: danielfullsite/memora-checks@v0.1.23
```

The pull request that adds them already runs the check. The comments start with the next one, once both files are on your default branch.

There are two files so that the code of a pull request never runs with permission to write. The first one runs it and can only read. The second one writes the comment and never downloads that code, which is why it works for forks too. [More about permissions](pr-comment.md#permissions-and-forks)

## What it does

1. Installs your app twice, once from the target branch and once with the change. It reads `uv.lock`, `poetry.lock`, `requirements.txt` or `pyproject.toml`.
2. Takes the questions that [your own tests already label](pr-comment.md#your-own-tests), or drafts up to 12 from the headings of your Markdown documents, using the target branch.
3. Asks both versions the same questions and compares the sources they find.

Until you add the questions to your repository it only watches: a question that breaks is told, the check stays green, and the comment says that it did not stop it. Next to each one, [a link watches it for good](pr-comment.md#watch-for-good-what-broke-once): press **Commit changes** on the page it opens, and from then on losing that question fails the check. The page of the run has the files, ready to copy into a `retrieval-check` folder. Once they are there, corrected and without their `draft` lines, a question that loses its source fails the check.

## When it can't find or run your search

Many apps need more than one line: a client, a key, an index. Set those up on your computer, where each try takes seconds:

```sh
pip install memora-checks
memora-checks init
```

It writes the `retrieval-check` folder and the two workflows. Commit them and you are done, with no need for this action. If you prefer the short files above, use `memora-checks init --no-comment`, replace the workflow it writes with those two, and leave `search` out: the action uses the folder.

## With results you already have

If your own tests write a file with what each version found, give both files and nothing of yours is run:

```yaml
      - uses: danielfullsite/memora-checks@v0.1.23
        with:
          before: before.jsonl
          after: after.jsonl
          k: 5
```

Each line is one question: `{"id": "refund window", "relevant": ["returns.md"], "retrieved": ["returns.md", "billing.md"]}`. The second workflow stays the same, and its `workflows:` line has to name the workflow where you put this step.

## Options

| Option | What it is for |
| --- | --- |
| `search` | Your search function, as `module:function` |
| `ask` | Questions that people ask your app, one per line, instead of the ones from your tests or your headings |
| `install` | The commands that install your app, if the ones above are not right |
| `build` | The command that builds your index, such as `python ingest.py` |
| `k` | How many results reach your model. The default is 5 |
| `before`, `after` | Your own result files |
| `tests` | Files or folders that only your tests use, one per line |
| `report-only` | `true` to only tell, and never fail the check |
| `numbers` | `true` to write Q1 and S1 in the comment instead of questions and sources |
| `history` | `true` to keep [one issue with everything the check has caught](pr-comment.md#what-it-has-caught-so-far). It goes in the second file, which then also needs `issues: write` |
| `lang` | `es` for a comment in Spanish. It goes in the second file |
| `working-directory` | The folder of your app, if it is not the root |

Put `tests` in both files, if you use it. To choose a Python version, add `actions/setup-python` before this step. If your job already has an `actions/checkout` step, the action uses that copy.

## Before you rely on it

- **An index outside your repository.** If both versions read the same hosted index, a change to the index will not look different. Without a `retrieval-check` folder, the check stops when it sees a key that your search uses, instead of saying that all is well.
- **Paid models.** The drafts can call your search more than 70 times on each run, or up to 500 when your tests already label 100 questions. With a committed folder it is about once per question and version.
- **What it looks at.** Which source the search finds, not whether the answer is right.
- **Privacy.** Everyone who can read the repository can read the comment and the page of the run. `numbers: true` keeps the names out of the comment and of the mail that GitHub sends about it, not out of that page.
- **Pin it.** `@v0.1.23` is a fixed version. For more certainty, use the full commit of the [release](https://github.com/danielfullsite/memora-checks/releases) instead.

## Take it out

Delete the two files. Nothing else was added to your project.
