import json, subprocess, sys
from pathlib import Path
key = json.load(open("/tmp/mem-study/anchor-key.json"))
rows = [json.loads(l) for l in open("/tmp/mem-study/anchors.jsonl") if l.strip()]
def at(repo, commit, a):
    """anchor holds at a commit?"""
    path, op, text = a["path"], a["op"], a.get("text") or ""
    exists = subprocess.run(["git", "cat-file", "-e", f"{commit}:{path}"], cwd=repo, capture_output=True).returncode == 0
    if op == "存在": return exists
    if not exists: return False
    typ = subprocess.run(["git", "cat-file", "-t", f"{commit}:{path}"], cwd=repo, capture_output=True, text=True).stdout.strip()
    if typ != "blob": return False
    body = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=repo, capture_output=True, text=True, errors="replace").stdout
    return (text in body) if op == "含" else (text not in body)
stat = {"过期": [0, 0, 0], "仍成立": [0, 0, 0]}   # [entries, with anchors, anchor fires at HEAD]
bad_birth = 0
for r in rows:
    k = key[r["id"]]; grp = "过期" if k["status"] == "过期" else "仍成立"
    stat[grp][0] += 1
    anchors = r.get("anchors") or []
    if not anchors:
        print(f"{r['id']} {k['id']:14} {k['status']:4} 无锚点 — {r.get('reason','')[:60]}"); continue
    stat[grp][1] += 1
    birth = [at(k["repo"], k["commit"], a) for a in anchors]
    head = [at(k["repo"], "HEAD", a) for a in anchors]
    if not all(birth): bad_birth += 1
    fires = not all(head)
    stat[grp][2] += fires
    print(f"{r['id']} {k['id']:14} {k['status']:4} 写入时成立 {birth} 现在成立 {head} → {'报警' if fires else '不报警'} | {anchors[0]['path']} {anchors[0]['op']} {(anchors[0].get('text') or '')[:40]!r}")
print(stat, "写入时就不成立的锚点条目:", bad_birth)
