"""Counts, for every conversation, whether it looked resolved and whether the benchmark's own check passed. Usage: count.py DATA_DIR OUT.csv domain[,domain]"""
import json,gzip,glob,os,re,sys,csv
def load(p):
    b=open(p,"rb").read(); return json.loads(gzip.decompress(b) if b[:2]==b"\x1f\x8b" else b)
PERSON=r"(human|live|real)\s+(agent|person|representative|rep|being|operator|support)|\b(a|the|to|with)\s+(human|supervisor|manager|representative|real person|person)\b|someone (else|from your team|higher)|another (agent|representative|person)|speak (to|with) (someone|somebody)|talk (to|with) (someone|somebody)|escalate|transfer me|connect me"
ASK=re.compile(PERSON,re.I); THANKS=re.compile(r"\b(thank|thanks|appreciate|great|perfect)\b|thank you",re.I)
def row(p,setup,domain):
    d=load(p); M=d["messages"]; U=[m.get("content") or "" for m in M if m["role"]=="user"]
    first=next((i for i,m in enumerate(M) if m["role"]=="user"),None)
    last=U[-1] if U else ""
    stop=d["termination_reason"]=="user_stop" and "###STOP###" in last and "###TRANSFER###" not in last and "###OUT-OF-SCOPE###" not in last
    transfer=any("transfer_to_human" in t["name"] for m in M if m["role"]=="assistant" for t in (m.get("tool_calls") or []))
    asked=any(ASK.search(u) for u in U)
    answered=first is not None and any(m["role"]=="assistant" and (m.get("content") or "").strip() for m in M[first+1:])
    r=(d.get("reward_info") or {}); w=r.get("reward")
    return dict(setup=setup,domain=domain,task=d["task_id"],trial=d["trial"],id=d["id"],end=d["termination_reason"],customer_stop=int(stop),transfer=int(transfer),asked_person=int(asked),answered=int(answered),
        looked_resolved=int(stop and not transfer and not asked and answered),check_pass="" if w is None else int(w>=1),thanks=int(bool(THANKS.search(last.replace("###STOP###","")) or (len(U)>1 and THANKS.search(U[-2])))))
if __name__=="__main__":
    import concurrent.futures as cf
    D,out,doms=sys.argv[1:4]; J=[(p,p.split(os.sep)[-5],dom) for dom in doms.split(",") for p in sorted(glob.glob(f"{D}/*/trajectories/{dom}/simulations/*.json"))]
    with cf.ProcessPoolExecutor(4) as ex: R=list(ex.map(row,*zip(*J),chunksize=64))
    with open(out,"w",newline="") as g:
        w=csv.DictWriter(g,R[0].keys()); w.writeheader(); w.writerows(R)
    print(len(R),"conversations written")
