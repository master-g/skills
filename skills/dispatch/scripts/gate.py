#!/usr/bin/env python3
"""dispatch 后端无关确定性门禁：基线 SHA-256 快照、越界写检测、报告校验、独立验收与用量统计。

子命令：
  gate.py snapshot --root DIR --out FILE
  gate.py check --root DIR --brief FILE --baseline FILE [--report FILE] [--allow PAT]... [--verify-cmd CMD]
  gate.py usage (--log FILE | --claude-agent ID) [--root DIR]

check 退出码：
  0 PASS
  2 REPORT_INVALID（报告缺失、过短、早于基线未更新或缺少必备信息）
  3 OUTSIDE_BOUNDARY（检测到越界写文件，含基线已脏文件的二次篡改）
  4 VERIFY_FAILED（独立重跑验收命令返回非零）
"""
from __future__ import annotations

import argparse
import fnmatch
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

INTERNAL_PREFIXES = (".dispatch/", ".farm/")
INTERNAL_EXACT = {".dispatch", ".farm"}
USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
WRITE_TOOLS = {"Edit": "file_path", "Write": "file_path", "NotebookEdit": "notebook_path"}


def sha256_file(path: Path) -> str | None:
    try:
        if path.is_symlink():
            return "symlink:" + os.readlink(path)
        if not path.is_file():
            return None
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def is_git_repo(root: Path) -> bool:
    p = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root, capture_output=True, text=True)
    return p.returncode == 0 and p.stdout.strip() == "true"


def git_dirty_snapshot(root: Path) -> dict[str, dict]:
    p = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    entries: dict[str, dict] = {}
    tokens = p.stdout.decode("utf-8", errors="replace").split("\0")
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if not tok:
            continue
        status = tok[:2]
        rel = tok[3:]
        if status[0] in ("R", "C") or status[1] in ("R", "C"):
            if i < len(tokens):
                i += 1
        entries[rel] = {"status": status, "sha256": sha256_file(root / rel)}
    return entries


def dir_tree_snapshot(root: Path) -> dict[str, dict]:
    entries: dict[str, dict] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", ".dispatch", ".farm", "node_modules", "__pycache__")]
        for fn in filenames:
            full = Path(dirpath) / fn
            rel = str(full.relative_to(root))
            entries[rel] = {"status": "FS", "sha256": sha256_file(full)}
    return entries


def take_snapshot(root: Path) -> dict:
    git_ok = is_git_repo(root)
    return {
        "root": str(root),
        "is_git": git_ok,
        "created_at": time.time(),
        "dirty": git_dirty_snapshot(root) if git_ok else dir_tree_snapshot(root),
    }


def parse_brief(brief_path: Path) -> dict:
    text = brief_path.read_text(encoding="utf-8")
    sections: dict[str, list[str]] = {"_head": []}
    current = "_head"
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        else:
            sections.setdefault(current, []).append(line)

    allows: list[str] = []
    boundary_text = "\n".join(sections.get("边界", []))
    m = re.search(r"可改\s*[:：]\s*([^;\n；]+)", boundary_text)
    if m:
        for item in re.split(r"[,，、\s]+", m.group(1).strip()):
            item = item.strip("` '\"")
            if item and not item.startswith("<"):
                allows.append(item)

    verify_cmd = None
    in_fence = False
    fence_lines: list[str] = []
    for line in sections.get("验收命令", []):
        s = line.strip()
        if s.startswith("```"):
            if in_fence:
                verify_cmd = "\n".join(fence_lines).strip()
                break
            in_fence = True
            fence_lines = []
            continue
        if in_fence:
            fence_lines.append(line)
        elif s and not s.startswith("<"):
            verify_cmd = s.strip("`")
            break

    report_name = brief_path.name.removesuffix("-brief.md") + "-report.md"
    return {"allows": allows, "verify_cmd": verify_cmd, "default_report": brief_path.with_name(report_name)}


def is_internal(rel: str) -> bool:
    parts = Path(rel).parts
    if any(p in ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache") for p in parts):
        return True
    if rel.endswith(".pyc") or Path(rel).name == ".DS_Store":
        return True
    return rel in INTERNAL_EXACT or any(rel.startswith(p) for p in INTERNAL_PREFIXES)


def is_allowed(rel: str, patterns: list[str]) -> bool:
    if is_internal(rel):
        return True
    for pat in patterns:
        stem = pat.rstrip("/")
        if rel == stem or rel.startswith(stem + "/") or fnmatch.fnmatchcase(rel, pat):
            return True
    return False


def cmd_snapshot(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    snap = take_snapshot(root)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "baseline": str(out), "is_git": snap["is_git"],
                      "tracked_entries": len(snap["dirty"])}, ensure_ascii=False))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    brief = Path(args.brief).resolve()
    parsed = parse_brief(brief)
    allows = args.allow if args.allow else parsed["allows"]
    report = Path(args.report).resolve() if args.report else parsed["default_report"]
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    base_dirty: dict[str, dict] = baseline["dirty"]
    base_time: float = baseline["created_at"]

    report_issues: list[str] = []
    if not args.no_report_check:
        if not report.exists():
            report_issues.append(f"报告文件不存在：{report}")
        else:
            content = report.read_text(encoding="utf-8", errors="replace").strip()
            if len(content) < 20:
                report_issues.append("报告内容过短（<20字符）")
            if report.stat().st_mtime + 0.001 < base_time:
                report_issues.append("报告文件未在基线快照之后更新（疑似上一轮残留）")
            missing = [k for k in ("改动", "验收") if k not in content]
            if missing:
                report_issues.append(f"报告缺少必备信息（{', '.join(missing)}）")

    cur_dirty = git_dirty_snapshot(root) if baseline.get("is_git", True) else dir_tree_snapshot(root)
    changed_paths = [
        p for p in sorted(set(base_dirty) | set(cur_dirty))
        if base_dirty.get(p) != cur_dirty.get(p)
    ]
    non_internal = [p for p in changed_paths if not is_internal(p)]
    outside = [p for p in non_internal if not is_allowed(p, allows)] if allows else []

    verify_cmd = args.verify_cmd or parsed["verify_cmd"]
    verify_result = {"cmd": verify_cmd, "ran": False, "exit_code": None, "output_tail": ""}
    if verify_cmd and (args.always_verify or (not outside and not report_issues)):
        try:
            proc = subprocess.run(
                verify_cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=args.timeout
            )
            combined = (proc.stdout + proc.stderr).strip().splitlines()
            verify_result = {
                "cmd": verify_cmd,
                "ran": True,
                "exit_code": proc.returncode,
                "output_tail": "\n".join(combined[-25:]),
            }
        except subprocess.TimeoutExpired:
            verify_result = {"cmd": verify_cmd, "ran": True, "exit_code": 124,
                             "output_tail": f"验收命令超时（>{args.timeout}s）"}

    status, code = "PASS", 0
    if report_issues:
        status, code = "REPORT_INVALID", 2
    elif outside:
        status, code = "OUTSIDE_BOUNDARY", 3
    elif verify_cmd and verify_result["exit_code"] != 0:
        status, code = "VERIFY_FAILED", 4

    print(json.dumps({
        "status": status,
        "changed": non_internal,
        "allowed_patterns": allows,
        "outside": outside,
        "report_issues": report_issues,
        "verify": verify_result,
    }, ensure_ascii=False, indent=2))
    return code


def parse_json_log_usage(log_path: Path) -> dict:
    """解析 pi / omp --mode json 或 codex exec --json 的 JSONL 事件，汇总模型、token 与费用。"""
    model = None
    session_id = None
    turns = 0
    tool_calls = 0
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0}
    cost_total = 0.0
    has_cost = False
    seen_ids: set[str] = set()
    seen_codex_items: set[str] = set()
    is_codex = False
    non_tool_items = {"agent_message", "reasoning", "user_message", "plan", None}

    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        ev_type = ev.get("type")
        if ev_type == "thread.started":
            is_codex = True
            session_id = session_id or ev.get("thread_id")
            continue
        if ev_type in ("item.started", "item.completed") and isinstance(ev.get("item"), dict):
            is_codex = True
            item = ev["item"]
            if item.get("type") not in non_tool_items:
                item_id = item.get("id")
                if item_id is not None:
                    key = str(item_id)
                    if key not in seen_codex_items:
                        seen_codex_items.add(key)
                        tool_calls += 1
                elif ev_type == "item.completed":
                    tool_calls += 1
            continue
        if ev_type == "turn.completed":
            is_codex = True
            turns += 1
            model = model or ev.get("model")
            u = ev.get("usage")
            if isinstance(u, dict):
                usage["input"] += int(u.get("input_tokens") or 0)
                usage["output"] += int(u.get("output_tokens") or 0)
                usage["cache_read"] += int(u.get("cached_input_tokens") or 0)
                usage["cache_write"] += int(u.get("cache_write_input_tokens") or 0)
            continue
        if ev_type == "tool_execution_start":
            tool_calls += 1
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else None
        if ev_type == "message_end" and msg and msg.get("role") == "assistant":
            mid = msg.get("id") or msg.get("timestamp")
            if mid is not None:
                key = str(mid)
                if key in seen_ids:
                    continue
                seen_ids.add(key)
            turns += 1
            model = model or msg.get("model")
            u = msg.get("usage")
            if isinstance(u, dict):
                usage["input"] += int(u.get("input") or u.get("input_tokens") or 0)
                usage["output"] += int(u.get("output") or u.get("output_tokens") or 0)
                usage["cache_read"] += int(u.get("cacheRead") or u.get("cache_read_input_tokens") or 0)
                usage["cache_write"] += int(u.get("cacheWrite") or u.get("cache_creation_input_tokens") or 0)
                usage["total"] += int(u.get("totalTokens") or 0)
                c = u.get("cost")
                if isinstance(c, dict) and c.get("total") is not None:
                    cost_total += float(c["total"])
                    has_cost = True
    if is_codex:
        # Codex 的 input_tokens 已包含 cached_input_tokens，不重复叠加 cache_read
        usage["total"] = usage["input"] + usage["output"]
    elif usage["total"] == 0:
        usage["total"] = usage["input"] + usage["output"] + usage["cache_read"] + usage["cache_write"]
    out = {
        "source": str(log_path),
        "format": "codex-exec-json" if is_codex else "pi-omp-json",
        "model": model,
        "turns": turns,
        "tool_calls": tool_calls,
        "usage": usage,
        "cost_usd": round(cost_total, 6) if has_cost else None,
    }
    if session_id:
        out["session_id"] = session_id
    return out


def parse_claude_usage(agent_id: str, root: Path) -> dict:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    found = sorted(glob.glob(os.path.join(base, "projects", "*", "*", "subagents", f"agent-{agent_id}.jsonl")))
    if len(found) != 1:
        raise FileNotFoundError(f"agent-{agent_id}.jsonl 找到 {len(found)} 个：{found}")
    transcript = Path(found[0])
    tool_ids, written, nested, usage_by_msg, model = set(), set(), 0, {}, None
    root_real = os.path.realpath(root)
    for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        msg = entry.get("message")
        if entry.get("type") != "assistant" or not isinstance(msg, dict):
            continue
        model = model or msg.get("model")
        if msg.get("id") and isinstance(msg.get("usage"), dict):
            usage_by_msg[msg["id"]] = msg["usage"]
        for block in msg.get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            tid = block.get("id")
            if tid in tool_ids:
                continue
            tool_ids.add(tid)
            name, inp = block.get("name"), block.get("input") or {}
            if name in WRITE_TOOLS and inp.get(WRITE_TOOLS[name]):
                real = os.path.realpath(inp[WRITE_TOOLS[name]])
                try:
                    rel = os.path.relpath(real, root_real)
                    written.add(real if rel.startswith("..") else rel)
                except ValueError:
                    written.add(real)
            elif name == "Agent":
                nested += 1
    return {
        "source": str(transcript),
        "format": "claude-subagent-jsonl",
        "model": model,
        "tool_uses": len(tool_ids),
        "written": sorted(written),
        "nested": nested,
        "usage": {k: sum(u.get(k) or 0 for u in usage_by_msg.values()) for k in USAGE_KEYS},
    }


def cmd_usage(args: argparse.Namespace) -> int:
    try:
        if args.log:
            data = parse_json_log_usage(Path(args.log))
        else:
            data = parse_claude_usage(args.claude_agent, Path(args.root))
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_snap = sub.add_parser("snapshot", help="派发前记录工作树 SHA-256 基线")
    p_snap.add_argument("--root", default=".")
    p_snap.add_argument("--out", required=True)
    p_snap.set_defaults(func=cmd_snapshot)

    p_chk = sub.add_parser("check", help="核对报告、越界写并独立重跑验收命令")
    p_chk.add_argument("--root", default=".")
    p_chk.add_argument("--brief", required=True)
    p_chk.add_argument("--baseline", required=True)
    p_chk.add_argument("--report")
    p_chk.add_argument("--allow", action="append", default=[])
    p_chk.add_argument("--verify-cmd")
    p_chk.add_argument("--timeout", type=int, default=120)
    p_chk.add_argument("--no-report-check", action="store_true")
    p_chk.add_argument("--always-verify", action="store_true")
    p_chk.set_defaults(func=cmd_check)

    p_use = sub.add_parser("usage", help="解析 codex/pi/omp JSON 日志或 Claude Code 子代理转录用量")
    grp = p_use.add_mutually_exclusive_group(required=True)
    grp.add_argument("--log", help="codex exec --json 或 pi/omp --mode json 日志路径")
    grp.add_argument("--claude-agent", help="Claude Code 子代理 agent ID")
    p_use.add_argument("--root", default=".")
    p_use.set_defaults(func=cmd_usage)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
