import json, statistics as st, time
R = json.load(open("/tmp/mem-study/lifecycle.json"))
def q(xs,p):
    xs=sorted(xs); return xs[min(len(xs)-1,int(p*len(xs)))] if xs else float('nan')
dead=[d for x in R for d in x["dead_life_days"]]; alive=[d for x in R for d in x["alive_age_days"]]
rw=[r for x in R for r in x["rewrites"]]
print("repos",len(R),"versions",sum(x["commits"] for x in R),"entries",len(rw),"alive",len(alive),"dead",len(dead))
print("dead life days p25/50/75/90", [round(q(dead,p),1) for p in (.25,.5,.75,.9)])
print("alive age days p25/50/75/90", [round(q(alive,p),1) for p in (.25,.5,.75,.9)])
print("rewrites: 0 =",sum(r==0 for r in rw)/len(rw), "1 =",sum(r==1 for r in rw)/len(rw),">=2",sum(r>=2 for r in rw)/len(rw),"max",max(rw))
f={}
for x in R:
    for k,v in x["fates"].items(): f[k]=f.get(k,0)+v
print("fates",f)
# after gate date 2026-11-17: declared vs undeclared deaths
G=time.mktime((2026,11,18,0,0,0,0,0,0))
for x in R:
    post=[d for d in x["dead_entries"] if d["died"]>=G]
    if post:
        dec=sum(d["fate"]!="未声明" and d["fate"] is not None and not str(d["fate"]).startswith("合并") for d in post)
        print(f"  post-gate {x['repo']:26} gone {len(post):4} declared {dec:4}", {k:sum(1 for d in post if d['fate']==k) for k in {d['fate'] for d in post}})
ab=[b for x in R for b in x["alive_bytes"]]
print("alive entry bytes p50/p90/max",q(ab,.5),q(ab,.9),max(ab))
near=[x for x in R if x["pct_ge90"]>=.3]
print("repos ≥30% versions ≥90% cap:",[(x["repo"],x["pct_ge90"]) for x in near])
print("repos by bytes_now: <8k",sum(x["bytes_now"]<8000 for x in R),"8-16k",sum(8000<=x["bytes_now"]<16000 for x in R),"16-24k",sum(16000<=x["bytes_now"]<=24000 for x in R),">24k",sum(x["bytes_now"]>24000 for x in R))
# section bytes for skills
s=[x for x in R if x["repo"]=="skills"][0]; print("skills secbytes",s["secbytes"], "alive ages p50",q(s["alive_age_days"],.5))
# growth: bytes per week skills
sz=s["sizes"]; print("skills growth bytes/day",(sz[-1][1]-sz[0][1])/((sz[-1][0]-sz[0][0])/86400))
# deaths clustered at cap? fraction of deaths occurring in commits where prev size>=90% cap
