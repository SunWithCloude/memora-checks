"""Ask the same questions before and after the pgvector upgrade, on the same index.
usage: python run.py WORK INDEX BUILD [--dev]     INDEX is hnsw, ivf100 or ivf21; BUILD is 1 to 5. Not as root: Postgres refuses.

WORK holds pg-0.8.7 and pg-1.0.0 (setup.sh), corpus (make_corpus.py) and emb (embed.py). Writes WORK/out/INDEX/SETTING/FILTER/BUILD.jsonl."""
import collections, json, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np, psycopg

work, kind, build, dev = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], "--dev" in sys.argv
CREATE = {"hnsw": "USING hnsw (embedding vector_cosine_ops)", "ivf100": "USING ivfflat (embedding vector_cosine_ops)",
          "ivf21": "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 21)"}[kind]
OLD, NEW = {"hnsw": ("SET hnsw.iterative_scan = off", "SET hnsw.iterative_scan = strict_order"),
            "ivf100": ("SET ivfflat.probes = 1", "SET ivfflat.probes = 10"), "ivf21": ("SET ivfflat.probes = 1", "SET ivfflat.probes = 5")}[kind]
EXACT = "SET enable_indexscan = off"
FILTERS = ["none", "half", "tenth", "hundredth", "article"]
read = lambda n: [json.loads(l) for l in open(work / "corpus" / f"{n}.jsonl", encoding="utf-8")]
docs, questions = read("docs"), read("questions")
if dev: docs = docs[:2067]
vec = lambda row: "[" + ",".join(map(str, row)) + "]"   # shortest text that gives back the same float32
D, Q = np.load(work / "emb/docs.npy"), [vec(q) for q in np.load(work / "emb/questions.npy")]
name = f"{kind}{'-dev' if dev else ''}"
data, sock, out = work / "data" / f"{name}-{build}", tempfile.mkdtemp(prefix="pgv-"), work / "out" / name   # sockets need a short path
data.parent.mkdir(parents=True, exist_ok=True); shutil.rmtree(data, ignore_errors=True)
said = {}

def ctl(version, *args): subprocess.run([work / f"pg-{version}/bin/pg_ctl", "-D", data, "-w", "-l", f"{data}.log", *args], check=True, stdout=subprocess.DEVNULL)
def start(version): ctl(version, "-o", f"-k {sock} -c listen_addresses=''", "start")
def connect(): return psycopg.connect(host=sock, dbname="postgres", user="study", autocommit=True, cursor_factory=psycopg.ClientCursor)

def ask(setting, filters=FILTERS, limit=10, switch=None):
    with connect() as db:   # a new connection: every setting at its default, except the one switched
        db.execute("SELECT '[1]'::vector")   # loads the library, so its settings exist
        if switch: db.execute(switch)
        for f in filters:
            where = "" if f == "none" else f"WHERE {f} = %s "
            sql = f"SELECT id FROM docs {where}ORDER BY embedding <=> %s LIMIT {limit}"
            rows, plans = [], collections.Counter()
            for q, v in zip(questions, Q):
                args = ([] if f == "none" else [q[f]]) + [v]
                plan = db.execute("EXPLAIN (FORMAT JSON) " + sql, args).fetchone()[0][0]["Plan"]
                while "Plans" in plan: plan = plan["Plans"][0]
                plans[plan["Node Type"] + (" on " + plan["Index Name"] if "Index Name" in plan else "")] += 1
                rows.append({"id": q["id"], "question": q["question"], "relevant": q["relevant"], "retrieved": [r[0] for r in db.execute(sql, args)]})
            folder = out / setting / (f if limit == 10 else f"{f}-limit{limit}"); folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{build}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
            hit = sum(r["relevant"][0] in r["retrieved"][:5 if limit == 10 else limit] for r in rows)
            short = sum(len(r["retrieved"]) < limit for r in rows)
            said[f"{setting}/{folder.name}"] = {"hit": hit, "short": short, "plans": dict(plans)}
            print(f"{name} {build} {setting:>16} {folder.name:>14}  {hit} of {len(rows)}  short lists {short:>3}  {dict(plans)}", flush=True)

def everything(version, switch):
    ask(version); ask(f"{version}-switched", switch=switch); ask(version, ["none"], 100)
    if build == "1": ask(f"{version}-exact", switch=EXACT)
    with connect() as db:
        for f in FILTERS[1:]: db.execute(f"CREATE INDEX by_{f} ON docs ({f})")
        db.execute("ANALYZE docs")
    ask(f"{version}-btree", FILTERS[1:])
    with connect() as db:
        for f in FILTERS[1:]: db.execute(f"DROP INDEX by_{f}")

subprocess.run([work / "pg-0.8.7/bin/initdb", "-D", data, "-U", "study", "-E", "UTF8", "--locale=C", "-A", "trust"], check=True, stdout=subprocess.DEVNULL)
start("0.8.7")
try:
    with connect() as db:
        db.execute("CREATE EXTENSION vector")
        db.execute("CREATE TABLE docs (id text PRIMARY KEY, article text, half int, tenth int, hundredth int, body text, embedding vector(384))")
        with db.cursor().copy("COPY docs FROM STDIN") as copy:
            for d, v in zip(docs, D): copy.write_row((d["id"], d["article"], d["half"], d["tenth"], d["hundredth"], d["text"], vec(v)))
        t = time.time(); db.execute(f"CREATE INDEX by_vector ON docs {CREATE}"); print(name, build, "index", round(time.time() - t, 1), "s", flush=True)
        db.execute("VACUUM ANALYZE docs")
    everything("0.8.7", NEW)
    ctl("0.8.7", "stop"); start("1.0.0")
    with connect() as db:
        db.execute("ALTER EXTENSION vector UPDATE")
        said["extension"] = db.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        db.execute("SELECT '[1]'::vector")
        said["settings"] = [r for r in db.execute("SELECT name, setting, boot_val FROM pg_settings WHERE name LIKE 'hnsw.%' OR name LIKE 'ivfflat.%' ORDER BY 1")]
    everything("1.0.0", OLD)
    with connect() as db: db.execute("REINDEX INDEX by_vector"); db.execute("ANALYZE docs")
    ask("1.0.0-rebuilt")
finally:
    subprocess.run([work / "pg-1.0.0/bin/pg_ctl", "-D", data, "-w", "-m", "fast", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
(out / f"summary-{build}.json").write_text(json.dumps(said, indent=1))
shutil.rmtree(data); shutil.rmtree(sock)
