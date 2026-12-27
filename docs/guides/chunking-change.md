# Test retrieval after changing chunking

**Symptom.** You changed chunk size, overlap, or moved from fixed to semantic chunking. Benchmarks you read said it should help. Some questions now retrieve a chunk from the right document that no longer contains the answer, or a chunk from the wrong document.

**Why the average did not warn you.** Chunking changes which text each vector represents, so it changes which questions are answerable at all before retrieval runs. A question that needed a sentence that now sits on a chunk boundary can fail while the rest improve. The average sums both.

**Procedure.** Chunking changes the chunk IDs, so the comparison has to be at the document level:

1. Label each question with the stable ID of the source document (`doc-key:revision`), not a chunk ID.
2. With the current chunking, save the document of each retrieved chunk with [`record`](../../python/README.md#compare-two-versions-of-your-retriever), in order. Return the metadata field that names the document instead of the chunk ID:

   ```python
   record("before.jsonl", questions, lambda q: [hit.metadata["source_id"] for hit in search(q)])
   ```

3. Re-chunk and re-embed into a separate collection.
4. Ask the same questions against the new collection. Save them as `after.jsonl`.
5. Compare. Set `--k` to the number of chunks that reach your model:

   ```sh
   memora-checks before.jsonl after.jsonl --k 5
   ```

   Exit code 1 names each question that lost its document. Add `--format csv` for one row per question, with the rank of the first relevant document before and after.

**Reading the result.** A question that lost its document is a ranking problem: the new chunks changed the similarity landscape. If the document is still there but the answer got worse, the passage may have been cut at a chunk boundary: look at the overlap.

**Scope.** Retrieval only. Whether the retrieved chunk is enough for the model to answer is a separate question, and this check does not answer it.
