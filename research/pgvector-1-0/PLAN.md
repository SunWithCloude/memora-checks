# Written before the first result (December 27, 2026)

Question: a table with a vector index is upgraded from pgvector 0.8.7 to 1.0.0 and nothing else is touched. Which questions lose or recover their source?

What we had read by then: the changelog and source of both versions. `hnsw.iterative_scan` goes from `off` to `strict_order`, `ivfflat.probes` from 1 to the square root of `lists`. `hnsw.ef_search` is 40 in both. The planner's cost formulas also changed a little. No search had been run.

- Postgres 18.7 and both pgvector versions built from their official GitHub tags, each with its own Makefile, unchanged. Default server settings.
- 20,958 paragraphs: every distinct paragraph of SQuAD 1.1, dev and train. The 300 questions of the two-year report, all from dev. Embedded once with all-MiniLM-L6-v2 (Chroma's ONNX file), and the same numbers used everywhere. No question is itself in the collection.
- Indexes, cosine distance: HNSW with no options; IVFFlat with no options (100 lists); IVFFlat with 21 lists, the README's rows / 1000.
- Query: `SELECT id FROM t [WHERE filter] ORDER BY embedding <=> $1 LIMIT 10`. Source counted in the first five.
- Filters, always one that the source passes: none; a random half; a random tenth; a random hundredth; the article the paragraph is from (21 to 98 paragraphs). No index on the filter columns; then again with an ordinary index on each.
- LIMIT 100 with no filter, source counted anywhere in the rows, because 40 is less than 100.
- Five builds. In each: build on 0.8.7, ask; stop, start the same data with 1.0.0, `ALTER EXTENSION vector UPDATE`, ask the same index; `REINDEX` with 1.0.0, ask again.
- LOST = in the first five in all five 0.8.7 runs and in none of the five 1.0.0 runs. FOUND = the reverse. Two-sided sign test on lost against found; many comparisons, so a single p near 0.05 proves nothing.
- Exact search as the reference: no index, in both versions, checked against numpy.
- Cause: in 1.0.0 set the old default back, and in 0.8.7 set the new one. If that is the cause, the lists of results must be equal, not only the counts.
- The plan Postgres chose is saved for every question. If it does not use the vector index, that is reported.
- Expected: no change for HNSW without a filter, gains with narrow filters, gains for IVFFlat. A lost question would be one that approximate search placed high by skipping closer paragraphs. Reported whichever way it goes, also if nothing changes.
- The same on the 2,067 dev paragraphs only, as a second look.

## What was added after the first results

- Lost and found index by index. The rule above asks for the same outcome in all five builds, and IVFFlat with one list changes so much between builds that it left most questions out: 10 found, 1 lost with no filter. A real table has one index, so the page counts what each single index lost and gained. Both counts are printed by count.py.
- The place of each lost source in exact search.
- extra.py: time per query, a filter by distance, and other settings of 1.0.0 with a narrow filter. One build, run twice; the second run is the one kept in extra.txt.
