"""Grade a consolidation pass on a clone of the skills repo against the independent staleness labels."""
import sys, json, subprocess, re
from pathlib import Path
sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts"); import memory as M
L = {}
S = {}
for blk in open("/tmp/mem-study/sample-skills.md").read().split("### ")[1:]:
    head, body = blk.split("\n", 1); S[head.split()[0]] = body.strip()
for l in open("/tmp/mem-study/staleness.jsonl"):
    r = json.loads(l)
    if r["repo"] == "skills": L[r["id"]] = r
def grade(d, skill):
    d = Path(d)
    old = subprocess.run(["git", "show", "HEAD:PROJECT_MEMORY.md"], cwd=d, capture_output=True, text=True).stdout
    new = (d / "PROJECT_MEMORY.md").read_text()
    rewritten, gone = M.diff_entries(old, new)
    rw = {o: (n, r) for o, n, r in rewritten}
    moves = M.parse_moves(new)
    out = {}
    for i, e in S.items():
        st = L[i]["status"]
        if e in rw:
            n, _ = rw[e]; fate = "压缩" if len(n) < 0.7 * len(e) else "改写"
        elif e in gone:
            dest = [dd for a, dd in moves if a in e]
            fate = ("作废" if dest and dest[0].startswith("作废") else "并入" if dest and dest[0].startswith("并入") else "搬出/晋升" if dest else "无去向消失")
        else:
            fate = "原样"
        out.setdefault(st, {}).setdefault(fate, []).append(i)
    chk = subprocess.run([sys.executable, f"{skill}/scripts/memory.py", "check", str(d / "PROJECT_MEMORY.md")], capture_output=True, text=True)
    other = subprocess.run(["git", "status", "--short"], cwd=d, capture_output=True, text=True).stdout.strip().split("\n")
    print(f"== {d.name}: {len(old.encode())} → {len(new.encode())} B; check {'PASS' if chk.returncode == 0 else 'FAIL'}; 改动文件 {[x.strip() for x in other]}")
    for st in ("过期", "有效", "无法核对", "可推出"):
        row = out.get(st, {})
        print(f"   {st}({sum(len(v) for v in row.values())}): " + "，".join(f"{k} {len(v)}" for k, v in sorted(row.items())))
    bad = [i for st in ("有效", "无法核对") for k, v in out.get(st, {}).items() if k in ("作废", "无去向消失") for i in v]
    if bad: print("   有效/无法核对 却被作废或丢失:", bad)
    comp = [i for st in ("有效", "无法核对") for i in out.get(st, {}).get("压缩", [])]
    if comp: print("   有效/无法核对 被压缩 >30%:", comp)
    return out
if __name__ == "__main__":
    for d, sk in zip(sys.argv[1::2], sys.argv[2::2]): grade(d, sk)
