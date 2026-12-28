"""Replay: for each historical commit in the skills repo that touches skills/<name>/, how much of the
memory alive at that time concerns the touched skill(s)? Compares bytes an agent must read under
(A) whole-file, (B) index + per-topic files (index = one line per topic file), (C) grep by skill name."""
import subprocess, sys, re, json
sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts")
import memory as M
repo = "/Users/mg/github/skills"
def git(*a): return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, errors="replace").stdout
log = git("log", "--format=@%H", "--name-only", "--reverse").split("@")[1:]
allskills = set()
rows = []
for blk in log:
    lines = [l for l in blk.split("\n") if l.strip()]
    h, files = lines[0], lines[1:]
    sk = {f.split("/")[1] for f in files if f.startswith("skills/") and f.count("/") >= 2}
    allskills |= sk
    rows.append((h, sk))
def topic(entry, names):
    body = M.DATE_PREFIX_RE.sub("", entry)
    hits = [n for n in names if n in body]
    if not hits: return "_general"
    return min(hits, key=lambda n: body.index(n))      # first-mentioned skill is the topic
names = sorted(allskills, key=len, reverse=True)
names += ["bootstrap-claude", "farm", "bench", "guide-me", "storage", "delusional-prompting", "better-writing"]
res = []
for h, sk in rows:
    if not sk: continue
    parent = git("rev-parse", "--verify", "-q", h + "^").strip()
    if not parent: continue
    mem = git("show", f"{parent}:PROJECT_MEMORY.md")
    if not mem.strip(): continue
    ents = M.append_entries(mem)
    if len(ents) < 10: continue
    whole = len(mem.encode())
    by = {}
    for e in ents: by.setdefault(topic(e, names), []).append(e)
    alias = {"bootstrap-agents": ["bootstrap-claude"], "dispatch": ["farm"]}
    want = set(sk) | {a for s in sk for a in alias.get(s, [])}
    rel = [e for t, es in by.items() if t in want for e in es]
    mention = [e for e in ents if any(s in e for s in want)]
    gen = by.get("_general", [])
    index = sum(len(f"- [{t}](memory/{t}.md) — {len(es)} 条\n".encode()) for t, es in by.items())
    fixed = whole - sum(len(e.encode()) + 1 for e in ents)       # headers + replace sections
    b_split = fixed + index + sum(len(e.encode()) + 1 for e in rel + gen)
    res.append({"h": h[:7], "skills": sorted(sk), "whole": whole, "n": len(ents), "rel": len(rel), "mention": len(mention),
                "gen": len(gen), "split_bytes": b_split, "topics": len(by),
                "missed_by_topic": len([e for e in mention if e not in rel])})
import statistics as st
print("commits replayed:", len(res))
print("whole-file bytes median:", st.median(r["whole"] for r in res))
print("split read bytes median:", st.median(r["split_bytes"] for r in res), " ratio median:", round(st.median(r["split_bytes"]/r["whole"] for r in res), 2))
print("entries: total median", st.median(r["n"] for r in res), "relevant-by-topic median", st.median(r["rel"] for r in res), "general median", st.median(r["gen"] for r in res))
print("share of commits where 0 entries concern the touched skill:", round(sum(r["mention"] == 0 for r in res)/len(res), 2))
print("entries that mention the touched skill but are filed under another topic (would be missed by topic read): total", sum(r["missed_by_topic"] for r in res), "of mention total", sum(r["mention"] for r in res))
late = [r for r in res if r["whole"] > 15000]
print("when file >15KB (n=%d): split/whole median %.2f, relevant median %s of %s" % (len(late), st.median(r["split_bytes"]/r["whole"] for r in late), st.median(r["rel"] for r in late), st.median(r["n"] for r in late)))
cur = M.append_entries(open(repo + "/PROJECT_MEMORY.md").read())
by = {}
for e in cur: by.setdefault(topic(e, names), []).append(e)
print("current topics:", {t: (len(es), sum(len(e.encode()) for e in es)) for t, es in sorted(by.items(), key=lambda kv: -len(kv[1]))})
json.dump(res, open("/tmp/mem-study/topic_replay.json", "w"))
