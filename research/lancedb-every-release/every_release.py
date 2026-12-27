"""Ask the same questions to every LanceDB release. Needs uv, Python 3.11 and Linux on x86.
usage: python every_release.py WORK [VERSION ...]

WORK/built/squad-en comes from the two-year report: its scripts/get_data.sh and scripts/make_data.py.
Each release is installed as of one day after its own date, in its own environment, and run three times
with the report's scripts/run.py, unchanged. Runs go to WORK/out/VERSION/1.jsonl to 3.jsonl."""
import datetime as dt, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE.parents[1] / "reports/2026-12-two-year-upgrade/scripts/run.py"
work, only = Path(sys.argv[1]).resolve(), sys.argv[2:]
DEFAULT = "import inspect, lancedb.table as t; print(inspect.signature(t.LanceTable.create_fts_index).parameters['use_tantivy'].default)"

for line in (HERE / "versions.txt").read_text().splitlines():
    version, released = line.split()
    if only and version not in only: continue
    env, python = work / "env" / version, work / "env" / version / "bin/python"
    limit = (dt.datetime.fromisoformat(released.replace("Z", "+00:00")) + dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    def install(*names):
        return subprocess.run(["uv", "pip", "install", "-q", "--exclude-newer", limit, *names], env={**os.environ, "VIRTUAL_ENV": str(env)}).returncode
    if not python.exists():
        subprocess.run(["uv", "venv", "-q", "-p", "3.11", str(env)], check=True)
        if install(f"lancedb=={version}", "pandas"): print(version, "cannot be installed"); continue
        needs = subprocess.run([python, "-W", "ignore", "-c", DEFAULT], capture_output=True, text=True).stdout.strip()
        # up to 0.23.0 text search used tantivy by default, and asked for pylance too; 0.21.0 does not import without it
        if needs != "False" and install("tantivy", "pylance"): print(version, "cannot add tantivy"); continue
    for n in "123":
        subprocess.run([python, "-W", "ignore", RUN, "lancedb", work / "built/squad-en", work / "out" / version / f"{n}.jsonl"])
