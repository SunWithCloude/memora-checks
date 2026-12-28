# Run it by hand

The exact lines behind the Memora Checks plugin. Use them when your assistant wrote the `retrieval-check` folder and you run the rest, or without any assistant. Python 3.10 or newer.

Run everything from the folder that holds `retrieval-check`, in the environment where your project runs.

```sh
python -m pip install memora-checks==0.1.20
```

In a uv project: `uv pip install memora-checks==0.1.20`.

## Check every pull request

```sh
memora-checks init --no-baseline
```

It keeps `retrieval-check/search.py` and `retrieval-check/questions.json` if they exist, asks every question, tries the check in a clean copy and writes two GitHub Actions workflows. Read the files, commit them and merge. From then on, a pull request that breaks a question gets [one comment](pr-comment.md).

| Your case | The line |
| --- | --- |
| The index is built from files in the repository | `memora-checks init --no-baseline` |
| A command builds the index | `memora-checks init --no-baseline --build "python ingest.py"` |
| You want results saved in the repository and compared with those | `memora-checks init` |
| Only tell, never fail the check | add `--report-only` to any of them |

## Compare your branch with its target

Set `K` to the number in `retrieval-check/search.py` and `TARGET` to the branch you merge into. Your branch and your files stay as they are.

```sh
K=5
TARGET=main
work=$(mktemp -d)
git worktree add --quiet --detach "$work/before" "$(git merge-base HEAD "$TARGET")"
mkdir -p "$work/before/retrieval-check"
cp -R retrieval-check/. "$work/before/retrieval-check/"
(cd "$work/before" && memora-checks run --record "$work/before.jsonl")
memora-checks run --record "$work/after.jsonl"
memora-checks "$work/before.jsonl" "$work/after.jsonl" --k "$K"
rm -r "$work/before/retrieval-check"
git worktree remove "$work/before"
echo "Results in $work"
```

If the two versions need different packages, give the earlier copy its own environment. If both read an index outside the repository, build one for each.

## Compare two result files

```sh
memora-checks before.jsonl after.jsonl --k 5
```

It ends with 0 when no question got worse, 1 when at least one did, and 2 when the files cannot be compared.
