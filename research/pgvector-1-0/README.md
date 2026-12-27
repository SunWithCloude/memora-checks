# The same IVFFlat index found 48 to 73 more sources after moving to pgvector 1.0

pgvector 1.0.0 came out on December 8, 2026 with two new default settings. We built an index with 0.8.7, asked it 300 questions, upgraded, and asked the same index again. Nothing else changed.

- **IVFFlat gained the most.** 0.8.7 had the source in the first five results for 142 to 169 of the 300 questions, depending on the build. 1.0.0 has it for 215 to 217. Exact search finds 230.
- **HNSW without a filter did not change.** Every list of results is the same, row by row.
- **HNSW with a narrow filter gained too.** Asked for ten rows with a filter that keeps 1 paragraph in 100, 0.8.7 usually returned one. 1.0.0 always returned ten.

**You don't have to upgrade to get this.** 0.8.7 returns exactly the same lists with [one setting](#if-you-are-still-on-08). And there is [one kind of query to look for before you upgrade](#before-you-upgrade): in our test it became about 100 times slower.

![Questions out of 300 with their source in the first five results, before and after the upgrade. IVFFlat with no filter goes from 142 to 169 up to 215 to 217. HNSW with no filter stays at 227 to 230](chart.svg)

| Index | Search | 0.8.7 | 1.0.0, same index | Exact search |
|---|---|---|---|---|
| IVFFlat, 100 lists (default) | No filter | 142 to 169 | 215 to 217 | 230 |
| | Filter that keeps 1 in 2 | 153 to 179 | 231 to 236 | 251 |
| | 1 in 10 | 163 to 190 | 253 to 259 | 276 |
| | 1 in 100 | 164 to 193 | 262 to 270 | 293 |
| IVFFlat, 21 lists | No filter | 158 to 169 | 217 to 219 | 230 |
| | 1 in 2 | 169 to 182 | 235 to 239 | 251 |
| | 1 in 10 | 186 to 197 | 257 to 262 | 276 |
| | 1 in 100 | 190 to 202 | 293 | 293 |
| HNSW (default) | No filter | 227 to 230 | same | 230 |
| | 1 in 2 | 247 to 249 | same | 251 |
| | 1 in 10 | 268 to 271 | 269 to 272 | 276 |
| | 1 in 100 | 270 to 273 | 283 to 285 | 293 |

Questions out of 300 with their source in the first five results. Lowest and highest of five builds. 21 lists is the pgvector README's advice for this size, rows / 1000. With them and the 1 in 100 filter, Postgres left the index aside in 1.0.0 and searched exactly, so it reaches 293.

## What changed

**IVFFlat: how many lists it looks in.** The index splits the paragraphs into lists. 0.8.7 looks in the closest one. 1.0.0 looks in the square root of the total: 10 lists out of 100. "Who was the first European to travel the entire length of the Amazon River?" has its answer in the closest paragraph of all. 0.8.7 missed it in all five builds. 1.0.0 puts it first in all five.

**HNSW: whether it keeps looking.** The index collects 40 candidates, then Postgres applies your filter. If the filter keeps 1 in 100, little is left. 0.8.7 stops there. 1.0.0 goes back for more until it has the rows you asked for. The same happens with no filter and `LIMIT 100`: 0.8.7 returned 40 rows every time, 1.0.0 returned 100.

**What did not change: `hnsw.ef_search`.** It is 40 in both. We also read it in the source of 0.5.0, 0.6.0, 0.7.0, 0.7.2 and 0.8.0, and it is 40 there too.

**Proof of cause.** With the old setting put back, 1.0.0 returns the same ten rows in the same order as 0.8.7, in all 22,500 searches we compared. With the new setting, 0.8.7 returns the same as 1.0.0, also in all 22,500.

## What was lost

Very little. Each IVFFlat index lost 2 to 9 of the 300 questions with no filter, and gained 52 to 75. HNSW lost none.

In every case, exact search puts the lost source in sixth place or lower. The old version had skipped closer paragraphs and let it into the first five. "What does rhodophyte mean?" had its source in the first five in all five builds of 0.8.7. It is really seventh.

## Before you upgrade

**Look for queries that filter by distance and use an HNSW index.** The pgvector README [warns about these](https://github.com/pgvector/pgvector#10):

```sql
SELECT id FROM docs WHERE embedding <=> $1 < 0.4 ORDER BY embedding <=> $1 LIMIT 10;
```

When fewer than ten rows are that close, 1.0.0 keeps looking for the rest. In our test, half of these queries took more than 115 ms, up from 0.9 ms, and all 300 returned the same rows as before. The rewrite in the pgvector README took 0.9 ms and returned the same rows.

The other changes cost less. Median time per query, with everything in memory:

| Search | 0.8.7 | 1.0.0 |
|---|---|---|
| HNSW, no filter | 0.8 ms | 0.8 ms |
| HNSW, filter 1 in 10 | 0.8 ms | 1.4 ms |
| HNSW, filter 1 in 100 | 0.8 ms | 8.5 ms |
| IVFFlat, no filter | 0.4 ms | 0.8 ms |
| IVFFlat, filter 1 in 100 | 0.5 ms | 1.5 ms |

**If you filter by a column, put an ordinary index on it.** For the 1 in 100 filter, Postgres then used that index, searched those rows exactly and found 293 in both versions. It took 1.1 ms.

## If you are still on 0.8

Iterative scans exist since 0.8.0. These two lines gave us the 1.0 results on 0.8.7:

```sql
ALTER DATABASE mydb SET ivfflat.probes = 10;                  -- the square root of your lists, here 100
ALTER DATABASE mydb SET hnsw.iterative_scan = strict_order;   -- the same warning on distance filters applies
```

## What 1.0 still misses

HNSW with the 1 in 100 filter finds 283 to 285 of the 293 that exact search finds. On one build, `hnsw.iterative_scan = relaxed_order` raised it from 282 to 292, and `hnsw.ef_search = 200` to 293 in less time than the default. Test both on your own questions.

## See it yourself

The first of our five IVFFlat builds, before and after, from this folder:

```sh
uvx memora-checks@0.1.16 runs/0.8.7.jsonl runs/1.0.0.jsonl --k 5
```

Expect exit code 1: 9 questions lost their source and 59 found it. All the runs, and every number in the first table:

```sh
mkdir out && tar xJf raw.tar.xz -C out && python3 count.py out
```

To run it all again, on Linux, with git, gcc, make, perl, bison, flex and [uv](https://docs.astral.sh/uv/). It builds its own Postgres in `work` and does not touch yours. Postgres refuses to run as root, so use an ordinary user. About an hour on 4 CPUs.

```sh
R=../../reports/2026-12-two-year-upgrade/scripts
bash setup.sh work
bash $R/get_data.sh work/data
curl -sfL -o work/data/squad/train-v1.1.json https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/master/dataset/train-v1.1.json
python3 $R/make_data.py work/data work/built
python3 make_corpus.py work/data work/built work/corpus
uv venv -p 3.12 work/env && uv pip install -p work/env -r requirements.txt
work/env/bin/python embed.py work/corpus work/emb 0 1 && work/env/bin/python embed.py work/corpus work/emb
for i in hnsw ivf100 ivf21; do for b in 1 2 3 4 5; do work/env/bin/python run.py work $i $b; done; done
for i in hnsw ivf100 ivf21; do for b in 1 2 3 4 5; do work/env/bin/python run.py work $i $b --dev; done; done
python3 count.py work/out
for i in hnsw ivf100 ivf21; do work/env/bin/python extra.py work $i; done
```

Our own output of the last line is in [extra.txt](extra.txt).

## How it was done, and its limits

- [The rules](PLAN.md) were written before the first search, with what was added later.
- Postgres 18.7 and both pgvector versions, built from their official GitHub tags. Default server settings.
- 20,958 paragraphs and 300 questions from SQuAD 1.1, one small embedding model (all-MiniLM-L6-v2), cosine distance. The questions are not in the collection.
- Five builds. IVFFlat depends a lot on the build: with 0.8.7, 140 of the 300 questions had their source in some builds and not in others. Rebuilding with 1.0.0 gave 216 to 221. A sixth run from a clean copy of this folder went from 162 to 215, and its other counts landed inside the ranges above or up to three questions outside.
- The 1 in 2, 1 in 10 and 1 in 100 filters are random groups. We also filtered by article, 21 to 98 paragraphs. There Postgres left the HNSW index aside and searched exactly in both versions, so nothing changed. IVFFlat with 100 lists went from 264 to 268 up to 276, for the same reason.
- On a smaller table of 2,067 paragraphs, Postgres never used the HNSW index and nothing changed. IVFFlat with no filter went from 189 to 201 up to 250 to 253.
- Larger tables were not tested. 1.0.0 stops looking after about 20,000 rows by default, which is almost this whole table, so a narrow filter on millions of rows can still come back short.
- Times are from one machine and one build, one query at a time. Use them to compare, not to plan.
- This measures whether the source came back, not whether an answer was right.

Questions and paragraph names from [SQuAD 1.1](https://github.com/rajpurkar/SQuAD-explorer) by Rajpurkar et al., [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). `runs` and `raw.tar.xz` are shared under the same license.

*An AI assistant ran the comparisons and drafted this text.*
