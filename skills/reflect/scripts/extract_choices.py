#!/usr/bin/env python3
"""从本机 agent 会话记录里提取用户亲手做出的选择，输出 JSONL。

只读 Claude Code（~/.claude/projects）和 Codex（~/.codex/sessions）中由用户
直接开启的交互会话；子 agent、派发出去的 worker（codex exec、没有真人消息的
Claude SDK 会话）里的「用户消息」是 agent 写的，跳过。桌面 App 也走 SDK 入口，
其中带 origin.kind == "human" 消息的会话照常提取。

每行一条记录，字段：
  source   claude | codex
  session  会话文件路径
  cwd      会话工作目录
  ts       ISO 时间戳
  kind     ask       agent 提问、用户作答（question/options/answer/notes）
           message   用户在对话中打的字（text）
           command   用户触发的斜杠命令或技能（command/args）
           reject    用户拒绝了一次工具调用（tool/input/text）
  context  此前 agent 最后一段回复的结尾，用来判断用户在回应什么
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

CTX_CHARS = 600
TEXT_CHARS = 1500
REJECT_MARK = "The user doesn't want to proceed with this tool use"
CMD_RE = re.compile(r"<command-name>(.*?)</command-name>", re.S)
ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.S)


def clip(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + f"…[+{len(s) - n}]"


def tail(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else "…" + s[-n:]


def parse_ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def recent_files(root, cutoff_epoch):
    if not os.path.isdir(root):
        return []
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "subagents"]
        for name in filenames:
            path = os.path.join(dirpath, name)
            if name.endswith(".jsonl") and os.path.getmtime(path) >= cutoff_epoch:
                out.append(path)
    return sorted(out)


def classify_user_text(text):
    """返回 (kind, payload)；系统注入的内容返回 (None, None)。"""
    t = text.strip()
    if not t:
        return None, None
    m = CMD_RE.search(t)
    if m:
        a = ARGS_RE.search(t)
        return "command", {
            "command": m.group(1).strip(),
            "args": clip(a.group(1) if a else "", TEXT_CHARS),
        }
    if t.startswith("<") and not t.startswith("<pasted_content"):
        return None, None
    if t.startswith("# AGENTS.md instructions") or t.startswith("Caveat:"):
        return None, None
    return "message", {"text": clip(t, TEXT_CHARS)}


def claude_session(path, cutoff):
    records, last_ai, tool_inputs = [], "", {}
    sdk = human = False
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"type":"user"' not in line and '"type":"assistant"' not in line:
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("isSidechain"):
                return []
            origin = d.get("origin")
            origin_kind = origin.get("kind") if isinstance(origin, dict) else None
            sdk = sdk or str(d.get("entrypoint", "")).startswith("sdk")
            human = human or origin_kind == "human"
            msg = d.get("message") or {}
            content = msg.get("content")
            if d.get("type") == "assistant":
                for x in content if isinstance(content, list) else []:
                    if x.get("type") == "text":
                        last_ai = x.get("text", "")
                    elif x.get("type") == "tool_use":
                        tool_inputs[x.get("id")] = (x.get("name"), x.get("input"))
                continue
            ts = parse_ts(d.get("timestamp"))
            if d.get("isMeta") or d.get("isCompactSummary") or not ts or ts < cutoff:
                continue
            base = {
                "source": "claude",
                "session": path,
                "cwd": d.get("cwd"),
                "ts": d.get("timestamp"),
                "context": tail(last_ai, CTX_CHARS),
            }
            tur = d.get("toolUseResult")
            if isinstance(tur, dict) and isinstance(tur.get("answers"), dict):
                notes = tur.get("annotations") or {}
                for q in tur.get("questions") or []:
                    qt = q.get("question", "")
                    records.append(
                        {
                            **base,
                            "kind": "ask",
                            "question": clip(qt, TEXT_CHARS),
                            "options": [o.get("label") for o in q.get("options", [])],
                            "answer": tur["answers"].get(qt),
                            "notes": (notes.get(qt) or {}).get("notes"),
                        }
                    )
                continue
            blocks = (
                [{"type": "text", "text": content}]
                if isinstance(content, str)
                else content or []
            )
            for x in blocks:
                if x.get("type") == "tool_result":
                    body = x.get("content")
                    if isinstance(body, list):
                        body = " ".join(
                            b.get("text", "") for b in body if isinstance(b, dict)
                        )
                    # 只认被标成出错的结果：命令输出里引用这句话的不是拒绝
                    if x.get("is_error") and isinstance(body, str) and REJECT_MARK in body:
                        name, inp = tool_inputs.get(x.get("tool_use_id"), (None, None))
                        records.append(
                            {
                                **base,
                                "kind": "reject",
                                "tool": name,
                                "input": clip(json.dumps(inp, ensure_ascii=False), 800),
                                "text": clip(body, 800),
                            }
                        )
                elif x.get("type") == "text" and not tur and origin_kind in (None, "human"):
                    kind, payload = classify_user_text(x.get("text", ""))
                    if kind:
                        records.append({**base, "kind": kind, **payload})
    # SDK 入口的会话只有出现过真人消息才算交互会话（桌面 App）；否则是派发的 worker
    return records if human or not sdk else []


def codex_session(path, cutoff):
    records, last_ai, pending, cwd = [], "", None, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            p = d.get("payload") or {}
            if i == 0:
                if d.get("type") != "session_meta":
                    return []
                if p.get("originator") == "codex_exec" or p.get("thread_source") != "user":
                    return []
                cwd = p.get("cwd")
                continue
            if d.get("type") != "response_item":
                continue
            ts = parse_ts(d.get("timestamp"))
            ptype = p.get("type")
            if ptype == "message" and p.get("role") == "assistant":
                last_ai = "".join(c.get("text", "") for c in p.get("content", []))
            elif ptype == "function_call" and str(p.get("name", "")).startswith(
                "request_user_input"
            ):
                try:
                    qs = json.loads(p.get("arguments") or "{}").get("questions", [])
                except json.JSONDecodeError:
                    qs = []
                pending = [
                    {
                        "question": clip(q.get("title") or q.get("question", ""), TEXT_CHARS),
                        "options": [
                            o if isinstance(o, str) else o.get("label")
                            for o in q.get("options", [])
                        ],
                    }
                    for q in qs
                ]
            elif ptype == "message" and p.get("role") == "user":
                if not ts or ts < cutoff:
                    continue
                text = "".join(c.get("text", "") for c in p.get("content", []))
                kind, payload = classify_user_text(text)
                if not kind:
                    continue
                if kind == "message" and text.strip().startswith("$"):
                    head, _, rest = text.strip().partition(" ")
                    kind, payload = "command", {"command": head, "args": clip(rest, TEXT_CHARS)}
                base = {
                    "source": "codex",
                    "session": path,
                    "cwd": cwd,
                    "ts": d.get("timestamp"),
                    "context": tail(last_ai, CTX_CHARS),
                }
                if pending and kind == "message":
                    for q in pending:
                        records.append({**base, "kind": "ask", **q, "answer": payload["text"], "notes": None})
                else:
                    records.append({**base, "kind": kind, **payload})
                pending = None
    return records


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--claude-dir", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--codex-dir", default=os.path.expanduser("~/.codex/sessions"))
    ap.add_argument("--out", help="输出 JSONL 路径，省略时写到标准输出")
    args = ap.parse_args(argv)

    cutoff_epoch = time.time() - args.days * 86400
    cutoff = datetime.fromtimestamp(cutoff_epoch, tz=timezone.utc)
    records = []
    for path in recent_files(args.claude_dir, cutoff_epoch):
        records += claude_session(path, cutoff)
    for path in recent_files(args.codex_dir, cutoff_epoch):
        records += codex_session(path, cutoff)
    records.sort(key=lambda r: r["ts"] or "")

    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(lines)
    else:
        sys.stdout.write(lines)

    counts = {}
    for r in records:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    sessions = len({r["session"] for r in records})
    print(
        f"extract_choices: {len(records)} 条，{sessions} 个会话，"
        + "，".join(f"{k} {v}" for k, v in sorted(counts.items())),
        file=sys.stderr,
    )
    # 会话文件会被各 agent 定期清理，窗口往往比记录长；报出各来源实际最早的一条
    for source in ("claude", "codex"):
        first = next((r["ts"][:10] for r in records if r["source"] == source), "无记录")
        print(f"  {source} 最早一条：{first}（窗口起点 {cutoff:%Y-%m-%d}）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
