# Memora Checks

**Know which questions a change would break, before you merge.**

You change the chunking, the embedding model, the reranker, a dependency or a document. The average looks the same, but some questions that worked yesterday now miss their source. With this plugin, Claude has your project's own search answer the same questions before and after the change, and names the ones that broke:

```text
This change would break 2 of 12 questions.
"How long do I have to return a jacket?" found docs/returns.md first and now does not find it.
```

It is for people who build search, RAG or assistants over documents.

## Ask for it

- "What would this change break in our search?"
- "Keep these questions as a test in this project."
- "Compare these two result files. Which questions got worse?"

## What it does

| Skill | Result |
| --- | --- |
| `check-this-change` | Finds your search, writes questions from your documents, compares two versions and names the questions that would lose their source |
| `add-search-test` | Keeps the questions as a test in your own test suite, so a change that breaks one fails and names it |
| `compare-two-results` | Compares two result files that you already have, from any language |

## What it needs and what it leaves

- It is written instructions only: no program, hook or server. It needs no other package, plugin, account or key.
- Claude reads your project and writes the files. You run them, on your own computer.
- For a comparison, Claude writes one file in a temporary folder outside your project, and tells you how to delete it. Your branch and your files stay as they are.
- For a test, Claude writes a list of questions and a test in your project, next to your other tests. You decide whether to commit them. In a public repository, anyone can read them.
- Nothing is sent to Memora. Your own search may call the services it already uses, and Claude tells you first if a run would cost money.

## Limits

- It checks which sources were found, not the wording of the answer.
- It covers the questions in the list. A short list can miss a loss.
- Claude writes the first questions. Read them before you trust them.

The [privacy policy](https://github.com/danielfullsite/memora-checks/blob/main/plugins/memora-checks/PRIVACY.md) has the details. Questions and problems: [open an issue](https://github.com/danielfullsite/memora-checks/issues). Please leave out private questions and documents.

Apache-2.0.
