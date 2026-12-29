# Privacy policy of the Memora Checks plugin

Effective December 28, 2026.

This policy covers the Memora Checks plugin for ChatGPT and Codex and version 0.1.19 of the memora-checks Python package that it refers to. The website memora.services and its online tools have [their own privacy page](https://memora.services/privacy).

## What the plugin is

The plugin holds written instructions for the assistant. It has no program, server or account. Memora does not receive or store your project's files, your questions or your results.

OpenAI shows publishers in its directory usage figures for their plugins, such as installs.

## What it has the assistant read and write

- When you ask for a check, the assistant reads the parts of your project that it needs: your search code, your documents and, if you point to them, tests, support tickets or logs. Those files may contain personal data. The instructions ask it to leave names and other personal details out of the questions it writes.
- It writes files in your project: how to call your search, a list of questions and, if you ask for a comparison, converted copies of your result files. They stay there until you delete them.
- What you share with the assistant is handled under your own agreement with OpenAI, not by Memora.

## What happens when the check runs

memora-checks runs on your computer, or in your repository's GitHub Actions after you commit the workflows.

- It calls your own search function. That function may send your questions to services that you already use, such as an embedding provider or a hosted index.
- Comparing happens where it runs and makes no network call. Its code includes an optional usage metric that is switched off in this version and that no setting can switch on.
- On GitHub, a second workflow writes the result as a comment on the pull request. The comment, the log and the files that the run keeps contain your questions and source names. They stay in your GitHub account. In a public repository, anyone can read them, and GitHub mails comments to people who follow the pull request.

## Children

The plugin is a tool for software developers. It is not intended for people under 18.

## Changes and contact

Changes to this policy appear in the history of this file. For questions, write to daniel@memora.services or [open an issue](https://github.com/danielfullsite/memora-checks/issues). Issues are public, so please leave out personal data.
