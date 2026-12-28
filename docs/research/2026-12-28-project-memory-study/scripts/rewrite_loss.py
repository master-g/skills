"""History replay: what do in-place rewrites of append-section entries lose?
For every rewrite (old -> new) across all repos: length ratio, share of old identifiers/numbers kept,
whether the reason clause ('因为/原因/（…）/来源') survived."""
import sys, subprocess, re, json, statistics as st
from pathlib import Path
sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts")
import memory as M
def git(repo,*a): return subprocess.run(["git",*a],cwd=repo,capture_output=True,text=True,errors="replace").stdout
IDENT=re.compile(r"`[^`]+`|[A-Za-z_][\w./:-]{3,}|\d+(?:\.\d+)?%?")
SRC=re.compile(r"来源|见 |docs/|plans/|证据|source|see ", re.I)
WHY=re.compile(r"因为|原因|所以|否则|because|since ", re.I)
rows=[]
for repo in sys.argv[1:]:
    commits=git(repo,"log","--format=%h","--reverse","--","PROJECT_MEMORY.md").split()
    prev=None
    for c in commits:
        cur=git(repo,"show",f"{c}:PROJECT_MEMORY.md")
        if prev and cur.strip():
            try: rw,_=M.diff_entries(prev,cur)
            except Exception: rw=[]
            for old,new,r in rw:
                oi=set(IDENT.findall(M.DATE_PREFIX_RE.sub("",old))); ni=set(IDENT.findall(M.DATE_PREFIX_RE.sub("",new)))
                rows.append({"repo":Path(repo).name,"sim":r,"len":len(new)/len(old),"kept":len(oi&ni)/len(oi) if oi else 1,
                             "src_lost":bool(SRC.search(old)) and not SRC.search(new),"why_lost":bool(WHY.search(old)) and not WHY.search(new),
                             "had_src":bool(SRC.search(old)),"had_why":bool(WHY.search(old)),"old":old,"new":new})
        if cur.strip(): prev=cur
n=len(rows); print("rewrites:",n)
q=lambda xs,p: sorted(xs)[int(p*(len(xs)-1))]
print("length ratio p10/50/90:",[round(q([r['len'] for r in rows],p),2) for p in (.1,.5,.9)])
print("identifiers+numbers kept p10/25/50:",[round(q([r['kept'] for r in rows],p),2) for p in (.1,.25,.5)])
print("rewrites keeping <50% of old identifiers:",sum(r['kept']<.5 for r in rows),f"({sum(r['kept']<.5 for r in rows)/n:.0%})")
print("shrunk >30%:",sum(r['len']<.7 for r in rows),f"({sum(r['len']<.7 for r in rows)/n:.0%})","grew >30%:",sum(r['len']>1.3 for r in rows))
hs=[r for r in rows if r['had_src']]; hw=[r for r in rows if r['had_why']]
print(f"source pointer lost: {sum(r['src_lost'] for r in hs)}/{len(hs)}; reason word lost: {sum(r['why_lost'] for r in hw)}/{len(hw)}")
json.dump(rows,open("/tmp/mem-study/rewrites.json","w"),ensure_ascii=False)
import random; random.seed(7)
for r in random.sample([r for r in rows if r['kept']<.5],4):
    print("\nOLD:",r['old'][:260].replace("\n"," ")); print("NEW:",r['new'][:260].replace("\n"," "))
