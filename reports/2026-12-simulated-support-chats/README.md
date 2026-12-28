# 100 simulated AI support chats that looked resolved: method, data and code

AI readers, not people, reviewed 100 public test conversations between simulated customers and AI support agents. In 7 they found a mistake that nobody in the conversation pointed out, and 6 were arguable (95% range for the 7: 3% to 14%, sampling only). This measures no product on sale and no provider's bill.

## Repeat it
Needs Python 3 and about 300 MB. No key and no cost, except the reading, which needs two readers of your choice.

```sh
python3 code/download.py raw                                   # 8,896 public conversations
python3 code/count.py raw all.csv airline,retail,telecom       # rules 1 to 4 and the benchmark's own check
python3 code/cut.py raw all.csv all_v2.csv                     # rule 5: nothing pending
python3 code/summary.py all_v2.csv                             # shares and intervals
python3 code/sample.py all_v2.csv sample100.csv                # the same 100
python3 code/make_batches.py raw sample100.csv reading         # folders for the two blind readers
python3 code/merge_round1.py reading sample100.csv all_v2.csv round1.csv
python3 code/make_round2.py raw round1.csv round2              # folders for the two second readers
python3 code/final.py round2 round1.csv final100.csv
```
- `code/`, `method/` and `data/` were called `codigo/`, `metodo/` and `datos/` when the hashes in `method/` were saved. After that, only folder names inside `make_batches.py` and `make_round2.py` changed, so the hash of the first one differs; `METHOD.md` is unchanged.
- `method/METHOD.md` was written before the first count. `method/CHANGES.md` says what changed and why.
- `data/final100.csv` has every verdict with its quote and reason. `*_v1.csv` is the trial run that doesn't count. `banking_v2.csv` is the separate banking count.

Source: tau2-bench, Copyright (c) 2025 Sierra Research, MIT licence, commit 9daa383. We publish identifiers, labels and short quotes, not the conversations. Setup names identify the source files and are not a ranking.
