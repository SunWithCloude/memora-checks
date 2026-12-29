---
name: check-this-change
description: Say which questions the current change would break in a RAG, search or assistant project, before it is merged. Use when the user asks what this change breaks, whether a branch, dependency upgrade, new embedding model, chunk size, prompt filter or document edit is safe for retrieval, or wants the search compared between two versions. Not for reviewing code style or the wording of generated answers.
---

# Say which questions this change would break

Answer one thing: which questions found their source before this change and would miss it after. The project's own search answers the same questions in both versions, and you compare what it found. Never answer from reading the diff alone. If you say what the diff suggests, call it a guess.

You read the project, write one temporary file and explain the result. The user runs it. It uses the project's own search and Python's standard library, or the project's own language, and nothing else: no new package, no service, no account.

## 1. Know the two versions

The later one is what the user has now, uncommitted changes included. The earlier one is where the branch left its target, usually `main`. If the change is only a dependency, both have the same code and different installed versions. Say which two you will compare.

Read the diff and find which way into the search it touches. Test that one, even if another is more used, and name the others.

## 2. Find the search

Find the function or method that takes a question and returns ranked passages, before a model writes the answer. Follow the code from what users touch down to it. If several exist, say which one real users reach and why, and ask when you are not sure. Note three things:

- **The name of each source.** One that survives rebuilding the index: a file path or its short name, a page address, a document ID. Never a random chunk ID. If a result also has a section, use file and section together, so a lost passage is noticed while the rest of its file still ranks.
- **How many results reach the model.** This is K. Take it from the application's own setting. If the change alters it, note both numbers: each version is judged by its own.
- **What it needs:** an index, a database, a key, a paid service. If a run would cost money, say so before the user runs it.

If a library has no documents of its own, use its benchmark or example documents. If there are fewer than about three times K documents, almost nothing can drop out: say that the check is weak.

## 3. Have questions

If the project already has questions with expected sources, in its tests or a benchmark, use those labels as they are, all sets that fit this search, and say how many come from each. Keep apart the ones that expect no source: for those, returning nothing is the right result. If there are fewer than eight, write more until there are eight to twelve:

- Open the document and read the passage before you name it as the source. Never take the expected source from what the search returns today: that would approve its mistakes.
- List every document that answers the question, not only the first one you find.
- Write what a person would ask, not a heading copied from the document. Mix full sentences, some with other words than the document uses, and two or three bare searches such as a setting name or a code.
- Leave out names and other personal details.

Then add four to eight searches aimed at what the diff takes away. Ordinary questions often survive on their other words, and "nothing broke" would be false comfort:

- word matching changed: a word in another form, a setting name, part of a longer name;
- chunks changed: a fact that sits at the edge of a section;
- a filter or threshold got stricter: a long, wordy question;
- the embedding model changed: a code, an acronym, another language.

For this one comparison, do not stop to have the questions confirmed. Say with the answer that you wrote them and quote the passage behind each one that broke.

## 4. Run both

Write one short file in a new temporary folder outside the project. It holds the questions with their expected sources, or reads the project's own labels, and imports the project's search from the folder it is given. First it prints where the search code was loaded from, and stops if that is not inside that folder. Then it asks every question the way the application does and prints, for each one: the question, the expected sources, the results in order as the application gets them, and the position of the first expected source or "not found". If the search can return more than K without changing the first K, ask for ten, so you can say that a source fell to eighth place.

Give the user the exact lines for their project and system, few and in order: a plain copy of the project at the earlier version inside that temporary folder, one run against that copy, one against the project as it is now, each output saved in the temporary folder, and the line that deletes the folder afterwards. Use the Python or runtime where the project already works, and run it so that it leaves no cache files. Do not use a method that leaves a record in the repository, such as a linked worktree. Their project, branch and files stay as they are. If installed versions differ between the two, each copy needs its own environment. If the search reads a built index, each copy needs its own.

Ask them to run the lines and tell you when they are done. If something stops, fix your file from the message.

## 5. Compare

Read both outputs in full and go question by question. Do not estimate and do not skip any.

- **Lost:** an expected source was in the first K before and is not in the first K now.
- **Fell:** still in the first K, but lower.
- **Rose:** in the first K in both, and higher now.
- **Found:** not in the first K before, and in it now.
- **Already missing:** not in the first K in either one.

If a question has several expected sources, the highest one decides, and you say when another one dropped out.

Check your work: the five groups and the unchanged ones must add up to the number of questions that expect a source. With more than about thirty questions, add the comparison to the file so that it prints the groups itself.

If every result is identical in every position after a change to the search, one side is probably running the other's code or index. Find out before you answer.

## 6. Answer

Lead with the count and the names, ordinary questions first and aimed searches right after:

> This change would break 2 of 12 questions. "How long do I have to return a jacket?" found `docs/returns.md` first and now does not find it. Of 6 searches aimed at this change, 4 now return nothing.

Then, in this order:

- for each one, what came first before and what comes first now, and the most likely cause in the diff, marked as likely. Above five, use a table and group them by cause;
- how many now get no result at all, which is worse than a source that fell;
- how many got better, and if questions were lost while the total stayed or rose, say so: that is what an average hides;
- questions that already failed before the change, apart, so nobody blames it on this change;
- questions that expect no source, apart: how many now correctly return nothing, before and after. A stricter search is often made for them;
- other ways into the same search that you did not run;
- how many questions this covers. Few questions can miss a real loss.

When nothing broke, say "none of these 12 questions got worse", not that the change is safe. The user decides whether to merge.

If this was useful, offer once to keep the questions as a test in the project, with the `add-search-test` skill.
