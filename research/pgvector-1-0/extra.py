"""What the upgrade costs in time, a filter by distance, and why HNSW still misses some with a narrow filter.
usage: python extra.py WORK INDEX     Not as root. Run it alone: it measures time. Same build and questions as run.py."""
import json, shutil, statistics, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np, psycopg

work, kind = Path(sys.argv[1]).resolve(), sys.argv[2]
CREATE = {"hnsw": "USING hnsw (embedding vector_cosine_ops)", "ivf100": "USING ivfflat (embedding vector_cosine_ops)",
          "ivf21": "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 21)"}[kind]
read = lambda n: [json.loads(l) for l in open(work / "corpus" / f"{n}.jsonl", encoding="utf-8")]
docs, questions = read("docs"), read("questions")
vec = lambda row: "[" + ",".join(map(str, row)) + "]"
D, Q = np.load(work / "emb/docs.npy"), [vec(q) for q in np.load(work / "emb/questions.npy")]
data, sock = work / "data" / f"extra-{kind}", tempfile.mkdtemp(prefix="pgv-")   # sockets need a short path
data.parent.mkdir(parents=True, exist_ok=True); shutil.rmtree(data, ignore_errors=True)

def ctl(version, *args): subprocess.run([work / f"pg-{version}/bin/pg_ctl", "-D", data, "-w", "-l", f"{data}.log", *args], check=True, stdout=subprocess.DEVNULL)
def start(version): ctl(version, "-o", f"-k {sock} -c listen_addresses=''", "start")
def connect(): return psycopg.connect(host=sock, dbname="postgres", user="study", autocommit=True, cursor_factory=psycopg.ClientCursor)

def measure(label, f, settings=(), passes=3, near=None, cte=False):
    where = "" if f == "none" else f"WHERE {f} = %s "
    if near: where = f"WHERE embedding <=> %s < {near} "
    sql = f"SELECT id FROM docs {where}ORDER BY embedding <=> %s LIMIT 10"
    if cte: sql = f"WITH near AS MATERIALIZED (SELECT id, embedding <=> %s AS distance FROM docs ORDER BY distance LIMIT 10) SELECT id FROM near WHERE distance < {near} ORDER BY distance"
    with connect() as db:
        db.execute("SELECT '[1]'::vector")
        for s in settings: db.execute(s)
        ms, lists = [], []
        for n in range(passes + 1):   # the first pass warms the cache and is not counted
            hit = short = 0; lists = []
            for q, v in zip(questions, Q):
                args = ([] if cte else [v] if near else [] if f == "none" else [q[f]]) + [v]
                t = time.perf_counter(); got = [r[0] for r in db.execute(sql, args)]; t = (time.perf_counter() - t) * 1000
                if n: ms.append(t)
                lists.append(got); hit += q["relevant"][0] in got[:5]; short += len(got) < 10
    ms.sort()
    print(f"{kind:>6} {label:>42} {f if not near else 'distance < ' + str(near):>14}  {hit} of 300  short lists {short:>3}  median {statistics.median(ms):6.2f} ms  95% under {ms[int(len(ms) * .95)]:7.2f} ms", flush=True)
    return lists

subprocess.run([work / "pg-0.8.7/bin/initdb", "-D", data, "-U", "study", "-E", "UTF8", "--locale=C", "-A", "trust"], check=True, stdout=subprocess.DEVNULL)
start("0.8.7")
try:
    with connect() as db:
        db.execute("CREATE EXTENSION vector")
        db.execute("CREATE TABLE docs (id text PRIMARY KEY, article text, half int, tenth int, hundredth int, body text, embedding vector(384))")
        with db.cursor().copy("COPY docs FROM STDIN") as copy:
            for d, v in zip(docs, D): copy.write_row((d["id"], d["article"], d["half"], d["tenth"], d["hundredth"], d["text"], vec(v)))
        db.execute(f"CREATE INDEX by_vector ON docs {CREATE}"); db.execute("VACUUM ANALYZE docs")
    near = {}
    for version in ("0.8.7", "1.0.0"):
        if version == "1.0.0":
            ctl("0.8.7", "stop"); start("1.0.0")
            with connect() as db: db.execute("ALTER EXTENSION vector UPDATE")
        for f in ("none", "half", "tenth", "hundredth", "article"): measure(version, f)
        measure(version + ", exact", "none", ["SET enable_indexscan = off"], 1)
        if kind == "hnsw": near[version] = measure(version, "none", passes=1, near=0.4)
    if kind == "hnsw":
        print("filter by distance, same rows in both versions:", sum(a == b for a, b in zip(near["0.8.7"], near["1.0.0"])), "of 300")
        measure("1.0.0, iterative_scan off", "none", ["SET hnsw.iterative_scan = off"], 1, near=0.4)
        cte = measure("1.0.0, README's materialized CTE", "none", (), 1, near=0.4, cte=True)
        print("the CTE, same rows as 0.8.7:", sum(a == b for a, b in zip(near["0.8.7"], cte)), "of 300")
        for label, s in (("max_scan_tuples 1000000", ["SET hnsw.max_scan_tuples = 1000000"]), ("scan_mem_multiplier 8", ["SET hnsw.scan_mem_multiplier = 8"]),
                         ("both", ["SET hnsw.max_scan_tuples = 1000000", "SET hnsw.scan_mem_multiplier = 8"]), ("relaxed_order", ["SET hnsw.iterative_scan = relaxed_order"]),
                         ("ef_search 200", ["SET hnsw.ef_search = 200"])):
            for f in ("tenth", "hundredth"): measure("1.0.0, " + label, f, s, 1)
        with connect() as db: db.execute("CREATE INDEX ON docs (hundredth)"); db.execute("ANALYZE docs")
        measure("1.0.0, index on the filter column", "hundredth", passes=1)
finally:
    subprocess.run([work / "pg-1.0.0/bin/pg_ctl", "-D", data, "-w", "-m", "fast", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
shutil.rmtree(data); shutil.rmtree(sock)
