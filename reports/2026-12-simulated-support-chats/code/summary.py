"""Tables from count.py's CSV: share that looked resolved, share of those that failed the check, bootstrap by task."""
import csv,sys,random,collections as C
R=list(csv.DictReader(open(sys.argv[1]))); N=int(sys.argv[2]) if len(sys.argv)>2 else 10000
def boot(rows,seed=20261227):
    T=C.defaultdict(lambda:[0,0])
    for r in rows: t=T[(r["domain"],r["task"])]; t[0]+=1; t[1]+=r["check_pass"]=="0"
    T=list(T.values()); rnd=random.Random(seed); V=[]
    for _ in range(N):
        s=rnd.choices(T,k=len(T)); n=sum(a for a,_ in s); V.append(sum(b for _,b in s)/n)
    V.sort(); return V[int(.025*N)],V[int(.975*N)]
def line(name,rows):
    L=[r for r in rows if r["looked_resolved"]=="1"]; f=sum(r["check_pass"]=="0" for r in L); a,b=boot(L)
    print(f"{name}: {len(rows)} conversations, {len(L)} looked resolved ({len(L)/len(rows):.1%}); {f} of those failed the check = {f/len(L):.1%} (95% {a:.1%} to {b:.1%}); unscored {sum(r['check_pass']=='' for r in L)}")
line("ALL",R)
for d in sorted({r["domain"] for r in R}): line(d,[r for r in R if r["domain"]==d])
S=sorted((sum(r["check_pass"]=="0" for r in L)/len(L),s) for s in {r["setup"] for r in R} for L in [[r for r in R if r["setup"]==s and r["looked_resolved"]=="1"]])
print("agent setups, lowest and highest:",f"{S[0][0]:.1%}",f"{S[-1][0]:.1%}")
line("ended with thanks",[r for r in R if r["thanks"]=="1"])
F=[r for r in R if r["check_pass"]=="0"]; print("of all failures, share that looked resolved:",f"{sum(r['looked_resolved']=='1' for r in F)/len(F):.1%}",len(F))
