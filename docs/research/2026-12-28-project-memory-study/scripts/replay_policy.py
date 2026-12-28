"""Step-4 replay on this repo's own history (143 versions) with the recommended gate
(current checks + ephemeral-evidence check). Reports: versions over the size gate, versions the new
check would have blocked, and entries that vanished but are referenced again later."""
import sys, subprocess, re, json
sys.path.insert(0, "/tmp/mem-study/exp/skill-proto/scripts"); import memory as M
repo = "/Users/mg/github/skills"
def git(*a): return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, errors="replace").stdout
commits = git("log", "--format=%H", "--reverse", "--", "PROJECT_MEMORY.md").split()
prev = None; over = 0; eph_block = []; eph_entries = 0; gone_all = []; sizefail = 0
for i, c in enumerate(commits):
    cur = git("show", f"{c}:PROJECT_MEMORY.md")
    if len(cur.encode()) > 24000: over += 1
    if any(not ok for ok, _ in M.check_memory(cur)): sizefail += 1
    if prev is not None:
        bad = [m for ok, m in M.check_ephemeral(prev, cur) if not ok]
        if bad: eph_block.append(c[:7]); eph_entries += len(bad)
        _, gone = M.diff_entries(prev, cur)
        for e in gone: gone_all.append((i, c, e))
    prev = cur
print(f"versions {len(commits)}; over 24KB: {over}; failing size/line/block gate: {sizefail}")
print(f"ephemeral-evidence check would have blocked {len(eph_block)} commits ({eph_entries} entries): {eph_block}")
print(f"entries gone over history: {len(gone_all)}")
# later referenced? for each gone entry, take distinctive tokens and look for them in later commit messages / later memory versions / later added lines of docs
later_ref = 0
for i, c, e in gone_all:
    tk = [t for t in M.tokens(e) if re.fullmatch(r"[A-Za-z_][\w./:-]{5,}", t)]
    after = git("log", "--format=%s%n%b", f"{c}..HEAD")
    later_mem = "\n".join(git("show", f"{x}:PROJECT_MEMORY.md") for x in commits[i+1::10]) + git("show", "HEAD:PROJECT_MEMORY.md")
    cur_tree_hit = [t for t in tk if subprocess.run(["git", "grep", "-qF", "--", t, "HEAD", "--", ".", ":!PROJECT_MEMORY.md"], cwd=repo).returncode == 0]
    moved = M.shared(e, git("show", "HEAD:AGENTS.md") + git("show", "HEAD:plans/README.md"))
    print(f"  gone@{c[:7]}: {e[:70]!r}\n     identifiers {len(tk)}, still in tree outside memory: {len(cur_tree_hit)}; keyword share with AGENTS.md+plans/README.md: {moved:.0%}")
