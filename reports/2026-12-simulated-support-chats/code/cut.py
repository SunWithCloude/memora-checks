"""Rule 5, added after round 1 (see CHANGES.md): the customer left with nothing pending.
Marks as pending any conversation whose last customer message approves something, asks for something, has a question or says the problem goes on,
or whose last agent message asked for a go-ahead. Applied the same way to conversations that pass and that fail the check. Meant to exclude too much rather than too little."""
import csv,sys,re,os,concurrent.futures as cf
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from count import load
ASK=re.compile(r"confirm|proceed|shall i\b|should i\b|would you like (me )?to|do you want (me )?to|want me to|\breply\b|yes/no|\(yes|is (this|that) (correct|right)|does (this|that|everything|it) (all )?look|which (one|option|payment|item|order)|the reason|reason for|because:|let me know (which|if you|how you|what|when you're ready)|tell me",re.I)
CLOSE=re.compile(r"anything else|any other (question|request|issue|change)|else (i|we) can|else today|something else",re.I)
REQUEST=re.compile(r"\bplease\b(?! (don.t|do not|leave|keep))|\bgo ahead\b|\bproceed\b|\b(can|could|will|would) you\b|\blet.s\b|\bi.d like\b|\bi want\b|\bsend me\b|\bmake sure\b|\bjust confirm\b|\bcancel (it|the|both|order|#|\*)|^\W*(yes|yep|yeah|yup|sure|i confirm|confirmed|correct)\b",re.I)
STILL=re.compile(r"\bstill (won.t|not|doesn.t|can.t|isn.t|fail|says|no\b|getting|have no)",re.I)
NO=re.compile(r"^\W*(no\b|nope|nothing|that.s (all|everything|it)|thanks|thank you|perfect|great|got it|all set|i.m all set)",re.I)
def pending(p):
    M=load(p)["messages"]; u=max((i for i,m in enumerate(M) if m["role"]=="user"),default=None)
    if u is None: return "none","",""
    a=next((m["content"] for m in reversed(M[:u]) if m["role"]=="assistant" and (m.get("content") or "").strip()),"").strip()
    c=(M[u].get("content") or "").replace("###STOP###","").strip(); tail=a[-350:]
    asks=bool(ASK.search(tail)) and not CLOSE.search(a[-200:])
    why="question" if "?" in c else "still" if STILL.search(c) else "request" if REQUEST.search(c) else "ask-unanswered" if asks and not NO.search(c) else ""
    return why,a,c
if __name__=="__main__":
    F,A,OUT=sys.argv[1:4]; R=list(csv.DictReader(open(A)))
    with cf.ProcessPoolExecutor(4) as ex: K=list(ex.map(pending,[f"{F}/{r['setup']}/trajectories/{r['domain']}/simulations/{r['id']}.json" for r in R],chunksize=64))
    for r,k in zip(R,K): r["looked_resolved_v1"]=r["looked_resolved"]; r["pending"]=k[0]; r["looked_resolved"]=int(r["looked_resolved"]=="1" and not k[0])
    with open(OUT,"w",newline="") as g: w=csv.DictWriter(g,R[0].keys()); w.writeheader(); w.writerows(R)
    import collections as C
    print(C.Counter((r["pending"],"pass" if r["check_pass"]=="1" else "fail") for r in R if r["looked_resolved_v1"]=="1"))
