"""Can a script tell 'derivable from repo docs' entries from 'only in memory'? Score = max share of an
entry's keywords found in any single tracked doc/source file; compare with the audit labels."""
import json, sys, subprocess
from pathlib import Path
sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts"); import memory as M
L=[json.loads(l) for l in open("staleness.jsonl")]
S={}
for repo in ("skills","emukc","DopaManga","tobi"):
    for blk in open(f"sample-{repo}.md").read().split("### ")[1:]:
        head,body=blk.split("\n",1); S[head.split()[0]]=body.strip()
RP={"skills":"/Users/mg/github/skills","emukc":"/Users/mg/github/emukc","DopaManga":"/Users/mg/github/DopaManga","tobi":"/Users/mg/github/tobi"}
toks={}
for repo,rp in RP.items():
    fs=subprocess.run(["git","ls-files"],cwd=rp,capture_output=True,text=True).stdout.split("\n")
    d={}
    for f in fs:
        if not f or f.endswith("PROJECT_MEMORY.md") or "/evals/files/" in f or "vendor/" in f: continue
        if not f.endswith((".md",".py",".mjs",".js",".ts",".rs",".kt",".toml",".css",".json",".yml",".yaml",".sh")): continue
        p=Path(rp)/f
        try:
            if p.stat().st_size>600000: continue
            d[f]=M.tokens(p.read_text(encoding="utf-8",errors="replace"))
        except Exception: pass
    toks[repo]=d
rows=[]
for r in L:
    tk=M.tokens(S[r["id"]])
    best=max(((len(tk&t)/len(tk) if tk else 0,f) for f,t in toks[r["repo"]].items()),default=(0,""))
    rows.append((r["status"],best[0],best[1],r["id"]))
import statistics as st
for s in ("有效","可推出","过期","无法核对"):
    xs=sorted(x[1] for x in rows if x[0]==s); print(s,len(xs),"score p25/50/75:",[round(xs[int(p*(len(xs)-1))],2) for p in (.25,.5,.75)])
for th in (.3,.4,.5,.6,.7):
    tp=sum(x[0]=="可推出" and x[1]>=th for x in rows); fp=sum(x[0] in("有效","无法核对") and x[1]>=th for x in rows); fn=sum(x[0]=="可推出" and x[1]<th for x in rows)
    print(f"threshold {th}: flagged-derivable TP {tp} FP {fp} FN {fn} precision {tp/max(1,tp+fp):.0%} recall {tp/max(1,tp+fn):.0%}")
