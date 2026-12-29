# Radar: known faults in the versions you use

An upgrade can make your search lose documents without any error. The [Memora Radar](https://memora.services/radar) tests new versions of search libraries and keeps the faults that it can prove. This command says if one of them concerns your project.

No test questions, no account, no key. Run it in your project's folder:

```sh
uvx memora-checks radar
```

Without uv: `pip install memora-checks`, then `memora-checks radar`.

```text
Memora Radar: faults proved up to 2026-12-28. https://memora.services/radar

lancedb 0.42.1 (uv.lock): tested

CHECK  A text index made before LanceDB 0.38.0 stops finding some words
  Why           This project moved from 0.37.1 to 0.42.1 (2026-09-08, 76a4501). I did not see
                app/store.py:178 make the index again after an upgrade.
  What happens  Searches for words such as "university", "international", "organization" or "emergency" find
                nothing in that index, with no error. (...)
  Fix           Make the text index again once, with the same options as before:
                table.create_fts_index("text", replace=True). optimize() does not fix it.
```

## What each answer means

A version alone does not prove that you are affected, so the answer is one of these:

| Answer | Meaning |
| --- | --- |
| `AFFECTED` | It searched your own database and rows were missing. Only `--index` can say this |
| `CHECK` | You use the version, your code makes the kind of index it breaks, and that index can be older than the upgrade |
| `RUN ONCE` | The same, but your code makes the index again each time it runs. Once it has run after the upgrade, it is solved |
| `SMALL` | It happens to you, and in our tests it changed few results. It never fails a check |
| `NOT AFFECTED` | With the reason, such as an option you turned off |
| `CAN'T TELL` | With the reason, such as a language the Radar has not tested |

The exit code is 1 when something is affected or needs a check, 0 when not, and 2 when it could not run.

## Be sure: look inside your database

```sh
uv run --with memora-checks memora-checks radar --index ./data/lancedb
```

It opens the database with your version of LanceDB, takes words that your rows have, searches for them and counts the rows that come back. It changes nothing.

```text
AFFECTED  docs.text
  'university' is in 61 rows, and a search for it finds 0
```

## Keep it in your project

Add one file. It works for Python, JavaScript and TypeScript projects.

```yaml
# .github/workflows/memora-radar.yml
name: Memora Radar
on:
  pull_request:
  schedule:
    - cron: "23 9 * * 1"
  workflow_dispatch:
permissions:
  contents: read
  issues: write
jobs:
  radar:
    runs-on: ubuntu-latest
    steps:
      - uses: danielfullsite/memora-checks/radar@v0.1.22
```

- **On each pull request,** the check fails only when that change brings a proved fault that needs a step from you, such as an upgrade that Dependabot proposes. After you merge it, the next pull requests are green again. To be told and never stopped, add `with: report-only: true`.
- **Every Monday,** it downloads the current list of faults from `memora.services/radar.json`. When a new one concerns your project, it opens one issue. Close the issue when you are done and it will not come back.

It never installs your project or runs its code. It sends nothing about your project: it only downloads the list, and if that fails it uses the one that came with the version you pinned. Without `issues: write`, the Monday run fails when there is something to check. GitHub pauses scheduled workflows in public repositories after 60 days without activity.

## How often it is right

On December 28, 2026 it read 320 public projects that mention LanceDB. It said `CHECK` in 25, and reading their code confirmed 21. The other 4 make the index again by themselves. 20 of the 25 have the upgrade in their history: run on that same change, the check fails in all 20.

## Limits

- The list is short: two faults, both in LanceDB, from 82 releases of LangChain, Qdrant, LanceDB, LlamaIndex and Milvus between June 28 and December 28, 2026. For those libraries it also says if your version was tested. For any other library it says nothing.
- It reads your code without running it. An index made by another package, in another repository or by hand can escape it.
- LanceDB in Rust is not covered. Java neither.
- "No fault found" means that our questions lost no source in our tests. To know about your own questions, [compare your search before and after](README.md).
- The command connects to nothing unless you ask for the list of today: `memora-checks radar --latest`. That downloads one public file and sends nothing about your project.
