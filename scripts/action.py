"""What action.yml runs. It uses the memora_checks of this same commit, so nothing of ours is downloaded.

start    says what to do for the event that started the workflow
check    on a pull request, asks the target branch and the test merge the same questions. Needs no permission to write
comment  when that check ends, writes the comment. It never runs code of the pull request
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "python"
sys.path.insert(0, str(SOURCE))
sys.dont_write_bytecode = True

from memora_checks import __version__, comment, start  # noqa: E402

FOLDER = start.FOLDER
BY_HAND = ("Or set it up on your computer, where each try takes seconds: pip install memora-checks, then memora-checks init. "
           f"Commit the {FOLDER} folder that it writes, and this workflow will use it.")


class Stop(Exception):
    """Something the person has to change. Said in the log and in the summary."""


def given(name: str) -> str:
    return os.environ.get(f"MEMORA_{name}", "").strip()


def lines(name: str) -> list[str]:
    return [line.strip() for line in given(name).splitlines() if line.strip()]


def yes(name: str) -> bool:
    value = given(name).lower() or "false"
    if value not in ("true", "false"):
        raise Stop(f"{name.lower().replace('_', '-')} is true or false, not {value!r}.")
    return value == "true"


def git(at: Path, *args: str) -> str | None:
    return start._git(at, *args)


def summary(text: str) -> None:
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as file:
            file.write(text.rstrip() + "\n\n")


def event() -> int:
    name = os.environ.get("GITHUB_EVENT_NAME", "")
    out = {"mode": "none", "checkout": "false"}
    if name == "pull_request_target":
        raise Stop("Memora Checks does not run on pull_request_target, because that would run the code of the pull request with "
                   "permission to write. Use pull_request here, and the workflow for the comment, which works for forks too.")
    if name == "pull_request":
        out = {"mode": "check", "checkout": str(not (Path.cwd() / ".git").exists()).lower()}
    elif name == "workflow_run":
        out["mode"] = "comment"
    else:
        print(f"::notice title=Memora Checks::Nothing to compare on {name}. It runs on pull_request.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as file:
        file.writelines(f"{key}={value}\n" for key, value in out.items())
    return 0


class Side:
    """One version of the app, in its own folder and with its own packages."""

    def __init__(self, top: Path, folder: str, place: Path, tools: Path) -> None:
        self.root, self.top = top / folder, top
        if not self.root.is_dir():
            raise Stop(f"There is no folder {folder} here. Check working-directory.")
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("MEMORA_")} | {"PYTHONPATH": str(tools)}
        install, self.prefix, _ = start._install(self.root, top)
        install = "\n".join(line for line in re.sub(rf" ?memora-checks=={re.escape(__version__)}", "", install).splitlines()
                            if not re.fullmatch(r"(poetry run )?pip install", line.strip()))
        self.prefix = self.prefix.replace(f"--with memora-checks=={__version__} ", "")
        if given("INSTALL"):
            install, self.prefix = given("INSTALL"), ""
        subprocess.run([sys.executable, "-m", "venv", str(place)], check=True)
        self.env["PATH"] = f"{place / 'bin'}{os.pathsep}{os.environ['PATH']}"
        self.shell(install, "Install the app")
        self.shell(given("BUILD"), "Build the index", self.prefix)

    def shell(self, code: str, what: str, prefix: str = "") -> None:
        if not code:
            return
        print(f"::group::{what}", flush=True)
        words = [*shlex.split(prefix), "bash", "-e", "-o", "pipefail", "-c", code]
        done = subprocess.run(words, cwd=self.root, env=self.env)
        print("::endgroup::", flush=True)
        if done.returncode:
            raise Stop(f"{what} failed: {code.splitlines()[-1]}\nIf your app needs other commands, write them in install or build.")

    def memora(self, *args: str, **more) -> subprocess.CompletedProcess:
        return subprocess.run([*shlex.split(self.prefix), "python", "-m", "memora_checks", *args], cwd=self.root, env=self.env, **more)


def draft(side: Side) -> None:
    """Find the search and write the questions with the target branch, so that a change that breaks one can't drop it."""
    told = ["init", "--no-baseline", "--no-comment"]
    for name in ("search", "k", "build"):
        told += [f"--{name}", given(name.upper())] if given(name.upper()) else []
    for question in lines("ASK"):
        told += ["--ask", question]
    print("::group::Find your search and draft the questions", flush=True)
    done = side.memora(*told, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf8")
    print(done.stdout + "::endgroup::", flush=True)
    if done.returncode:
        named = re.search(r"init --search (\w[\w.]*:[\w.]*\w)", done.stdout)
        said = "\n".join(line for line in done.stdout.strip().splitlines()[-9:] if "memora-checks init" not in line
                         and not line.startswith("  wrote ")).strip()
        raise Stop(said + (f"\nIf {named[1]} answers your users, add it to this step:\n  with:\n    search: {named[1]}"
                           if named and named[1] != "module:function" else "\nWrite a function that takes a question and returns the "
                           "results, and name it in this step: search: module:function" if "I did not find a function" in said else "")
                   + f"\n{BY_HAND}")


def bring(names: list[str], new_app: Path, old_app: Path) -> None:
    """Give the target branch the tests of the pull request, so that only the code differs."""
    for name in names:
        old, new = old_app / name, new_app / name
        shutil.rmtree(old) if old.is_dir() and not old.is_symlink() else old.unlink(missing_ok=True)
        old.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(new, old, symlinks=True) if new.is_dir() else shutil.copy2(new, old, follow_symlinks=False)


def documents(folder: Path, app: Path, tests: list[str]) -> list[str]:
    """The files of the project's own test set that the check reads its documents from. They are part of the test."""
    return [name for name in start._documents(folder / "search.py") if name not in tests and (app / name).is_file()]


def show_drafts(folder: Path) -> None:
    files = {name: (folder / name).read_text(encoding="utf8").rstrip() for name in ("questions.json", "search.py")}
    items = json.loads(files["questions.json"])["questions"]
    drafts = sum(bool(item.get("draft")) for item in items)
    came = f"{drafts} are drafts that nobody has checked" if drafts else f"They come from your own tests, in {comment.show(items[0].get('from', 'this repository'), code=True)}"
    fence = "`" * max([4, *(len(run) + 1 for text in files.values() for run in re.findall(r"`+", text))])
    summary(f"<details><summary>The {len(items)} questions of this run are not in your repository. Add them to let the check fail</summary>\n\n"
            f"{came}. Until you add these two files, a question that breaks is told and never fails the check."
            + " Correct each draft and take out its `draft` line." * bool(drafts) + "\n\n" + "\n\n".join(
                f"`{FOLDER}/{name}`\n\n{fence}{'json' if name.endswith('json') else 'python'}\n{text}\n{fence}"
                for name, text in files.items()) + "\n\n</details>")


def two_files(report: Path, top: Path) -> int:
    if not (given("BEFORE") and given("AFTER") and given("K")):
        raise Stop("With your own result files, give the three: before, after and k.")
    told = [str(top / given("BEFORE")), str(top / given("AFTER")), "--save", str(report), "--k", given("K")]
    code = comment.main(told + ["--numbers"] * yes("NUMBERS"))
    result = comment.read(report)
    if yes("REPORT_ONLY") and result["state"] == "compared":
        # The comment must agree with the check: it tells, and does not block.
        code, result = 0, {**result, "watching": True, **({"passes": True, "why": "told"} if code == 1 else {})}
        comment.write(report, result)
    summary(comment.render(result, link=False).removeprefix(comment.MARKER))
    return code


def check() -> int:
    temp = Path(os.environ["RUNNER_TEMP"])
    report = temp / "memora-comment.json"
    # Whatever stops the check, the comment must not keep saying what an older push said.
    comment.write(report, comment.failed("crashed"))
    top, folder = Path.cwd(), given("FOLDER") or "."
    if given("BEFORE") or given("AFTER"):
        return two_files(report, top)
    if git(top, "rev-parse", "--verify", "--quiet", "HEAD^2") is None:
        git(top, "fetch", "--quiet", "--depth=2", "origin", os.environ.get("GITHUB_SHA", ""))
    if git(top, "rev-parse", "--verify", "--quiet", "HEAD^2") is None:
        raise Stop("The target branch is not here to compare with. In your actions/checkout step, add fetch-depth: 2 and leave ref out.")
    place = Path(tempfile.mkdtemp(prefix="memora-", dir=temp))
    tools = place / "tools"  # Only the package, not the tests that are next to it.
    shutil.copytree(SOURCE / "memora_checks", tools / "memora_checks", ignore=shutil.ignore_patterns("__pycache__"))
    ours, tests, kept = top / folder / FOLDER, lines("TESTS"), []
    more = ["--k", given("K")] if given("K") else []
    for name in tests:
        if Path(name).is_absolute() or ".." in Path(name).parts or not (top / folder / name).exists():
            raise Stop(f"tests names {name}, and it is not in this repository.")
    against = []
    if not (ours / "baseline.jsonl").exists():
        before = place / "before"
        if git(top, "worktree", "add", "--quiet", "--detach", str(before), "HEAD^1") is None:
            raise Stop("The target branch could not be checked out next to this change.")
        (before / folder).mkdir(parents=True, exist_ok=True)
        # Without a search of its own, the folder is not there or holds only the questions that somebody chose to watch.
        fresh = not any((ours / name).exists() for name in ("search.py", "questions.json"))
        if (ours / "search.py").exists():
            tests += documents(ours, top / folder, tests)
        if not ours.exists():
            shutil.rmtree(before / folder / FOLDER / start.WATCHED, ignore_errors=True)  # The pull request stops watching them.
        bring([FOLDER, *tests] if ours.exists() else tests, top / folder, before / folder)
        print("\nThe target branch")
        side = Side(before, folder, place / "venv-before", tools)
        if fresh:
            draft(side)
            kept = ["--not-kept"]  # Nobody has added these questions to the repository, so none of them blocks a merge.
            shutil.copytree(before / folder / FOLDER, ours, dirs_exist_ok=True)
            show_drafts(ours)
            used = documents(ours, top / folder, tests)
            bring(used, top / folder, before / folder)
            tests += used
        if side.memora("run", "--record", str(place / "before.jsonl"), *more).returncode:
            raise Stop("The target branch could not answer the questions, so there is nothing to compare with. The log above says why.")
        against = ["--against", str(place / "before.jsonl")]
    print("\nThis pull request")
    side = Side(top, folder, place / "venv-after", tools)
    return side.memora("run", "--github-summary", "--pr-comment", str(report), *against, *more, *kept, *["--report-only"] * yes("REPORT_ONLY"),
                       *["--numbers"] * yes("NUMBERS"), *(word for name in tests for word in ("--tests", name))).returncode


def publish() -> int:
    told = [str(Path(os.environ["RUNNER_TEMP"]) / "memora" / "memora-comment.json"), "--lang", given("LANG") or "en"]
    told += ["--history"] * yes("HISTORY")
    return comment.main(told + [word for name in lines("TESTS") for word in ("--tests", name)])


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    try:
        return {"start": event, "check": check, "comment": publish}[sys.argv[1]]()
    except Stop as stop:
        said = str(stop)
        print("::error title=Memora Checks::" + said.replace("%", "%25").replace("\r", " ").replace("\n", "%0A"))
        summary(f"### Memora Checks could not compare this change\n\n````text\n{said.replace('````', '')}\n````")
        return 2


if __name__ == "__main__":
    sys.exit(main())
