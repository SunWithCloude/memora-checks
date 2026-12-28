---
name: compare-two-results
description: Compare two saved files of search or RAG results, before and after a change, and name each question that lost its source. Use when the user already has results from two versions, in any language or format, and asks which questions got worse, better or changed.
---

# Compare two result files

1. Look at both files. They need the same questions and, for each one, the sources that were found in rank order. If some questions are only in one file, say which and leave them out. Leave the originals alone.

2. Find the right source of each question: in the files, in the project's labels, or by opening the documents. If nobody knows it, say what changed for that question and do not call it worse.

3. Find how many results reach the model. That number is K. Ask only if neither the project nor the conversation says it.

4. Read both files in full and go question by question. Do not estimate.

   - **Lost:** the right source was in the first K before and is not now.
   - **Fell:** still in the first K, but lower.
   - **Rose:** in the first K in both, and higher now.
   - **Found:** not in the first K before, and in it now.
   - **Already missing:** not in the first K in either one.

   The five groups and the unchanged ones must add up to the number of questions. With more than about thirty questions, offer the user a short script that counts them, using only what their language already includes, for them to run.

5. Lead with the questions that got worse and the source each one lost, and say if the average hid it. If the documents are in the project, open them and suggest a cause, marked as likely.

This compares sources. A different source is not always a worse one, and it says nothing about the wording of an answer. The user decides whether to ship.
