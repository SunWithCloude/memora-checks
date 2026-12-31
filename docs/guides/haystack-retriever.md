# Test a Haystack retriever after changing the documents

You rewrote an article, restructured your documents, or swapped the retriever behind a Haystack pipeline. This tells you which questions stopped finding their source. It runs both versions over the same questions and compares what each one returned. It runs on your machine and needs no account and no model.

```sh
pip install haystack-ai memora-checks
```

Written against `haystack-ai` 3.6.0 and `memora-checks` 0.1.17, Python 3.13.

## With your own pipeline

A Haystack pipeline puts the retrieved documents here:

```python
hits = pipeline.run({"retriever": {"query": question}})["retriever"]["documents"]
```

Freeze your questions with the document that answers each. Pick an ID that survives edits: `doc.meta["source"]`, not `doc.id`. Haystack derives `doc.id` from the document's content, so when you rewrite a paragraph the id changes with it - a question pinned to the old `doc.id` breaks even though the same page still answers it.

## A complete example you can run now

No model and no API key: `InMemoryDocumentStore` with `InMemoryBM25Retriever` is pure BM25. Two document sets stand in for "before" and "after": the candidate rewrites the returns article the way a well-meaning editor does, dropping the words customers actually use. `ranked.record()` writes one run per version, and the CLI compares them question by question. The paired-check form of the same experiment lives in [the Haystack example](../../examples/haystack/retrieval_regression.py).

```python
import os

os.environ.setdefault("HAYSTACK_TELEMETRY_ENABLED", "False")  # Haystack reports usage unless this is set first

from haystack import Document, Pipeline
from haystack.components.retrievers.in_memory import InMemoryBM25Retriever
from haystack.document_stores.in_memory import InMemoryDocumentStore
from memora_checks.ranked import record

REVIEWED = {
    "returns.md": "Returns: you have 30 days after delivery to return an order.",
    "billing.md": "Invoices: download an invoice from the billing page of your account.",
    "shipping.md": "Shipping: we ship to Canada and the United States.",
}
CANDIDATE = {
    "returns.md": "Our policy allows sending back purchases within a month of receipt.",
    "billing.md": "Invoices: download an invoice from the billing page of your account.",
    "shipping.md": "Shipping: we ship to Canada and the United States.",
}
QUESTIONS = {
    "How many days do I have to return an order?": ["returns.md"],
    "Where can I download an invoice?": ["billing.md"],
    "Do you ship to Canada?": ["shipping.md"],
}

def build_retriever(docs):
    store = InMemoryDocumentStore()
    store.write_documents([Document(content=text, meta={"source": name}) for name, text in docs.items()])
    pipe = Pipeline()
    pipe.add_component("retriever", InMemoryBM25Retriever(document_store=store, top_k=3))
    def retrieve(question):
        hits = pipe.run({"retriever": {"query": question}})["retriever"]["documents"]
        return [hit.meta["source"] for hit in hits]
    return retrieve

record("before.jsonl", QUESTIONS, build_retriever(REVIEWED))
record("after.jsonl", QUESTIONS, build_retriever(CANDIDATE))
```

Then compare, question by question:

```sh
memora-checks before.jsonl after.jsonl --k 3
```

```text
recall@3: 1.0 before, 0.6667 after (3 questions)
1 worse, 0 better, 0 mixed, 0 lower
  WORSE How many days do I have to return an order?: lost returns.md (rank 1 -> not returned)
```

The average hides nothing here and shows nothing there - one question out of three lost its source. BM25 matches words: the rewrite replaced "return an order" with "sending back purchases", so the question's words no longer hit the rewritten page.

## The fix, and the pass it produces

Say what the customer says, then the one-line version of the fix: put the customer's words back into the rewritten page.

```python
CANDIDATE = {
    "returns.md": "Returns: you can return an order within 30 days of delivery.",
    "billing.md": "Invoices: download an invoice from the billing page of your account.",
    "shipping.md": "Shipping: we ship to Canada and the United States.",
}
```

```text
recall@3: 1.0 before, 1.0 after (3 questions)
0 worse, 0 better, 0 mixed, 0 lower
```

## Make it fail your tests

Put the comparison in a test, so a rewrite that breaks a question can't be merged unnoticed:

```python
import json, subprocess

def test_no_question_loses_its_source():
    record("candidate.jsonl", QUESTIONS, build_retriever(CANDIDATE))
    out = subprocess.run(
        ["memora-checks", "before.jsonl", "candidate.jsonl", "--k", "3"],
        capture_output=True, text=True)
    assert out.returncode == 0, out.stdout
```

## Before you trust the result

- In Haystack 3.x the first positional argument of `Document` is not the content. Write `Document(content=...)`; a positional string silently becomes the id, every document lands with `content=None`, and BM25 returns nothing - which looks exactly like a broken retriever but is a constructor bug.
- BM25 matches words, not meaning. A rewrite that keeps the meaning but changes the words can still lose the question; that is the regression this check exists to catch.
- `ranked.record()` pins the run to what your pipeline returns. If you switch the retriever itself (`top_k`, BM25 to embeddings), record a fresh `before.jsonl` from the old pipeline before you swap it.
- It checks which documents came back, not the answer your model writes.

[The paired-check example](../../examples/haystack/retrieval_regression.py) · [The same check without a framework](embedding-model-change.md) · [Recorder for pipelines](../../python/README.md)
