import json, sys, subprocess, re, time
sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts")
import memory as M
R = json.load(open("/tmp/mem-study/lifecycle.json"))
# 1) cap sweep: share of versions over each cap; share of repos whose current file would be over
print("cap    versions>cap  repos_now>cap  repos_ever>cap")
allb=[b for x in R for _,b in x["sizes"]]
for cap in (8000,12000,16000,24000,32000,48000):
    print(f"{cap:6} {sum(b>cap for b in allb)/len(allb):>11.1%} {sum(x['bytes_now']>cap for x in R):>13} {sum(x['bytes_max']>cap for x in R):>14}")
# 2) pressure: do deaths happen when file is near cap? Need size at the commit before death.
near=far=0; dn=df=0
for x in R:
    sz=x["sizes"]; deaths={}
    for d in x["dead_entries"]: deaths[d["died"]]=deaths.get(d["died"],0)+1
    for i in range(1,len(sz)):
        prevb=sz[i-1][1]; n=deaths.get(sz[i][0],0)
        if prevb>=0.9*24000: near+=1; dn+=n
        else: far+=1; df+=n
print(f"versions with prev>=90% cap: {near}, deaths {dn} ({dn/near:.2f}/version); prev<90%: {far}, deaths {df} ({df/far:.3f}/version)")
print(f"share of all deaths that happened under pressure: {dn/(dn+df):.0%}")
# 3) batch size of deaths
bs=[]
for x in R:
    deaths={}
    for d in x["dead_entries"]: deaths[d["died"]]=deaths.get(d["died"],0)+1
    bs+=list(deaths.values())
bs.sort(); print("death batches:",len(bs),"median",bs[len(bs)//2],"p90",bs[int(.9*len(bs))],"max",bs[-1], "share of deaths in batches>=10:",sum(b for b in bs if b>=10)/sum(bs))
# 4) age of dying entries vs surviving at same moments: are oldest evicted first?
# 5) alive entries older than 60 days never rewritten
old=[e for x in R for e in x["alive_entries"] if (x["sizes"][-1][0]-e["born"])/86400>60]
print("alive >60d:",len(old),"never rewritten:",sum(e["rewrites"]==0 for e in old))
# 6) replace sections share of bytes now
for x in R:
    if x["bytes_now"]>15000:
        sb=x["secbytes"]; tot=sum(sb.values()) or 1
        rep=sum(v for k,v in sb.items() if k in M.REPLACE_SECTIONS)
        print(f"  {x['repo']:24} now {x['bytes_now']:6} replace-sections {rep/tot:.0%} entries {x['alive']} avg/entry {int((tot-rep)/max(1,x['alive']))}B  sections {list(sb)}")
