# Which revision did this hit come from?

After a page update or a rollback, search can still return a passage from the retired revision. If the right passage comes first, recall doesn't move. This check reads two saved files and says which revision each hit came from.

It works offline with any search index. You need Python 3.10 or later and nothing else.

```sh
cd examples/revision-files
python3 check_files.py indexed.json hits.json
```

```text
BLOCK
  shipping-cost: rank 2, s2-returns is from shipping@2, retired. Current is 1
```

The sample is a fictional shipping page that was rolled back from revision 2 to 1. The first hit is current and the second is not. [`hits-fixed.json`](hits-fixed.json) is the same search after the old passage is gone, and gives PASS.

## The two files

**[`indexed.json`](indexed.json)**, written when you index. `current` is the live revision of each page. `passages` lists every passage ID with its page and revision. Add to it and keep the old rows, because they are how a leftover gets its name.

**[`hits.json`](hits.json)**, saved after the update. `hits` holds the passage IDs in the order search returned them. Use `null` when a hit has no ID. `pages` lists what the question must find, and `k` is how many hits you use.

| Exit | Meaning |
| ---: | --- |
| 0 | PASS. Every question found its pages, and the first `k` hits are all current |
| 1 | BLOCK. A retired passage came back, or a page is missing |
| 2 | INVALID. A hit's revision is unknown, or a file can't be read |

## Run it on every update

Questions name pages, not revisions, so you write them once. In your publishing step:

1. Add the new passages to `indexed.json` and set `current`. For a rollback, set the earlier revision.
2. When the index has caught up, run the same searches and save `hits.json`.
3. Run the check. Stop on any exit other than 0.

If your index serves cached results, run steps 2 and 3 again after the cache expires.

## When the passage ID is not enough

Some indexes keep an ID after its text changes, and others return no ID. Add `text_sha256` to the passages, and save hits as `{"id": "...", "text_sha256": "..."}`. With no ID at all, use the page path plus that hash as the ID.

An ID recorded under two revisions counts only when both rows have the same hash. Otherwise the hit is unknown.

## Limits

- The record is only as good as the step that writes it. Passages indexed before you started keeping it are unknown.
- It checks where hits came from, not whether an answer is right.
- Tested with made-up files, not with a live index.

`python3 -m unittest -v test_check_files` runs the tests. The rollback and the two-file format come from [ulookme](https://github.com/langgenius/dify/discussions/49430).
