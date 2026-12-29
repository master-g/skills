#!/usr/bin/env python3
"""extract_choices.py 的夹具测试：直接 python3 运行，结尾打印 ok。"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = datetime.now(timezone.utc)
RECENT = (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
OLD = (NOW - timedelta(days=30)).isoformat().replace("+00:00", "Z")


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")


def claude_user(content, ts=RECENT, **extra):
    return {"type": "user", "timestamp": ts, "cwd": "/p", "entrypoint": "cli",
            "message": {"role": "user", "content": content}, **extra}


def claude_ai(content):
    return {"type": "assistant", "timestamp": RECENT, "cwd": "/p", "entrypoint": "cli",
            "message": {"role": "assistant", "content": content}}


def build(root):
    q = {"question": "推送吗？", "header": "推送", "multiSelect": False,
         "options": [{"label": "先不推送"}, {"label": "推送"}]}
    write_jsonl(f"{root}/claude/proj/s1.jsonl", [
        claude_ai([{"type": "text", "text": "改完了，要推送吗"}]),
        claude_user("旧消息", ts=OLD),
        claude_user("用中文写"),
        claude_user("<command-message>x</command-message>\n<command-name>/guide-me</command-name>\n<command-args>看进度</command-args>"),
        claude_user("<task-notification>done</task-notification>"),
        claude_ai([{"type": "tool_use", "id": "t1", "name": "AskUserQuestion", "input": {"questions": [q]}}]),
        claude_user([{"type": "tool_result", "tool_use_id": "t1", "content": "answered"}],
                    toolUseResult={"questions": [q], "answers": {"推送吗？": "推送"}}),
        claude_ai([{"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "rm -rf x"}}]),
        claude_user([{"type": "tool_result", "tool_use_id": "t2", "is_error": True,
                      "content": "The user doesn't want to proceed with this tool use. Rejected."}]),
        claude_ai([{"type": "tool_use", "id": "t3", "name": "Bash", "input": {"command": "grep x"}}]),
        claude_user([{"type": "tool_result", "tool_use_id": "t3", "is_error": False,
                      "content": "log: The user doesn't want to proceed with this tool use."}]),
    ])
    write_jsonl(f"{root}/claude/proj/s1/subagents/a.jsonl", [claude_user("子 agent 的输入")])
    write_jsonl(f"{root}/claude/proj/sdk.jsonl", [{**claude_user("worker 提示"), "entrypoint": "sdk-cli"}])
    app = {"entrypoint": "sdk-ts"}
    write_jsonl(f"{root}/claude/proj/app.jsonl", [
        {**claude_user("桌面 App 里打的字", origin={"kind": "human"}), **app},
        {**claude_user("别的 agent 发来的", origin={"kind": "peer", "from": "a1"}), **app},
    ])

    meta = lambda origin, src: {"type": "session_meta", "timestamp": RECENT,
                                "payload": {"originator": origin, "thread_source": src, "cwd": "/c"}}
    item = lambda payload: {"type": "response_item", "timestamp": RECENT, "payload": payload}
    umsg = lambda t: item({"type": "message", "role": "user", "content": [{"type": "input_text", "text": t}]})
    write_jsonl(f"{root}/codex/2026/01/01/tui.jsonl", [
        meta("codex-tui", "user"),
        umsg("# AGENTS.md instructions for /c\n..."),
        umsg("$guide-me"),
        item({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "选哪个？"}]}),
        item({"type": "function_call", "name": "request_user_input_async",
              "arguments": json.dumps({"questions": [{"title": "下一步？", "options": ["1. 核对", "2. 设计"]}]})}),
        umsg("2"),
        umsg("<hc from=\"x\">agent 消息</hc>"),
    ])
    write_jsonl(f"{root}/codex/2026/01/01/exec.jsonl", [meta("codex_exec", "user"), umsg("worker 任务")])


def main():
    with tempfile.TemporaryDirectory() as root:
        build(root)
        out = f"{root}/out.jsonl"
        subprocess.run([sys.executable, f"{HERE}/extract_choices.py", "--claude-dir", f"{root}/claude",
                        "--codex-dir", f"{root}/codex", "--out", out], check=True, capture_output=True)
        rs = [json.loads(l) for l in open(out, encoding="utf-8")]
        got = sorted((r["source"], r["kind"]) for r in rs)
        want = sorted([("claude", "message"), ("claude", "message"), ("claude", "command"), ("claude", "ask"),
                       ("claude", "reject"), ("codex", "command"), ("codex", "ask")])
        assert got == want, got
        assert sorted(r["text"] for r in rs if r["session"].endswith("app.jsonl")) == ["桌面 App 里打的字"]
        rs = [r for r in rs if not r["session"].endswith("app.jsonl")]
        by = {(r["source"], r["kind"]): r for r in rs}
        assert by[("claude", "message")]["text"] == "用中文写"
        assert by[("claude", "message")]["context"] == "改完了，要推送吗"
        assert by[("claude", "command")]["command"] == "/guide-me"
        assert by[("claude", "ask")]["answer"] == "推送"
        assert by[("claude", "ask")]["options"] == ["先不推送", "推送"]
        assert by[("claude", "reject")]["tool"] == "Bash"
        assert by[("codex", "command")]["command"] == "$guide-me"
        assert by[("codex", "ask")]["question"] == "下一步？"
        assert by[("codex", "ask")]["answer"] == "2"
        assert by[("codex", "ask")]["context"] == "选哪个？"
    print("test_extract_choices: ok")


if __name__ == "__main__":
    main()
