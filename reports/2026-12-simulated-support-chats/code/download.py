"""Lists and downloads the public trajectories of the eight standard tau2-bench v1.0.1 submissions that cover airline, retail and telecom."""
import re,sys,os,urllib.request,urllib.parse,concurrent.futures as cf
OUT=sys.argv[1]; B="https://sierra-tau-bench-public.s3.us-west-2.amazonaws.com/"
SUBS="claude-opus-4-5_sierra_2026-02-26 claude-sonnet-4-5_sierra_2026-02-26 gpt-5-2_sierra_2026-02-26 gpt-5-2-none_sierra_2026-02-26 glm-5-think_sierra_2026-03-02 qwen3.5-397b-a17b-think_sierra_2026-03-02 gemini-3-flash_sierra_2026-03-02 gemini-3-pro_sierra_2026-03-02".split()
def get(u):
    for i in range(4):
        try: return urllib.request.urlopen(u,timeout=40).read()
        except Exception as e: err=e
    raise err
def listar(p):
    ks=[];tok=None
    while True:
        u=B+"?list-type=2&prefix="+urllib.parse.quote(p)+("&continuation-token="+urllib.parse.quote(tok,safe="") if tok else "")
        x=get(u).decode(); ks+=re.findall(r"<Key>(.*?)</Key>",x)
        m=re.search(r"<NextContinuationToken>(.*?)</Next",x)
        if not m: return ks
        tok=m.group(1)
def bajar(k):
    f=os.path.join(OUT,k.replace("submissions/",""))
    if os.path.exists(f): return 0
    os.makedirs(os.path.dirname(f),exist_ok=True)
    d=get(B+urllib.parse.quote(k)); open(f+".p","wb").write(d); os.replace(f+".p",f); return len(d)
with cf.ThreadPoolExecutor(32) as ex:
    ks=[k for l in ex.map(listar,[f"submissions/{s}/trajectories/{d}/" for s in SUBS for d in("airline","retail","telecom")]) for k in l if k.endswith(".json")]
    print(len(ks),flush=True); print(sum(ex.map(bajar,ks))/1e6,"MB")
