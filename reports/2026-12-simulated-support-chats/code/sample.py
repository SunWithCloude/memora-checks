"""Draws the 100: shuffle everything that looked resolved, keep the first conversation of each new task. Does not read check_pass."""
import csv,random,sys
R=sorted((r for r in csv.DictReader(open(sys.argv[1])) if r["looked_resolved"]=="1"),key=lambda r:(r["setup"],r["domain"],r["id"]))
random.Random(20261227).shuffle(R); seen=set(); out=[]
for r in R:
    k=(r["domain"],r["task"])
    if k in seen: continue
    seen.add(k); out.append(r)
    if len(out)==100: break
with open(sys.argv[2],"w",newline="") as g:
    w=csv.writer(g); w.writerow(["case","setup","domain","task","trial","id"])
    for i,r in enumerate(out,1): w.writerow([f"C{i:03d}",r["setup"],r["domain"],r["task"],r["trial"],r["id"]])
print(len(out))
