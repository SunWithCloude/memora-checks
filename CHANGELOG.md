# Changelog

What changed in each version of the Python and npm packages, newest first. The [release notes](https://github.com/danielfullsite/memora-checks/releases) have the examples and the longer explanations. Dates are when the package reached PyPI or npm, in UTC.

Changes that can stop a command you already use are marked **Check this**.

## Unreleased

Nothing yet.

## langchain-memora-checks 0.1.1 (2026-12-31)

Its own package on PyPI, with its own number.

- **Python:** `RetrievalRecorder` and `compare_retrievers` take one expected source as plain text. Before, they split it into letters and reported it as never found. Thanks @ironutility1996-stack.

## 0.1.27 (2026-12-31), npm only

The fixes that Python already had since 0.1.17. Python stays at 0.1.26 and the GitHub Action does the same as before.

- **npm:** `memora-checks init` no longer stops when your search refuses to return more results than it has documents, as `hnswlib-node` does. It asks for the most that the search accepts, in `init` and in every later run, so nothing has to be changed when documents are added or removed. When the search fails for another reason, the error is the same as before. `init` now announces up to 80 calls for the default 12 questions, not 70.
- **npm:** a green check is no longer taken for more than it is. The last line of `run` says how many questions are confirmed and how many are drafts, whether something got worse without stopping the change, and when nothing could have stopped it.
- **Check this, npm:** with several runs of each version, a question now counts as worse when its source is found clearly less often, not only when it goes from every run to none. This can stop a command that passed before. The details are in 0.1.18, below: the rule is the same. If both versions have fewer than 5 runs, or each has a single file, no verdict changes.
- **npm:** `init` no longer proposes a formula, such as `cosineSimilarity(query, vectors)`, as your search. A setting such as `TELEMETRY_ENABLED=false` is written in the workflow instead of being listed as a secret.
- **npm:** two new functions turn search results into cases: `elasticsearchToCases`, for Elasticsearch and OpenSearch, thanks @namanraii, and `weaviateToCases`, thanks @trydavidqix.
- **npm:** `memora-checks --version` prints the installed version. Thanks @epangar.

Only in Python and the GitHub Action: the comment on each pull request, questions watched for good, the history, the Radar, trying the install step before writing the workflow, and questions taken from your own tests as confirmed.

## 0.1.26 (2026-12-31)

Python only. The GitHub Action and npm (0.1.17) do the same as before.

- **Python:** `memora-checks init` no longer stops on a project with fewer than ten documents when its search refuses to return more results than it has documents, as BM25S does. It now asks for the most that the search accepts, on that day and in every later run, so nothing has to be changed when documents are added or removed. When the search fails for another reason, the error is the same as before. Projects already set up keep working the same.
- **Python:** `init` now announces up to 80 calls to your search for the default 12 questions, not 70. A project whose search refuses some calls can pass 70.

## 0.1.25 (2026-12-30)

Python only. The GitHub Action and npm (0.1.17) do the same as before.

- **Python:** [`memora-checks init`](python/README.md#set-it-up-in-your-own-repository) now starts by itself in many projects where it used to stop and ask. When no single search is clear, it takes one from the project's own tests, with the documents of that test, and tries it with no network, no keys, no other program and nothing written. A question whose source that test asserts starts confirmed. The others are drafts, and the list says which is which.
- **Check this, Python:** `init` now runs the install step of the workflow in a new environment, without your keys, before it says that it works there. A missing package is named, the workflow is not written and `init` ends with 1. What it could not try says `NOT CHECKED`. When a project makes uv wait some days for each release, it says so instead of writing a workflow that would fail. New options: `--install COMMAND` and `--no-rehearsal`. It uses the dependency file of the part of the repository where the search is.
- **Python:** a math helper is no longer offered as a search, an async twin is no longer a second choice, and a search that takes a list of questions is found. A setting such as `TELEMETRY_ENABLED=false` is no longer listed as a secret.

## 0.1.24 (2026-12-30)

Python and the GitHub Action. npm stays at 0.1.17.

- **Python and the GitHub Action:** [what the check has caught so far](docs/guides/pr-comment.md#what-it-has-caught-so-far). A question that already broke in another pull request says in which one, and the comment says how many losses the project has had and how many came back. `memora-checks history` lists them all with what became of each. With `init --history`, or `history: true` in the Action, the same list is kept in one issue, which changes only when something in it changes. That one needs `issues: write`. It starts with the comments of this version.
- **Python and the GitHub Action:** `memora-checks radar` no longer says "no fault found" for a version that it has not tested. When yours is older or newer than the ones it tested, it says so. What makes a check fail does not change.

## 0.1.23 (2026-12-30)

Python and the GitHub Action. npm stays at 0.1.17.

- **Python and the GitHub Action:** `memora-checks radar` knows 21 more faults, in Chroma, pypdf, Haystack, Trafilatura, Unstructured, Docling, the LlamaIndex Notion reader, LangChain text splitters, MarkItDown, rank-bm25, Qdrant, Cognee and LanceDB. A version alone is not enough: it reads your Python code and answers `CHECK` only when it uses the part that fails, with the options that make it fail. [The list](docs/guides/radar.md#the-faults-it-knows)
- **Check this, GitHub Action:** a pull request that brings one of those faults now fails the radar check, as it already did for LanceDB. `report-only: true` still only tells. On Mondays, the new ones share one issue.

## 0.1.22 (2026-12-29)

Python and the GitHub Action. npm stays at 0.1.17.

- **Python and the GitHub Action:** what broke once can be [watched for good](docs/guides/pr-comment.md#watch-for-good-what-broke-once). Next to each draft that loses its source, the comment has a link that opens GitHub with a small file ready. Commit it and from then on losing that question fails the check, and the comment says in which pull request it broke before. When a pull request fixes what it broke, the same comment remembers it and offers the link again. Nothing is watched, and no check that passed can fail, until somebody adds one of those files.
- **GitHub Action:** it works with nothing else in the repository. Only the watched questions can fail the check.
- **Python:** `memora-checks run --watch` writes those files on your computer for the drafts that got worse.

## 0.1.21 (2026-12-29)

Python and the GitHub Action. npm stays at 0.1.17.

- **Python:** `memora-checks radar` says if a version that your project uses has a fault that the [Memora Radar](https://memora.services/radar) proved, whether it can happen in your project, and the fix. It needs no questions. `--index PATH` looks inside a LanceDB database without changing it. [Guide](docs/guides/radar.md)
- **GitHub Action:** `danielfullsite/memora-checks/radar` runs it on each pull request, and opens one issue when a new fault concerns your project.
- **Check this, Python:** `memora-checks init` runs your search without asking when it is the only one it finds and all its code only reads files. If it could reach the network, a model, a database or another program, or write a file, it still asks first and now says why.
- **Python and the GitHub Action:** a green check is no longer taken for more than it is. The last line of `run`, the page of the run and the comment say how many questions are confirmed and how many are drafts. When something got worse and the check passed, they say that it did not stop it. When nothing could have failed, the title is 🔵 "only watching", not 🟢.
- **Python and the GitHub Action:** the questions your tests already label are also read from CSV files and from Python tests: `pytest.mark.parametrize`, a list of dicts, or a list or dict that a loop takes apart.
- **GitHub Action:** `search` can be left out when there is one search that only reads files.
- **Python:** `init` also works when your documents have a title and no other headings.

## 0.1.20 (2026-12-28)

Python and the GitHub Action. npm stays at 0.1.17.

- **Check this, Python:** `init` uses the questions your own tests already label: it takes them from your JSON or JSON Lines test set with the sources they name, and the ones that should find nothing. They are not drafts, so one that loses its source fails the check. To be told and never stopped: `init --report-only`.
- **Python:** `init` finds a search that is a method of a class by reading which function your test set is run against, whatever its name. When the documents of that test set are in the repository too, it builds the class with them. An argument such as `rules_dir` gets the folder `rules/`.
- **Python:** `init` uses the number of results your search returns by default, instead of 5, and reads large repositories in less than half the time.
- **GitHub Action:** the same, with nothing to add to your workflow. Until you commit the questions, none of them blocks a merge.

## 0.1.19 (2026-12-28)

The version of the GitHub Action. npm stays at 0.1.17.

- **GitHub Action:** the [comment on each pull request](docs/guides/github-action.md) from two short files, with nothing to install. `uses: danielfullsite/memora-checks` drafts the questions with the target branch, asks both versions and writes one comment. It also takes the result files that your own tests write. The Python package does not change. The earlier Action, [Memora release gate](https://github.com/danielfullsite/memora-action), stays as it is.

## 0.1.18 (2026-12-28)

Python only. npm stays at 0.1.17.

- **Python:** one [comment on each pull request](docs/guides/pr-comment.md) that names the questions that would break, before and now. `memora-checks init` sets it up, also for forks. `--no-baseline` compares each pull request with its target branch and keeps no saved results. It says how many questions improved next to how many broke, and does not blame the search when only the tests changed. With your own result files, `--way FIELD` counts once a question that was asked in several ways.
- **Python:** `init --search module:function` finds the function you name in any folder, also under `tests`, `benchmarks` or `examples`, and whatever it is called.
- **Check this, Python:** in a workflow written by the new `init`, a question that lost its source is asked twice more. If it finds the source again, it does not fail the check.
- **Check this, Python:** with several runs of each version, a question now counts as worse when its source is found clearly less often, not only when it goes from every run to none. 6 of 6 runs before and 2 of 6 after used to pass, and now fails the check. This can stop a command that passed before:
  - If both versions have fewer than 5 runs, or each has a single file, no verdict changes.
  - It also stops a few more versions that did not get worse. With 5 runs of real agents compared with themselves, it stopped 2.5% of the comparisons. The old rule stopped none.
  - Drops that so few runs cannot prove are listed as `WEAKER`, with their counts, and do not fail the check. Record more runs of those questions to find out.
  - The first line of the report says the new rule. `--json` adds `weaker`, and each source that moved has `runs`: how many runs found it before and after.
- **Python:** `record` takes an `async def` search function and asks every question in one event loop. In a notebook, where a loop is already running, pass a regular function. Thanks @Djekia.
- **Python:** `retrieval_check(..., common=True)` in pytest compares only the questions both runs share. Thanks @Kartikey22196.
- **Python:** `RetrievalRecorder` and `compare_retrievers` take one expected source as plain text. Before, they split it into letters and reported it as never found. Thanks @ironutility1996-stack.
- **Python:** `init` treats the Windows `NUL` device as "nobody is there to answer". Thanks @chaster987.
- **Python, the [single file to copy](docs/guides/copy-one-file.md):** `--version` prints which version your copy is. Thanks @Djekia.
- **In the repository:** a [GitLab CI example](examples/gitlab-ci/README.md), thanks @Vivekbhamboo7. A [page to try one question](https://danielfullsite.github.io/memora-checks/try/#en) in your browser. The comparison as [one Python file to copy](docs/guides/copy-one-file.md).

## 0.1.17 (2026-12-27)

- **Python:** `--format markdown` prints a summary and a table for a pull request, as npm already did. Thanks @shi1720.
- **npm:** `--baseline-from-git` compares a results file with itself at another commit, as Python already did. Thanks @dmulizhihui.
- **npm:** `record` takes one expected source as plain text. Before, it split it into letters. Thanks @Kartikey22196.
- **Python and npm:** `seed` reads CSV files separated by semicolons. Thanks @CyberKun.
- **Check this, Python:** the Elasticsearch and OpenSearch adapter raises `ValueError` when a search timed out or failed on some shards. Run that search again. Thanks @Kartikey22196.
- **Check this, npm:** `record` refuses results that are not IDs, such as whole objects. Return the ID of each result.

## 0.1.16 (2026-12-26)

- **Python:** a [pre-commit hook](docs/guide.md#make-the-check-part-of-your-next-release) that stops a commit when a question loses its source. Thanks @aaqilmohamedkt.
- **Python:** `--baseline-from-git` compares a results file with itself at another commit. Thanks @aaqilmohamedkt.
- **Python:** an adapter for Elasticsearch and OpenSearch. Thanks @Kartikey22196.
- **npm:** no changes. It keeps the same number as Python.

## 0.1.15 (2026-12-26)

- **Python:** the LlamaIndex adapter takes `source_key` to compare documents by a metadata value. Thanks @senarais.
- **npm:** `--against` with `--format html` writes the HTML page. Before, it wrote plain text into that file. Thanks @jayantkjais.
- **Check this, Python:** `record` keeps an expected source given as plain text whole. Before, it split it into letters, so record that baseline again. A search that returns a dict or a single text now raises `ValueError`: return a list of IDs. Thanks @Thisismeyassine.

## 0.1.14 (2026-12-26)

- **Python and npm:** when two runs hold different questions, the message counts what is missing on each side and points to `--common`. Thanks @moaedsamer.
- **Python:** files with a byte order mark or unusual line separators load. Thanks @Song-d-s.
- **Python:** the pytest fixture `retrieval_check` accepts two folders with several runs each. Thanks @Omolola1607.
- **npm:** `--format markdown`. Thanks @AyushPaul26.
- **npm:** `--output` is no longer ignored with `--against`. Thanks @DankOMaster.
- **npm:** `pineconeToCases` and `llamaindexToCases`, thanks @ShahadatTest, and `pgvectorToCases`, thanks @trydavidqix.

## 0.1.13 (2026-12-26)

- **Python and npm:** the HTML report shows where a source moved when it dropped below your top k. Before, it said "not returned". Counts and exit codes were right and did not change.
- **npm:** `--format html`, `seed`, `qdrantToCases` and `chromaToCases`, thanks @ShahadatTest, and `--against`, thanks @Nsharma335.

Both packages share one version number from here on. There is no 0.1.12 on npm.

## 0.1.12 (2026-12-26), Python only

- `memora-checks seed` picks the questions worth checking from a query log. It does not detect names, so read the file first.
- `--format html`, `csv` and `text`, with `--output`. CSV by Shi Wang.
- `--against` compares several candidates with one baseline.
- Two pytest fixtures, `retrieval_check` and `retrieval_compare`.
- Adapters for Qdrant (Ranjan R), Chroma (Faiz), Pinecone, Weaviate and pgvector (Shahadat) and LlamaIndex (Abisena Rais). Stable question labels by Ankit Porwal.

## langchain-memora-checks 0.1.0 (2026-12-26)

- First version of the [LangChain package](integrations/langchain/README.md): record what a retriever or a chain returns, then compare.

## 0.1.11 (2026-12-26), npm only

- `npx memora-checks init` and `run` for TypeScript and JavaScript projects.

## 0.1.10 (2026-12-25), Python only

- `memora-checks init` sets up draft questions, a saved run and a GitHub Actions workflow in your project. `memora-checks run` asks the questions again.
- `--common` compares the questions both files hold and lists the rest.

## 0.1.9 (2026-12-24)

- `--fields` reads your own JSON or JSON Lines field names. `--same` refuses to compare runs that used different data or settings.
- Two folders in place of two files compare several runs of each version.
- `--report-only` and `--github-summary`.

## 0.1.8 (2026-12-24)

- **npm:** the command names each question that lost its source, as Python already did.
- **Check this, npm:** numeric IDs above 2^53 are rejected, because JavaScript rounds them. Write them as text.
- **Python:** no changes. It keeps the same number as npm.

## 0.1.7 (2026-12-23)

- Fixed a false alarm when the first k places held only empty results.

## 0.1.6 (2026-12-23)

- **Python:** the command names each question that lost its source between two runs.
- **Python:** record what a LangChain retriever returns.

## 0.1.5 (2026-12-20)

- Code for optional usage metrics, switched off in the package. It sends nothing. See [CLI privacy](python/README.md#cli-privacy--privacidad-del-cli).

## 0.1.4 (2026-12-20)

- Exact integrity checks for a set of results, the same in Python and Node.js. See [Integrity](INTEGRITY.md).
- Corrected the package pages on PyPI and npm.

## 0.1.3 (2026-12-16)

- First version on PyPI and npm.
