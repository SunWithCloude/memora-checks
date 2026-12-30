# A comment on each pull request

Someone changes the search, the chunking or the embedding model. One comment appears on the pull request, where the whole team sees it:

> ### 🔴 Memora: 8 of 300 search tests got worse, 12 improved
> 270 still find their source. 12 now find a source they were missing. 10 were already missing their source and still are.
>
> **How many US presidents are alumni of the school?**<br>
> Before: `Harvard_University#1350` came 2nd<br>
> Now: `Harvard_University#1350` fell to 8th, and only the first 5 are used. First comes `Teacher#326`

That is the comment for [this LanceDB upgrade](../../examples/lancedb-upgrade/README.md), where the average went up. There is one comment per pull request, and each push updates it. When nothing gets worse or better there is no comment, only the green check. Its page says how many questions were asked. No model reads anything, so it costs no tokens beyond the searches your own code makes.

## Set it up

Prefer not to install anything? [The GitHub Action](github-action.md) does the same from two short files. This is the way with more control:

```sh
pip install memora-checks
memora-checks init
```

If your project has a single search and all its code only reads files, `init` goes on by itself. If the search could cost money or change something, it says why, runs nothing and gives you the command that says yes.

Read the draft questions, commit the files and merge them. The next pull request gets the first comment. For Python projects on GitHub.

| Option of `init` | What it does |
| --- | --- |
| `--no-baseline` | Keeps no saved results. Each pull request also runs its target branch, and the two are compared. The best choice when the index is built from files in the repository. |
| `--report-only` | Only tells. A question that breaks never fails the check. |
| `--tests PATH` | Names a file or folder of yours that only the tests use, such as the documents of a benchmark. Repeat it for each one. |
| `--numbers` | Writes Q1 and S1 instead of questions and sources. |
| `--lang es` | Writes the comment in Spanish. |
| `--history` | Also keeps [one issue with everything the check has caught](#what-it-has-caught-so-far) and what became of it. |
| `--no-comment` | Leaves the result in the job summary only. |

Already have a workflow from an older version? Delete `.github/workflows/retrieval-check.yml` and run `memora-checks init` again. Your questions stay.

## What each color means

- 🔴 A question lost its source because of the change. The title also says how many improved.
- 🟠 A question lost its source and there is a reason to let it pass: many more improved, or the pull request accepts it by saving the new results, taking the question out or changing what it expects.
- 🟢 None of the questions that were checked got worse. It says nothing about questions that are not in your list.
- 🔵 Only watching. None got worse, and nothing here could have failed the check: every question is still a draft, or you asked only to be told.
- 🟡 The search is not to blame, or nobody can tell: the tests changed, or a question gives a different result when it is asked twice more.
- ⚪ Not checked. The app did not install, the check stopped or the index was empty. This is not a pass.

Every comment says how many questions are confirmed, how many are drafts and how many of each got worse. When a loss passes, the title says **"and this check did not stop it"**. The confirmed ones come first.

A question that already failed before the change is counted apart. The comment shows the first 3 losses with their before and now, and the next 10 in one line each. The page of the run names the rest.

## What blocks the merge

| What happened | The check |
| --- | --- |
| A question that you confirmed lost its source | Fails |
| The same, and at least 10 confirmed questions improved for each one lost | Passes and tells you, unless you keep saved results or add `--strict` |
| Only draft questions lost their source, or you use `--report-only` | Passes and tells you |
| The pull request accepts the loss | Passes and tells you |
| Only the tests changed | Passes. With saved results, save the new ones in the same pull request |
| The code and the tests changed, and it can't tell which one did it | Fails |

GitHub shows a check that only watches as a green check in the list of the pull request, like any other that passes. The comment, the page of the run and the last line of `memora-checks run` are where it says that it only watched.

A check that fails stops the merge only if your repository requires it: in **Settings > Rules > Rulesets**, turn on **Require status checks to pass** and add `retrieval`.

With saved results, a loss that passes would look like the fault of the next pull request. That is why it asks you to save them with `memora-checks run --accept`. With `--no-baseline` there is nothing to save.

## Watch for good what broke once

A question that nobody confirmed breaks, the comment names it, somebody fixes it, and three weeks later another change breaks it again. To make the second time different, the comment asks one thing next to each loss:

> **Can I return a sale item?** · draft<br>
> Before: `returns.md` came 1st<br>
> Now: nothing is found<br>
> Should it always find `returns.md`? **Watch it for good**

The link opens GitHub's page for a new file with everything written. Press **Commit changes**, and that question fails the check whenever a change makes it lose its source. The next time, the comment also says when it broke before:

> **Can I return a sale item?** · broke before, in pull request 12

- **If the pull request fixes it,** the same comment remembers which questions broke in it and offers to watch them. It also offers the ones that the pull request finds for the first time, unless you keep saved results.
- **Nothing is watched by itself.** Until somebody commits that file, a draft only tells. The link does not appear with `--report-only` or `--numbers`.
- **Each one is a small file** in `retrieval-check/watched/`, with the question and the source. It stays the same when your documents, your drafts or their titles change. If the source moves or gets another name, change it in that file. To stop, delete the file. The comment of that pull request tells both.
- **On your computer,** `memora-checks run --watch` writes the same files for the drafts that got worse. It needs saved results.
- **Without a `retrieval-check` folder,** as with the two files of the [GitHub Action](github-action.md), it works too. The watched questions can fail the check and the rest only tell.
- **From a fork,** the link adds the file to the branch that the pull request goes to.

The files live in your repository. Memora receives nothing.

## What it has caught so far

A comment stays on its pull request, and people forget it there. The history adds them up for the whole project: which questions lost their source, in which pull request, and whether they came back.

> A question lost its source in a pull request **5 times** since 2027-01-03.
>
> - 2 came back in the same pull request
> - 1 was merged anyway and is still missing
> - 2 were in pull requests that were closed without merging
>
> | Question | Should find | What happened | Watched for good |
> | --- | --- | --- | --- |
> | Do you ship to Canada? | `shipping.md` | #2 came back in the same pull request<br>#6 merged anyway, **still missing** | |

- **In the comment,** with nothing to set up. A question that already broke in another pull request says in which one, and one line says how many losses the project has had and how many came back. It appears only in a comment that had something to say.
- **In one issue,** if you ask for it: `memora-checks init --history`, or add `--history` to the command in `memora-comment.yml` and `issues: write` to its permissions. The issue is opened the first time that something is lost, and changed only when something in it changes. It adds no comments. Close it and it stops.
- **On your computer,** `memora-checks history` prints the same for the repository of the folder you are in, also without the issue. For a private one: `GITHUB_TOKEN=$(gh auth token) memora-checks history`.

It is read from a hidden line at the end of each of these comments, so there is no other place where it is kept, and Memora receives nothing. What that means:

- **It counts what the check saw,** not what your users would have noticed. A pull request that breaks a question and puts it back counts as one loss that came back, whoever noticed it.
- **It starts with this version.** Comments that an older version wrote have no hidden line.
- **It is updated when a check runs.** After a merge, the page says so with the next pull request.
- **With saved results and without the issue,** it can't tell when something that was merged broken came back, and says that it doesn't know.
- **It reads the last 3,000 comments** of the repository and names up to 40 questions for each pull request.
- **With `--numbers`** there is no history, because it would name the questions.

## Your own tests

`init` and the GitHub Action take up to 100 questions that your tests already label. Those are confirmed: you wrote them. They read:

- JSON, JSON Lines and CSV files with a question and the source it should find, such as `question` and `expected_source`
- Python tests: the cases of `pytest.mark.parametrize`, a list of dicts, or a list or dict that a loop takes apart into names such as `query, expected`

They need at least 3 questions, and your search has to find the expected source of half of the first 8. Otherwise the names mean something else, and it drafts questions from your documents. Questions written one by one in an `assert`, or in YAML, are not read yet.

## When the tests change too

A harder question, or a new document in the benchmark, can make a question lose its source while the search is the same. The comment tells the two apart:

- **A question that is taken out or expects another source** is still asked as it was. If the change broke it, the comment says so.
- **`--no-baseline`** asks both versions with the tests of the pull request, so only the code differs. Name the files outside `retrieval-check/` with `--tests`.
- **With saved results**, a pull request that changes only the tests is never blamed on the search. One that changes both is reported as unknown.

## Permissions and forks

There are two workflows, so that code from a pull request never runs with permission to write.

| File | Runs the pull request's code | Permissions |
| --- | --- | --- |
| `retrieval-check.yml` | Yes | `contents: read` |
| `memora-comment.yml` | No | `actions: read`, `pull-requests: write`, and `issues: write` only with `--history` |

The second one runs from your default branch when the first one ends, also for pull requests from forks. It reads one small file, refuses it if any field is not what it expects, and shows its text without links, mentions or images. It asks GitHub which pull request the result belongs to, and names the commit that was measured. It does not use `pull_request_target`.

In a public repository, GitHub may hold the check of a new contributor's pull request until a maintainer presses **Approve workflows to run** on it. Until then there is no comment. Read the change first, because the check runs its code, with read permission only. The setting is in **Settings > Actions > General**.

A pull request can change its own check, as it can change any test. When one touches the questions or these workflows, the comment says so.

Everyone who can read the repository can read the comment, and GitHub mails it to the people who follow the pull request. Use invented questions in a public repository, or `--numbers`. Memora receives nothing.

## With results you already have

If your own tests already write a file for each version, skip `init`:

```sh
memora-checks comment --save "$RUNNER_TEMP/memora-comment.json" before.jsonl after.jsonl --k 5
```

If the tests changed between the two versions, also run the new code with the old tests and add that file with `--control`. Without it, the comment says that it can't tell what caused the loss.

If your files ask each question in several ways, such as keyword, vector and hybrid, name that field with `--way mode`. Then the same `id` may come once for each way, and a question that breaks in three of them counts as one. The comment says in how many.

Upload that file as the artifact `memora-comment` from a workflow named `Retrieval check`, and copy [memora-comment.yml](../../examples/github-actions/memora-comment.yml). For tests that say only pass or fail, such as an agent's answers, use `--fields id=name,hit=passed`.

For a comment on every pull request, also when nothing changes, add `--always` to the command in `memora-comment.yml`. To see a comment without publishing it:

```sh
memora-checks comment memora-comment.json --preview
```

## Take it out

Delete `memora-comment.yml` to stop the comments, and `retrieval-check.yml` with the `retrieval-check` folder to stop the check. Nothing else was added to your project. The comments stay, and so does the issue of the history if you asked for one.
