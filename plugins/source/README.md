# Memora Checks

**Know which questions a change would break, before you merge.**

You change the chunking, the embedding model, the reranker, a dependency or a document. The average looks the same, but some questions that worked yesterday now miss their source. Memora Checks runs the same questions on both versions of your project and names the ones that broke:

```text
This change would break 2 of 12 questions.
"How long do I have to return a jacket?" found docs/returns.md first and now does not find it.
```

It is for people who build search, RAG or assistants over documents.

## Ask for it

- "Check our search on every pull request."
- "What would this change break?"
- "Compare these two result files. Which questions got worse?"

[[codex]]
## Install

In Codex:

```sh
codex plugin marketplace add danielfullsite/memora-checks
codex plugin add memora-checks@memora
```

[[/codex]]
## What it does

| Skill | Result |
| --- | --- |
| `add-retrieval-check` | Finds your search, writes test questions from your documents and sets up one comment on each pull request |
| `check-this-change` | Compares your branch with its target and names the questions that would lose their source |
| `compare-retrieval-runs` | Compares two result files that you already have, from any language |

The assistant does the part a tool cannot guess: it reads your project to find the search and opens your documents to find the right source for each question. The open source package [memora-checks](https://pypi.org/project/memora-checks/) does the comparison and writes the comment. No model judges the result.

## Network and installs, in one place

[[claude]]
- The plugin is written instructions only: no program, hook, command or MCP server. Claude is told not to run anything, not to install anything and not to commit or push. You run each step.
- It does not install software. It names memora-checks 0.1.19, an open source Apache-2.0 Python package from the same publisher on PyPI. You add it to your own project if you want it. [Run it by hand](https://github.com/danielfullsite/memora-checks/blob/main/docs/guides/run-by-hand.md) has the exact lines.
[[/claude]]
[[codex]]
- The plugin is written instructions only: no program, hook or MCP server.
- With your approval, the assistant installs memora-checks 0.1.19, an open source Apache-2.0 Python package from the same publisher on PyPI, in your project's environment, and runs it there.
[[/codex]]
- memora-checks calls your own search function, which may use the services you already use. Comparing makes no network call. Its optional metrics are switched off in this version and no setting can switch them on.
- Nothing is sent to Memora. There is no account and no key.
- It writes in your project only: a `retrieval-check` folder and, when you set it up on GitHub, two workflows. One runs your code with `contents: read`. The other writes the comment with `pull-requests: write` and never runs the code of a pull request.
- Your questions and source names are in those files and in the comment. In a public repository, anyone can read them.

## Limits

- It checks which sources were found, not the wording of the answer.
- It covers the questions in your list. A short list can miss a loss.
- The setup is for Python projects, and the comment is for GitHub. For other languages, compare two result files.

The [privacy policy](https://github.com/danielfullsite/memora-checks/blob/main/plugins/{{folder}}/PRIVACY.md) has the details. Questions and problems: [open an issue](https://github.com/danielfullsite/memora-checks/issues). Please leave out private questions and documents.

Apache-2.0.
