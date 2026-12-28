#!/usr/bin/env python3
"""Prototype: mechanically check references inside memory entries (stdlib only).
refs(entry) -> [(kind, ref)], check(repo, kind, ref) -> bool
kinds: path (repo-relative), tmp (absolute temp path), sha (commit), ident (backticked identifier)"""
import re, subprocess, sys, json, os
from pathlib import Path

EXT = r"(?:md|py|mjs|js|ts|tsx|json|ya?ml|toml|sh|css|html|txt|rs|go|c|h|cpp|kt|swift|lock|cfg|ini|sql|csv)"
PATH_RE = re.compile(rf"(?<![\w/.~-])((?:\.{{1,2}}/)?(?:[\w.@-]+/)+[\w.@-]*|[\w.@-]+\.{EXT})(?![\w/-])")
TMP_RE = re.compile(r"(?<![\w.])((?:/tmp|/private/tmp|/var/folders|\$TMPDIR)/[\w./@-]+)")
SHA_RE = re.compile(r"(?<![\w/.-])([0-9a-f]{7,40})(?![\w/.-])")
TICK_RE = re.compile(r"`([^`\n]{3,60})`")
URLISH = re.compile(r"https?://\S+|\b[\w.-]+\.(?:com|org|io|dev|net|ai)\b\S*")

def refs(entry):
    text = URLISH.sub(" ", entry)
    out = []
    for m in TMP_RE.finditer(text):
        out.append(("tmp", m.group(1).rstrip(".")))
    text2 = TMP_RE.sub(" ", text)
    for m in PATH_RE.finditer(text2):
        p = m.group(1).rstrip(".")
        if re.fullmatch(r"[\d./-]+", p) or p.startswith("~") or len(p) < 4: continue
        if "/" not in p and not re.search(rf"\.{EXT}$", p): continue
        if re.fullmatch(r"\d+/\d+.*", p): continue          # 3/3, 10/12
        if "/" in p and not re.search(r"[A-Za-z]{2}", p): continue
        if p.startswith("@"): continue
        out.append(("path", p))
    for m in SHA_RE.finditer(text2):
        s = m.group(1)
        if re.search(r"[a-f]", s) and re.search(r"\d", s): out.append(("sha", s))
    for m in TICK_RE.finditer(entry):
        t = m.group(1).strip()
        if re.fullmatch(r"[A-Za-z_][\w.-]{3,}(?:\(\))?", t) and "/" not in t and not re.search(rf"\.{EXT}$", t):
            out.append(("ident", t.rstrip("()")))
    seen, uniq = set(), []
    for r in out:
        if r not in seen: seen.add(r); uniq.append(r)
    return uniq

_files = {}
def tracked(repo):
    if repo not in _files:
        ls = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True).stdout.split("\n")
        names = set(ls); dirs = set(); base = {}
        for f in ls:
            parts = f.split("/")
            for i in range(1, len(parts)): dirs.add("/".join(parts[:i]))
            base.setdefault(parts[-1], []).append(f)
        _files[repo] = (names, dirs, base, ls)
    return _files[repo]

def anchored(repo, p):
    """V2 filter: only treat a slashy token as a repo path when its first component is a tracked
    top-level directory, or it ends in a known file extension."""
    names, dirs, base, ls = tracked(repo)
    first = p.strip("/").removeprefix("./").split("/")[0]
    return first in dirs or bool(re.search(rf"\.{EXT}$", p))

def check(repo, kind, ref):
    if kind == "tmp":
        return os.path.exists(ref.replace("$TMPDIR", os.environ.get("TMPDIR", "/tmp").rstrip("/")))
    if kind == "sha":
        return subprocess.run(["git", "cat-file", "-e", ref + "^{commit}"], cwd=repo, capture_output=True).returncode == 0
    if kind == "path":
        names, dirs, base, ls = tracked(repo)
        p = ref.strip("/").removeprefix("./")
        if p in names or p in dirs or (Path(repo) / p).exists(): return True
        # suffix match: entries often drop the leading directories (scripts/x.py inside skills/<name>/)
        if any(f.endswith("/" + p) or ("/" + p + "/") in ("/" + f) for f in ls): return True
        return any(f.startswith(p) or ("/" + p) in ("/" + f) for f in ls)   # prefix: plans/034, docs/research/2026-12-08-
    if kind == "ident":
        return subprocess.run(["git", "grep", "-qF", "--", ref], cwd=repo, capture_output=True).returncode == 0
    return True

def audit(repo, entries):
    rows = []
    for e in entries:
        rs = [(k, r) for k, r in refs(e) if k != "path" or anchored(repo, r)]
        rows.append({"entry": e, "refs": [(k, r, check(repo, k, r)) for k, r in rs]})
    return rows

if __name__ == "__main__":
    sys.path.insert(0, "/Users/mg/github/skills/skills/bootstrap-agents/scripts")
    import memory as M
    tot = cov = dead = 0; bykind = {}
    detail = {}
    for repo in sys.argv[1:]:
        f = Path(repo) / "PROJECT_MEMORY.md"
        rows = audit(repo, M.append_entries(f.read_text(encoding="utf-8")))
        n = len(rows); c = sum(bool(r["refs"]) for r in rows)
        d = sum(any(not ok for _, _, ok in r["refs"]) for r in rows)
        d_nt = sum(any(not ok for k, _, ok in r["refs"] if k != "tmp") for r in rows)
        tot += n; cov += c; dead += d
        for r in rows:
            for k, _, ok in r["refs"]:
                a = bykind.setdefault(k, [0, 0]); a[0] += 1; a[1] += (not ok)
        detail[Path(repo).name] = rows
        print(f"{Path(repo).name:26} entries {n:3}  with refs {c:3}  ≥1 dead ref {d:3}  (excluding tmp: {d_nt})")
    print(f"TOTAL entries {tot}, with checkable refs {cov} ({cov/tot:.0%}), with ≥1 dead ref {dead} ({dead/tot:.0%})")
    print("by kind (refs, dead):", bykind)
    json.dump(detail, open("/tmp/mem-study/refcheck.json", "w"), ensure_ascii=False, indent=0)
