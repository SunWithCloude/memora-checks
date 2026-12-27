# Test retrieval after changing the embedding model

**Symptom.** You replaced the embedding model (a new provider, a newer version of the same model, a smaller model for cost) and the aggregate numbers look the same or better. Some users report that specific questions now return the wrong document.

**Why the average did not warn you.** A model swap changes the neighbourhood of every vector. Hundreds of questions move: some gain the right document, some lose it. Recall@k and MRR sum both directions into one number, and the gains and losses often cancel. On 3,672 BEIR queries, replacing all-MiniLM-L6-v2 with all-mpnet-base-v2 raised Recall@10 from 0.511 to 0.530. Among the queries whose set of judged hits did not change at all, 527 had their first hit pushed down and 588 had it move up. The counts are in [`research/rank-v5`](../../research/rank-v5/README.md#correction-december-26-2026).

**Correction, December 26, 2026:** this page used to cite 869 questions (385 down, 484 up). That count came from replacing keyword search with embeddings, not from swapping one embedding model for another. The figures above come from a model swap and leave out the ArguAna queries' own text, which most of them retrieve.

**Procedure.**

1. Pick 20 to 200 questions you are allowed to test, each with the stable ID of the document that should come back (`doc-key:revision`). Keep them in the repo.
2. With the old model still in place, save what your search returns for each question, with [`record`](../../python/README.md#compare-two-versions-of-your-retriever) in Python or [Node.js](../../javascript/README.md#see-which-questions-lost-their-source), or with [your own export](../../python/README.md#your-own-result-file). Call the file `before.jsonl`.

   ```python
   from memora_checks import record

   questions = {"What is the refund window?": ["returns:v2"]}
   record("before.jsonl", questions, lambda q: [hit.id for hit in search(q)])  # search is yours
   ```

3. Re-embed with the new model into a separate collection or namespace. Never overwrite the old vectors until step 5 passes.
4. Ask the same questions against the new collection. Save them as `after.jsonl`.
5. Compare. Set `--k` to the number of results that reach your model:

   ```sh
   memora-checks before.jsonl after.jsonl --k 5
   ```

   Exit code 1 names each question that lost its source. Exit code 0 means that none did. Fix the index, the chunking or the question set, and run step 5 again with the same `before.jsonl`.

**What to do with the regressions.** Read them before fixing them. A question that regressed because the new model prefers a semantically closer but wrong document is a retrieval problem. One that regressed because the expected document was superseded is a label problem: update the label in a separate, reviewed change, not as part of the model swap.

**Make it permanent.** Put step 5 in CI or pre-commit with the recipe for [GitHub Actions](../../README.md#continuous-integration) or [pre-commit](../guide.md#make-the-check-part-of-your-next-release). `before.jsonl` changes only when you approve a new one.

**Scope.** This checks which documents are in the top k and in what order. It does not measure the generated answer.
