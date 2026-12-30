# SPDX-License-Identifier: Apache-2.0
"""What radar/action.yml runs. It reads the files and the git history of the project, and runs none of its code.

On a pull request it fails only when that change brings a proved fault that concerns the project.
On a schedule it opens one issue for each fault that concerns the project, and never a second one for the same fault.
It downloads the list of faults from memora.services, and sends nothing about the project.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
sys.dont_write_bytecode = True

from memora_checks import radar  # noqa: E402

AGENT = {"User-Agent": "memora-radar"}


def yes(name: str, default: str) -> bool:
    value = os.environ.get(f"RADAR_{name}", "").strip().lower() or default
    if value not in ("true", "false"):
        raise radar.Stop(f"{name.lower().replace('_', '-')} is true or false, not {value!r}.")
    return value == "true"


def escaped(text: str, place: bool = False) -> str:
    text = text.replace("%", "%25").replace("\r", " ").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if place else text


def newest() -> dict:
    """The list of today, or the one that came with this version when it can't be downloaded."""
    ours = radar.read_list(radar.LIST.read_text(encoding="utf8"))
    try:
        theirs = radar.download()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"::notice title=Memora Radar::I could not download today's list ({type(error).__name__}), so this uses the one of {ours['updated']}.")
        return ours
    return max(ours, theirs, key=lambda x: x["updated"])


def github(path: str, body: dict | None = None) -> object:
    url = f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    headers = {**AGENT, "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=30) as answer:
        return json.load(answer)


def quiet(text: str) -> str:
    """The same text without leaving "mentioned this" in the issue of another project, which GitHub does for a direct link."""
    return text.replace("](https://github.com/", "](https://redirect.github.com/")


def tell(found: dict, known: dict) -> int:
    """Each fault is told once, ever. Closing the issue is how a person says that it is done. The ones found on the same day share one issue."""
    wanted = {x["id"]: x for x in found["results"] if x["state"] == radar.CHECK}
    if not wanted:
        return 0
    try:
        for page in range(1, 11):
            issues = github(f"issues?state=all&creator=github-actions%5Bbot%5D&per_page=100&page={page}")
            for issue in issues:
                for name in list(wanted):
                    if f"<!-- memora-radar:{name} -->" in (issue.get("body") or ""):
                        print(f"{name}: already told in {issue['html_url']}")
                        del wanted[name]
            if len(issues) < 100:
                break
        if wanted:
            items = list(wanted.values())
            text = quiet(radar.markdown({**found, "results": items, "uses": [{**x, "untested": []} for x in found["uses"]]}, known).partition("\n")[2].strip())
            title = re.sub("^A ", "a ", items[0]["title"]) if len(items) == 1 else f"{len(items)} known faults to check"
            marks = "\n".join(f"<!-- memora-radar:{name} -->" for name in wanted)
            last = "Close this issue when it is done, or if it does not concern you. It will not be opened again."
            issue = github("issues", {"title": f"Memora Radar: {title}", "body": f"{marks}\n{text}\n\n{last}"})
            print(f"{', '.join(wanted)}: told in {issue['html_url']}")
    except urllib.error.HTTPError as error:
        if error.code == 410:
            print("::error title=Memora Radar::This repository has no issues, so read the summary of this run.")
        else:
            print(f"::error title=Memora Radar::There is something to check, and GitHub did not let me open an issue ({error.code}). "
                  "Add issues: write to the permissions of this workflow, or read the summary of this run.")
        return 1
    return 0


def start() -> int:
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request_target":
        raise radar.Stop("Use pull_request instead of pull_request_target.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as file:
        file.write(f"checkout={str(not (Path.cwd() / '.git').exists()).lower()}\n")
    return 0


def look() -> int:
    root = Path.cwd() / (os.environ.get("RADAR_FOLDER") or ".")
    if not root.is_dir():
        raise radar.Stop("There is no folder with that name here. Check working-directory.")
    only, issues, change = yes("REPORT_ONLY", "false"), yes("ISSUES", "true"), os.environ.get("GITHUB_EVENT_NAME") == "pull_request"
    if change and radar.git(root, "rev-parse", "--verify", "--quiet", "HEAD^2") is None:
        raise radar.Stop("The target branch is not here to compare with. In your actions/checkout step, add fetch-depth: 2 and leave ref out.")
    known = newest()
    found = radar.look(root, known, "HEAD^1" if change else "")
    print(radar.report(found, known))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as file:
            file.write(radar.markdown(found, known) + "\n")
    if not change:
        return tell(found, known) if issues else 0
    new = [x for x in found["results"] if x["state"] == radar.CHECK and x["new"]]
    folder = os.environ.get("RADAR_FOLDER") or "."
    for item in new:
        place = next((x for use in found["uses"] if use["package"] == item["package"] for x in use["places"]), None) or item["at"][0]
        place = place["file"]
        place = place if folder == "." else f"{folder.strip('/')}/{place}"
        print(f"::{'warning' if only else 'error'} file={escaped(place, True)},title=Memora Radar::{escaped(item['title'] + '. ' + item['why'] + ' ' + item['fix'])}")
    return int(bool(new) and not only)


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    try:
        return {"start": start, "look": look}[sys.argv[1]]()
    except radar.Stop as stop:
        print(f"::error title=Memora Radar::{escaped(str(stop))}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
