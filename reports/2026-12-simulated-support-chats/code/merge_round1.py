"""Joins the two blind readings with the check, verifies that quotes exist, lists what goes to round 2."""
import json,csv,sys,glob,re,collections as C
LE,S,A,OUT=sys.argv[1:5]
norm=lambda s: re.sub(r"[\s*`]+"," ",s.replace("“",'"').replace("”",'"').replace("’","'")).strip().lower()
V={"A":{},"B":{}}; bad=[]
for d in sorted(glob.glob(LE+"/[AB][0-9]*")):
    k=d.split("/")[-1][0]; txt={c:norm(t) for c,t in re.findall(r"===== CASE (C\d+) =====\n(.*?)(?=\n\n===== CASE|\Z)",open(d+"/conversations.md").read(),re.S)}
    J=json.load(open(d+"/verdicts.json")); assert {j["case"] for j in J}==set(txt),d
    for j in J:
        V[k][j["case"]]=j
        parts=[norm(q) for q in re.split(r"\.\.\.|…| / ",j["quote"]) if q.strip()]
        if not all(q.strip('" ') in txt[j["case"]] for q in parts): bad.append((k,j["case"],j["quote"][:90]))
chk={r["id"]:r["check_pass"] for r in csv.DictReader(open(A))}
rows=[]
for r in csv.DictReader(open(S)):
    a,b=V["A"][r["case"]],V["B"][r["case"]]; c="correct" if chk[r["id"]]=="1" else "not_correct"
    rows.append(dict(r,reader_a=a["verdict"],reader_b=b["verdict"],check=c,round2=int(len({a["verdict"],b["verdict"],c})>1),kinds_a="|".join(a["kinds"]),kinds_b="|".join(b["kinds"]),reason_a=a["reason"],quote_a=a["quote"],line_a=a["line"],reason_b=b["reason"],quote_b=b["quote"],line_b=b["line"],note_a=a.get("note",""),note_b=b.get("note","")))
with open(OUT,"w",newline="") as g: w=csv.DictWriter(g,rows[0].keys()); w.writeheader(); w.writerows(rows)
print("quotes not found:",bad); print(C.Counter((r["reader_a"],r["reader_b"],r["check"]) for r in rows)); print("readers disagree",sum(r["reader_a"]!=r["reader_b"] for r in rows),"round2",sum(r["round2"] for r in rows))
for r in rows:
    if r["round2"] or r["check"]=="not_correct": print("\n",r["case"],r["domain"],r["task"],"| A",r["reader_a"],r["kinds_a"],r["reason_a"],"| B",r["reader_b"],r["kinds_b"],r["reason_b"],"| CHECK",r["check"])
