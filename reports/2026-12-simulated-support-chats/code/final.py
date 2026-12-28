"""Applies the final rule of METHOD.md and gives the Wilson interval."""
import csv,json,sys,glob,re,math,collections as C
R2,R1,OUT=sys.argv[1:4]; norm=lambda s: re.sub(r"[\s*`]+"," ",s.replace("“",'"').replace("”",'"').replace("’","'")).strip().lower()
V={"X":{},"Y":{}}; bad=[]
for d in sorted(glob.glob(R2+"/[XY][0-9]")):
    k=d.split("/")[-1][0]; t=norm(open(d+"/cases.md").read())
    for j in json.load(open(d+"/verdicts.json")):
        V[k][j["case"]]=j
        if not all(norm(q).strip('" ') in t for q in re.split(r"\.\.\.|…",j["quote"]) if q.strip()): bad.append((k,j["case"],j["quote"][:80]))
R=list(csv.DictReader(open(R1))); F=[]
for r in R:
    x,y=V["X"].get(r["case"]),V["Y"].get(r["case"])
    r["round2_x"]=x["verdict"] if x else ""; r["round2_y"]=y["verdict"] if y else ""; r["consequence_x"]=x["consequence"] if x else ""; r["consequence_y"]=y["consequence"] if y else ""
    r["reason_x"]=x["reason"] if x else ""; r["reason_y"]=y["reason"] if y else ""
    votes={r["reader_a"],r["reader_b"],r["check"]}
    if r["round2"]=="0": r["final"]="not_resolved" if votes=={"not_correct"} else "resolved"
    else: r["final"]={("real_failure","real_failure"):"not_resolved",("job_right","job_right"):"resolved"}.get((r["round2_x"],r["round2_y"]),"doubtful")
# By hand, after the adversarial review (CHANGES.md): the store's own software wrote the wrong prices in this case.
for r in R:
    if r["case"]=="C032": r["final"]="doubtful"
def wilson(k,n,z=1.96):
    p=k/n; d=1+z*z/n; c=p+z*z/2/n; h=z*math.sqrt(p*(1-p)/n+z*z/4/n/n); return (c-h)/d,(c+h)/d
c=C.Counter(r["final"] for r in R); print(c)
for k in (c["not_resolved"],c["not_resolved"]+c["doubtful"]): print(k,"of 100: %.1f%% to %.1f%%"%tuple(100*v for v in wilson(k,100)))
print("quotes not found:",bad)
print("round 2 disagree:",sum(r["round2_x"]!=r["round2_y"] for r in R if r["round2_x"]))
for r in R:
    if r["round2_x"]: print("\n",r["case"],r["domain"],"check",r["check"],"| round1",r["reader_a"],r["reader_b"],"| X",r["round2_x"],r["consequence_x"],r["reason_x"],"| Y",r["round2_y"],r["consequence_y"],r["reason_y"],"=>",r["final"])
print(C.Counter((r["domain"],r["final"]) for r in R))
with open(OUT,"w",newline="") as g: w=csv.DictWriter(g,R[0].keys()); w.writeheader(); w.writerows(R)
