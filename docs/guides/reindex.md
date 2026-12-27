# Test retrieval after a reindex

**Symptom.** You rebuilt the index, or updated a batch of documents, and a question that used to return the current policy now returns the old version, or a document that was deleted comes back.

**Why this happens.** Reindexing is where stale chunks survive: an interrupted job leaves old vectors next to new ones, a changed document keeps its old chunks under a new ID, a deletion is applied to the source but not to the index. A [LangChain `index()` timeout](../../examples/langchain-reindex-timeout/) is one documented path; there are others in every framework. The average retrieval score barely moves, because most documents did not change.

**Procedure.**

1. Keep a set of questions whose expected answer is a document that changes often (policies, prices, schedules), labelled with `doc-key:revision`.
2. Before the reindex, save what your search returns for each one with [`record`](../../python/README.md#compare-two-versions-of-your-retriever). Call the file `before.jsonl`.
3. Reindex.
4. Save the same questions again as `after.jsonl`.
5. Compare. Set `--k` to the number of results that reach your model:

   ```sh
   memora-checks before.jsonl after.jsonl --k 5
   ```

   Exit code 1 names each question that lost its source. If `returns:v2` is gone and `returns:v1` is in its place in `after.jsonl`, a stale chunk survived.

An old revision can also come back next to the current one, and then no question loses its source. The [stale document check](../../examples/stale-rag/README.md) looks for that.

**Frameworks.** The [LangChain and LlamaIndex notebooks](../guide.md#test-stale-retrieval-after-reindexing-in-langchain-or-llamaindex) and the [Haystack example](../../examples/haystack/) record the retriever without changing it. The [Qdrant and Chroma adapters](../../examples/adapters/) work on the store directly.

**Make it permanent.** Run step 5 as the last step of the reindex job. If it exits 1, keep serving from the previous index.

**Scope.** Which documents are in the top k and in what order. Generated answers are not measured.
