#!/usr/bin/env python3
"""Entry lifecycle over PROJECT_MEMORY.md git history. Usage: lifecycle.py <out.json> <repo>..."""
import sys, json, subprocess, datetime, statistics as st, re
from pathlib import Path
sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts")
import memory as M

CAP = 24000
def git(repo, *a):
    return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, errors="replace").stdout

def dest_kind(d):
    if d.startswith("并入"): return "并入"
    if d.startswith("作废"): return "作废"
    rel = re.split(r"[\s「]", d, maxsplit=1)[0]
    name = Path(rel).name
    if name in M.INSTRUCTION_NAMES or any(x in rel for x in M.RULES_DIRS): return "晋升(指令文件)"
    if rel.startswith("docs/") or "/docs/" in rel: return "搬出(docs)"
    return "搬出(其他文件)"

def run(repo):
    log = git(repo, "log", "--format=%H %ct", "--reverse", "--", "PROJECT_MEMORY.md").split("\n")
    commits = [l.split() for l in log if l.strip()]
    live = {}   # text -> record
    recs = []
    sizes = []
    prev = None
    moves_kind = {}
    gone_declared = gone_undeclared = 0
    secbytes_last = {}
    for h, ct in commits:
        ct = int(ct)
        cur = git(repo, "show", f"{h}:PROJECT_MEMORY.md")
        if not cur.strip():
            continue
        b = len(cur.encode())
        sizes.append((ct, b))
        try:
            entries = M.append_entries(cur)
        except Exception:
            continue
        if prev is None:
            for e in entries:
                r = {"born": ct, "died": None, "rewrites": 0, "first": e, "text": e}
                live[e] = r; recs.append(r)
        else:
            rewritten, gone = M.diff_entries(prev, cur)
            moves = M.parse_moves(cur)
            newlive = {}
            claimed = set()
            for old, new, _ in rewritten:
                r = live.pop(old, None)
                if r is None: continue
                if new in claimed:      # two old entries merged into one new
                    r["died"] = ct; r["fate"] = "合并(改写目标重复)"; continue
                claimed.add(new)
                r["rewrites"] += 1; r["text"] = new; newlive[new] = r
            for e in gone:
                r = live.pop(e, None)
                if r is None: continue
                r["died"] = ct
                mine = [d for a, d in moves if a in e]
                if mine:
                    k = dest_kind(mine[0]); r["fate"] = k; gone_declared += 1
                    moves_kind[k] = moves_kind.get(k, 0) + 1
                else:
                    r["fate"] = "未声明"; gone_undeclared += 1
            for e in entries:
                if e in live: newlive[e] = live[e]
                elif e not in newlive:
                    r = {"born": ct, "died": None, "rewrites": 0, "first": e, "text": e}
                    newlive[e] = r; recs.append(r)
            live = newlive
        prev = cur
        secbytes_last = {t: len("\n".join(b_).encode()) for t, b_ in M.section_bodies(cur).items()}
    if not sizes: return None
    end = sizes[-1][0]
    day = 86400
    dead = [r for r in recs if r["died"]]
    alive = [r for r in recs if not r["died"]]
    lif_dead = [(r["died"] - r["born"]) / day for r in dead]
    age_alive = [(end - r["born"]) / day for r in alive]
    bs = [b for _, b in sizes]
    return {
        "repo": Path(repo).name, "commits": len(sizes),
        "span_days": round((sizes[-1][0] - sizes[0][0]) / day, 1),
        "bytes_now": bs[-1], "bytes_max": max(bs),
        "pct_ge90": round(sum(b >= .9 * CAP for b in bs) / len(bs), 3),
        "pct_ge97": round(sum(b >= .97 * CAP for b in bs) / len(bs), 3),
        "pct_over": round(sum(b > CAP for b in bs) / len(bs), 3),
        "entries_total": len(recs), "alive": len(alive), "dead": len(dead),
        "dead_life_days": lif_dead, "alive_age_days": age_alive,
        "rewrites": [r["rewrites"] for r in recs],
        "fates": {k: sum(1 for r in dead if r.get("fate") == k) for k in {r.get("fate") for r in dead}},
        "gone_declared": gone_declared, "gone_undeclared": gone_undeclared,
        "moves_kind": moves_kind, "secbytes": secbytes_last,
        "sizes": sizes,
        "alive_bytes": [len(r["text"].encode()) for r in alive],
        "alive_entries": [{"text": r["text"], "born": r["born"], "rewrites": r["rewrites"]} for r in alive],
        "dead_entries": [{"text": r["text"], "born": r["born"], "died": r["died"], "fate": r.get("fate")} for r in dead],
    }

def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None

if __name__ == "__main__":
    out, repos = sys.argv[1], sys.argv[2:]
    res = []
    for r in repos:
        try:
            x = run(r)
        except Exception as e:
            print("ERR", r, e, file=sys.stderr); continue
        if x: res.append(x)
    json.dump(res, open(out, "w"), ensure_ascii=False)
    print(f"{'repo':28}{'commits':>8}{'days':>6}{'now':>7}{'max':>7}{'≥90%':>6}{'≥97%':>6}{'>cap':>6}{'ents':>6}{'alive':>6}{'dead':>6}{'decl':>5}{'undecl':>7}")
    for x in res:
        print(f"{x['repo'][:27]:28}{x['commits']:>8}{x['span_days']:>6.0f}{x['bytes_now']:>7}{x['bytes_max']:>7}{x['pct_ge90']:>6.0%}{x['pct_ge97']:>6.0%}{x['pct_over']:>6.0%}{x['entries_total']:>6}{x['alive']:>6}{x['dead']:>6}{x['gone_declared']:>5}{x['gone_undeclared']:>7}")
