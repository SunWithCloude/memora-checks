"""Round 2 packages: every conversation without full agreement, the unanimous failures, and as many unanimous passes as controls (6). No round 1 answers inside."""
import csv,json,os,sys,random
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from make_batches import render,load
F,R1,OUT=sys.argv[1:4]; R=list(csv.DictReader(open(R1)))
sel=[r for r in R if r["round2"]=="1" or r["check"]=="not_correct"]; ctl=random.Random(20261227).sample([r for r in R if r not in sel],6)
pk=sel+ctl; random.Random(1).shuffle(pk); half=[pk[::2],pk[1::2]]
print(len(sel),"cases +",len(ctl),"controls:",[r["case"] for r in ctl])
def block(r):
    b=f"{F}/{r['setup']}/trajectories/{r['domain']}"; d=load(f"{b}/simulations/{r['id']}.json"); t=next(t for t in load(b+"/results.json")["tasks"] if t["id"]==r["task"]); ri=d["reward_info"]
    acts=[dict(action=a["action"]["name"],arguments=a["action"]["arguments"],done=a["action_match"]) for a in ri.get("action_checks") or []]
    exp=dict(passed=ri["reward"]>=1,basis=ri["reward_basis"],final_records_match=(ri.get("db_check") or {}).get("db_match"),expected_actions=acts,expected_statements=[dict(s=n["nl_assertion"],met=n["met"]) for n in ri.get("nl_assertions") or []]+[dict(s=n["info"],met=n["met"]) for n in ri.get("communicate_checks") or []],phone_state=[dict(s=e["env_assertion"]["func_name"],met=e["met"]) for e in ri.get("env_assertions") or []])
    return f"===== CASE {r['case']} (policy-{r['domain']}.md) =====\n--- CONVERSATION\n{render(d)}\n--- CUSTOMER SCENARIO\n{json.dumps(t['user_scenario']['instructions'],ensure_ascii=False,indent=1)}\n--- AUTOMATIC CHECK\n{json.dumps(exp,ensure_ascii=False)}"
for reader in "XY":
    for k,h in enumerate(half,1):
        o=f"{OUT}/{reader}{k}"; os.makedirs(o,exist_ok=True); q=h if reader=="X" else h[::-1]
        open(o+"/cases.md","w").write("\n\n".join(map(block,q))); open(o+"/instructions.md","w").write(open(os.path.dirname(os.path.abspath(__file__))+"/../method/reader-round2.md").read())
        for dom in {r["domain"] for r in q}:
            s=next(r for r in R if r["domain"]==dom); open(f"{o}/policy-{dom}.md","w").write(load(f"{F}/{s['setup']}/trajectories/{dom}/results.json")["info"]["environment_info"]["policy"])
        print(o,len(q),os.path.getsize(o+"/cases.md"))
