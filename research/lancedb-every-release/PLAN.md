# Written before the first result (December 26, 2026)

Question: when two releases far apart are compared, what do the releases in between hide?

- Library: LanceDB, full-text search, its own defaults. Same script as reports/2026-12-two-year-upgrade (scripts/run.py), not changed.
- Versions: every stable release on PyPI from 0.17.0 to 0.42.1. 40 versions, none picked by hand. A version that cannot be installed or run is listed with its error, not dropped in silence.
- Each version is installed as of one day after its own release date, on Python 3.11. `tantivy` is added when the version's own default asks for it.
- Main set: the 300 English questions of examples/lancedb-upgrade over 2,067 paragraphs. The other two public sets of the report (300 science claims, 300 Spanish questions) are run as a second look, reported whatever they show.
- Three runs per version, each with a new index. A question HAS its source in a version if the source is in the first five results of all three runs. It MISSES it if it is in none. Anything else is unsettled, and is counted apart.
- Step: a release against the release before it. LOST = has, then misses. FOUND = misses, then has. An unsettled version does not count as a change: the last settled state is kept.
- Reported: questions lost at any step, of those how many came back, of those how many were lost again; against what the comparison of 0.17.0 with 0.42.1 alone shows.
- The first and last version must repeat the published files before.jsonl and after.jsonl (same eight lost, same twelve found). If not, stop and find out why.
- If nearly all the changes happen in one release, that is the result and it is written that way.

## What changed after the first results

- 0.17.1 cannot be installed from PyPI: it asks for `pylance` 0.21.0b5, which is not there. It is left out, so 39 versions ran.
- 0.21.0 does not import on its own, and 0.21.2 to 0.23.0 stop when they build the index, until `pylance` is installed. The error of the last ones asks for it by name. It was added, as of the same date.
- 0.38.0 reached PyPI for Linux a day after the other systems. Its date is the Linux one.
- The causes (causes.py), other cutoffs and the test with an index built by an older release were added after seeing the jumps.
