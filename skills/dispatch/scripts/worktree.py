#!/usr/bin/env python3
"""dispatch k≥2 并发池 Git worktree 隔离管理：创建独立 worktree、校验合并 patch、安全清理。

用法：
  worktree.py create  --root DIR --task NAME [--base HEAD] [--link-node-modules]
  worktree.py merge   --root DIR --task NAME [--allow PAT]...
  worktree.py cleanup --root DIR --task NAME
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from gate import is_allowed, is_internal, take_snapshot

TASK_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


def valid_task(name: str) -> str:
    if not TASK_RE.match(name) or ".." in name:
        raise ValueError(f"非法 task 名：{name}")
    return name


def run_git(args: list[str], cwd: Path, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        input=input_text,
        capture_output=True,
        text=True,
        check=check,
    )


def worktree_paths(root: Path, task: str) -> tuple[Path, str]:
    wt_dir = root / ".dispatch/worktrees" / task
    branch = f"dispatch/{task}"
    return wt_dir, branch


def cmd_create(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    task = valid_task(args.task)
    wt_dir, branch = worktree_paths(root, task)
    if wt_dir.exists():
        print(f"ERROR: worktree 已存在：{wt_dir}", file=sys.stderr)
        return 1
    wt_dir.parent.mkdir(parents=True, exist_ok=True)
    # 清理可能残留的同名分支
    run_git(["branch", "-D", branch], root, check=False)
    p = run_git(["worktree", "add", "-q", "-b", branch, str(wt_dir), args.base], root, check=False)
    if p.returncode != 0:
        print(f"ERROR: 创建 worktree 失败：{p.stderr.strip()}", file=sys.stderr)
        return 1

    linked_nm = False
    if args.link_node_modules and (root / "node_modules").exists() and not (wt_dir / "node_modules").exists():
        (wt_dir / "node_modules").symlink_to(root / "node_modules")
        linked_nm = True

    base_sha = run_git(["rev-parse", args.base], root).stdout.strip()
    snap = take_snapshot(wt_dir)
    baseline_path = wt_dir / ".dispatch" / f"{task}.baseline.json"
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    snap["base_sha"] = base_sha
    baseline_path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "task": task,
        "worktree": str(wt_dir),
        "branch": branch,
        "base_sha": base_sha,
        "baseline": str(baseline_path),
        "linked_node_modules": linked_nm,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    task = valid_task(args.task)
    wt_dir, _ = worktree_paths(root, task)
    if not wt_dir.exists():
        print(f"ERROR: worktree 不存在：{wt_dir}", file=sys.stderr)
        return 1

    baseline_path = wt_dir / ".dispatch" / f"{task}.baseline.json"
    base_sha = "HEAD"
    if baseline_path.exists():
        try:
            base_sha = json.loads(baseline_path.read_text(encoding="utf-8")).get("base_sha") or "HEAD"
        except (OSError, ValueError):
            pass

    nm = wt_dir / "node_modules"
    had_nm_link = nm.is_symlink()
    if had_nm_link:
        nm.unlink()

    try:
        # 收集相对于 base_sha 的已提交改动 + 工作树未提交/未跟踪改动
        committed = [
            p for p in run_git(["diff", "--name-only", "-z", base_sha, "HEAD"], wt_dir).stdout.split("\0")
            if p and not is_internal(p)
        ]
        st = run_git(["status", "--porcelain=v1", "-z", "--untracked-files=all"], wt_dir)
        tokens = st.stdout.split("\0")
        uncommitted: list[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            i += 1
            if not tok:
                continue
            code = tok[:2]
            rel = tok[3:]
            if code[0] in ("R", "C") or code[1] in ("R", "C"):
                if i < len(tokens):
                    i += 1
            if not is_internal(rel):
                uncommitted.append(rel)

        changed = sorted(set(committed) | set(uncommitted))
        if args.allow:
            outside = [p for p in changed if not is_allowed(p, args.allow)]
            if outside:
                print(json.dumps({"ok": False, "error": "越界文件拒绝合入", "outside": outside}, ensure_ascii=False))
                return 3

        if not changed:
            print(json.dumps({"ok": True, "applied": [], "note": "worktree 无业务代码改动"}, ensure_ascii=False))
            return 0

        if uncommitted:
            run_git(["add", "--", *uncommitted], wt_dir)
        patch = run_git(["diff", "--cached", "--binary", base_sha, "--", *changed], wt_dir).stdout
        if uncommitted:
            run_git(["reset", "-q", "HEAD", "--", *uncommitted], wt_dir)

        apply_p = run_git(["apply", "--3way", "-"], root, check=False, input_text=patch)
        if apply_p.returncode != 0:
            print(json.dumps({
                "ok": False,
                "error": "git apply --3way 冲突，已保留 worktree 现场供人工处理",
                "stderr": apply_p.stderr.strip(),
                "changed": changed,
            }, ensure_ascii=False, indent=2))
            return 4

        print(json.dumps({"ok": True, "applied": changed}, ensure_ascii=False, indent=2))
        return 0
    finally:
        if had_nm_link and not nm.exists():
            nm.symlink_to(root / "node_modules")


def cmd_cleanup(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    task = valid_task(args.task)
    wt_dir, branch = worktree_paths(root, task)
    nm = wt_dir / "node_modules"
    if nm.is_symlink():
        nm.unlink()
    if wt_dir.exists():
        p = run_git(["worktree", "remove", "--force", str(wt_dir)], root, check=False)
        if p.returncode != 0:
            print(f"ERROR: 删除 worktree 失败：{p.stderr.strip()}", file=sys.stderr)
            return 1
    run_git(["branch", "-D", branch], root, check=False)
    print(json.dumps({"ok": True, "removed": str(wt_dir), "branch": branch}, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_c = sub.add_parser("create")
    p_c.add_argument("--root", default=".")
    p_c.add_argument("--task", required=True)
    p_c.add_argument("--base", default="HEAD")
    p_c.add_argument("--link-node-modules", action="store_true")
    p_c.set_defaults(func=cmd_create)

    p_m = sub.add_parser("merge")
    p_m.add_argument("--root", default=".")
    p_m.add_argument("--task", required=True)
    p_m.add_argument("--allow", action="append", default=[])
    p_m.set_defaults(func=cmd_merge)

    p_x = sub.add_parser("cleanup")
    p_x.add_argument("--root", default=".")
    p_x.add_argument("--task", required=True)
    p_x.set_defaults(func=cmd_cleanup)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
