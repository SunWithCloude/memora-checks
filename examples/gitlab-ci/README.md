# Check retrieval on every merge request (GitLab CI)

Your build tells you when a test breaks. This tells you when a change to the
chunking, the embedding model, the reranker or a document makes a question
lose its source.

On every merge request, Memora Checks runs the same questions against the
diff base and the proposed change, then fails the job if a question loses
an expected source. This is the GitLab CI version of the
[GitHub Actions example](../github-actions/README.md); the two share the same
question file and recording script.

## Set it up

1. Copy [retrieval-check.gitlab-ci.yml](retrieval-check.gitlab-ci.yml) to
   `.gitlab-ci.yml` in your repository, or `include:` it from your existing
   `.gitlab-ci.yml`.
2. Copy [retrieval_check.py](../github-actions/retrieval_check.py) to the root
   of your repository and change the import to your own search function. It
   lives with the GitHub Actions example so there is one copy to maintain —
   do not fork a second version for GitLab.
3. Copy [retrieval_questions.json](../github-actions/retrieval_questions.json)
   next to it. Start with five to ten safe test questions, each mapped to a
   nonempty list of expected source names. Use synthetic examples in public
   repos.
4. Set `--k` in the job to the number of results that reach your model. It is
   in the `memora-checks before.jsonl after.jsonl --k 5` line of
   `retrieval-check.gitlab-ci.yml`. Set the search limit in the Python file
   at least that high.
5. Open a merge request. The first one also compares both sides, because the
   job copies your questions to the before copy.

The job only runs in merge request pipelines
(`$CI_PIPELINE_SOURCE == "merge_request_event"`), because GitLab sets
`CI_MERGE_REQUEST_DIFF_BASE_SHA` — the commit the merge request is compared
against — only there. `GIT_DEPTH: "0"` fetches full history so that commit
can be checked out as the "before" version. Each version gets its own virtualenv,
installed from inside its own copy of the code.

## Review the result

By default, the check fails if any question loses an expected source, even
when another source improves. A pass means the change stayed within the
configured loss budget. Questions can still miss their source on both
versions. Review answer quality separately.

The job artifacts keep both numbered runs (`before.jsonl`, `after.jsonl`) and
`report.txt` for 30 days, including when the check fails
(`artifacts: when: always`). **Q1** means the first question in
`retrieval_questions.json` at the merge request revision. **S1** means the
first expected source for that question. Both numbers start at 1. To block a
merge, make the job required in your merge request approval / pipeline
settings.

There is no job-summary page on GitLab, so the report is printed in the job
log and saved as an artifact. Note that `--github-summary` is a GitHub-only
option of the comparison command — do not add it here; it writes to a GitHub
Actions summary file that does not exist on GitLab.

## Before you rely on it

- **Use separate indexes.** The script runs once in each copy of the code. If
  both copies read the same hosted index, nothing will look different. Build
  a small index inside `retrieval_check.py`, or give each run its own
  collection.
- **Keys** — Prefer a local index with no credentials. Keep secrets out of
  jobs that run untrusted merge request code, especially from forks.
- **Not `requirements.txt`?** Change the install line to match your project.
- **Variable results** — Run it twice without a change first. Add
  `--max-lost N` if your team agrees to tolerate N regressions.
- **Privacy** — The question file itself is visible to repository readers.
  Aliases only affect the generated files. Keep customer data out of
  fixtures and review what your own search code prints or sends.
