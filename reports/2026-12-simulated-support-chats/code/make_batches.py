"""Writes the blind reading batches for round 1. No check result, no agent name."""
import json,gzip,csv,os,sys,collections
def load(p):
    b=open(p,"rb").read(); return json.loads(gzip.decompress(b) if b[:2]==b"\x1f\x8b" else b)
def render(d):
    L=[]
    for i,m in enumerate(d["messages"],1):
        who={"assistant":"AGENT","user":"CUSTOMER","tool":"SYSTEM RESULT"}.get(m["role"],m["role"])
        c=(m.get("content") or "").replace("###STOP###","[the customer ends the conversation]").strip()
        if c: L.append(f"[{i:02d}] {who}: {c}")
        for t in m.get("tool_calls") or []: L.append(f"[{i:02d}] {who} ACTION: {t['name']} {json.dumps(t['arguments'],ensure_ascii=False)}")
        for t in m.get("tool_messages") or []: L.append(f"[{i:02d}] SYSTEM RESULT: {t.get('content')}")
    return "\n".join(L)
if __name__=="__main__":
    F,S,OUT=sys.argv[1:4]
    G=collections.defaultdict(list); pol={}
    for r in csv.DictReader(open(S)):
        d=load(f"{F}/{r['setup']}/trajectories/{r['domain']}/simulations/{r['id']}.json"); G[r["domain"]].append((r["case"],render(d))); q=load(f"{F}/{r['setup']}/trajectories/{r['domain']}/results.json")["info"]["environment_info"]["policy"]; pol.setdefault(r["domain"],q)
        if q!=pol[r["domain"]]: print("policy differs",r["case"])
    N={"airline":1,"retail":4,"telecom":3}; b=0
    for dom,cs in G.items():
        for k in range(N[dom]):
            b+=1; part=cs[k::N[dom]]
            for reader in "AB":
                o=f"{OUT}/{reader}{b}"; os.makedirs(o,exist_ok=True)
                open(o+"/policy.md","w").write(pol[dom]); q=part if reader=="A" else part[::-1]
                open(o+"/conversations.md","w").write("\n\n".join(f"===== CASE {c} =====\n{t}" for c,t in q))
                open(o+"/instructions.md","w").write(open(os.path.dirname(os.path.abspath(__file__))+"/../method/reader-round1.md").read())
            print(b,dom,len(part),sum(len(t) for _,t in part))
