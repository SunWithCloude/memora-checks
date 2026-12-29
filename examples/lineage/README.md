# Did my index update lose evidence, once chunk IDs changed?

You split, replaced or re-embedded documents, so the chunk IDs are not the same. This script reads your old to new mapping and tells you which queries lost evidence they had before.

```sh
python -m pip install memora-checks
cd examples/lineage/example
python ../lineage_check.py gold.json before.json after.json --lineage lineage.json --k 3
```

```text
4 queries, 5 pieces of evidence, first 3 results
No lineage line, so taken as unchanged: api#1, faq#3

after: 1 lost, 1 kept only through an inferred mapping
  LOST   export and audit log / evidence 2: admin#7, rank 2 -> not returned
  REVIEW late fee / evidence 1: check its inferred mapping against the original span
```

## Your files

| File | What it holds |
| --- | --- |
| `gold.json` | `{"query": [["c1", "c7"], ["c4"]]}`. Every inner list is one piece of evidence the answer needs, and any chunk in it is enough. Use the IDs from before the update. |
| `before.json`, `after.json` | `{"query": ["c1", "c9"]}`, the ranked chunk IDs your retriever returned. |
| `lineage.json` | `{"c1": {"c1a": "verified", "c1b": "inferred"}}`. An old ID mapped to `{}` is gone. |
| `reloaded.json` | Optional, with `--reloaded`. The same queries after saving the updated index and loading it back. |

`verified` means the new chunk was checked against the original span. A result that depends on an `inferred` mapping is never reported as fine: it is listed for review.

Exit code 0 means nothing was lost, 1 means evidence was lost, 2 means the files do not fit together, 3 means nothing was lost only if the inferred mappings are right.

## Limits

It checks IDs, not the text of a chunk or an answer, and it trusts the status you write in `lineage.json`. Evidence that was already missing before the update is listed and does not count as lost.

The split between any-of and all-of evidence, and between verified and inferred mappings, comes from [a discussion](https://github.com/run-llama/llama_index/discussions/24954) with biswal-prem-5677.
