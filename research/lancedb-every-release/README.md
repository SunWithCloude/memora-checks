# 8 questions broke between the two ends. 162 broke along the way.

LanceDB 0.17.0 and 0.42.1 score almost the same on the same 300 questions: 278 and 282 have their source in the first five results. Comparing those two releases names [eight questions that lost it](../../examples/lancedb-upgrade/).

We ran every release in between that installs, 39 in all. 162 questions lost their source at some point, and 153 of those have it again today. For eleven weeks in 2025, more than half of the 300 were missing theirs.

**On these questions, search has been back at its old level since 0.25.3.** If you use LanceDB full-text search on 0.24.0 to 0.25.2, or on 0.20.0 to 0.22.2 in Node, [upgrade](#if-you-are-on-one-of-those-releases).

![Questions out of 300 with their source in the first five results, for each LanceDB release: 278 at first, 253 from 0.22.1, 146 from 0.24.0, 231 from 0.25.0, 277 from 0.25.3 and 282 in the last one](chart.svg)

| From release | Date | Source in the first five | Lost | Found |
|---|---|---|---|---|
| 0.17.0 | December 6, 2024 | 278 of 300 | | |
| 0.22.1 | May 22, 2025 | 253 | 25 | 0 |
| 0.24.0 | June 20, 2025 | 146 | 126 | 19 |
| 0.25.0 | September 4, 2025 | 231 | 13 | 98 |
| 0.25.3 | November 7, 2025 | 277 | 3 | 49 |
| 0.36.0 | July 29, 2026 | 281 | 0 | 4 |
| 0.41.0 | October 29, 2026 | 282 | 0 | 1 |

Lost and found are against the release just before. The releases not listed changed no question. Five questions were lost, came back and were lost again.

## What happened

**0.22.1: a package next to it.** Text search used `tantivy` then. Installing 0.22.1 on its own date brings `tantivy` 0.24.0, which reads the apostrophe in "Europe's" as an open quote and raises a syntax error. 28 questions got no results. LanceDB 0.22.1 with `tantivy` 0.22.2 goes back to 278, and 0.17.0 with `tantivy` 0.24.0 drops to 253.

**0.24.0: a new engine became the default.** LanceDB's own text engine replaced `tantivy`. From 0.23.0 to 0.24.3 its order was wrong. We computed BM25 from the formula, with no search library: the engine in 0.22.1 returns the same first five for all 300 questions, and the one in 0.24.0 for none. The source shows one reason: it scored every matched word with the count of a single one. We did not rebuild it to rule out others. The Lance team fixed the score in [#4525](https://github.com/lance-format/lance/pull/4525), merged on August 21.

**0.25.0: right scores, some results skipped.** To save time, the engine skips blocks of paragraphs that cannot reach the first ten. Its estimate was too low, so it skipped some that could. Ask 0.25.0 for all 2,067 paragraphs instead of ten, and 277 questions have their source in the first five, not 231. The Lance team fixed this, reported in [#4957](https://github.com/lance-format/lance/issues/4957), with [#4986](https://github.com/lance-format/lance/pull/4986), merged on October 17.

**0.25.3: both fixes are in.** With stemming off, 0.42.1 returns the same first five as the formula for all 300 questions. That is as far as this test goes. The Lance team has kept finding and fixing rarer cases of skipped results: [#10405](https://github.com/lance-format/lance/issues/10405), fixed in October 2026, and [#13122](https://github.com/lance-format/lance/pull/13122), merged on December 20, after 0.42.1 came out.

The other two public sets of [the two-year report](../../reports/2026-12-two-year-upgrade/) show the same dip:

| Questions | 0.17.0 | 0.24.0 | 0.25.0 | 0.25.3 | 0.42.1 |
|---|---|---|---|---|---|
| 300 English, 2,067 paragraphs | 278 | 146 | 231 | 277 | 282 |
| 300 science claims, 5,183 abstracts | 214 | 84 | 123 | 230 | 231 |
| 300 Spanish, 240 paragraphs | 293 | 242 | 291 | 294 | 294 |

## If you are on one of those releases

Upgrade to 0.25.3 or later, then rebuild the text index. The Lance team [says the fix needs it](https://github.com/lance-format/lance/pull/4986). In our test, an index built with 0.24.0 went from 146 to 279 when 0.42.1 opened it, and to 282 after the rebuild.

The Node package has the same dip under its own numbers. On the same 300 questions, `@lancedb/lancedb` finds 279 on 0.19.1, 146 from 0.20.0, 231 from 0.22.0, 277 on 0.22.3 and 282 on 0.42.1. Upgrade to 0.22.3 or later. [The script](node.mjs), run once on each of the eleven releases we tried.

## What to take from it

A comparison between two distant versions tells you where you ended up. It cannot tell you what your users had in the months between. Keep the results of the version you run today, and compare on every upgrade, not once a year. The packages next to it count too: one of these drops came from there.

## See it yourself

From this folder, one baseline against five releases:

```sh
uvx memora-checks@0.1.16 runs/0.17.0.jsonl --against runs/0.22.1.jsonl runs/0.24.0.jsonl runs/0.25.0.jsonl runs/0.25.3.jsonl runs/0.42.1.jsonl --k 5 --labels 0.22.1,0.24.0,0.25.0,0.25.3,0.42.1
```

Expect exit code 1: every one of the five lost at least one question. `python count.py` prints the same counts from these files.

To run all the releases again (Linux on x86, about 15 GB of disk):

```sh
mkdir work
bash ../../reports/2026-12-two-year-upgrade/scripts/get_data.sh work/data
python3 ../../reports/2026-12-two-year-upgrade/scripts/make_data.py work/data work/built
python3 every_release.py work
python3 count.py work/out
python3 causes.py work
```

## How it was done, and its limits

- [The rules](PLAN.md) were written before the first result, with what changed later.
- Each release was installed as of one day after its own date, with its default settings, and run three times with a new index. The three runs agree on every one of the 300 questions. [Every package version](locks)
- 39 of the 40 releases on PyPI ran. 0.17.1 asks for a package that is not on PyPI. 0.21.0 does not import until you add `pylance`, so we added it.
- Science claims are less steady: from 0.24.1 to 0.24.3 the three runs do not agree with each other.
- Few people install every release. This shows what each one returned, not what any project lived through.
- Text search only, on small collections. Vector search was not tested. This measures whether the source came back, not whether an answer was right.

Questions and paragraph names from [SQuAD 1.1](https://github.com/rajpurkar/SQuAD-explorer) by Rajpurkar et al., [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The files in `runs` are shared under the same license.

*An AI assistant ran the comparisons and drafted this text.*
