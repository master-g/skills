#!/usr/bin/env python3
"""Tern 窗格 worker：启动、送字、等待。读屏与关闭直接用 tern capture / tern close。

启动时先发 OSC 133;C：否则 CLI 在自己上报状态之前会被 Tern 当作 idle。
完成要求 idle 连续保持 SETTLE 秒：grok、pi 启动时会短暂报 idle。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

SETTLE = 10
MARK = 'printf "\\033]133;C\\007"; exec "$@"'


def tern(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["tern", *args], capture_output=True, text=True)


def must(*args: str) -> str:
    done = tern(*args)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or f"tern {args[0]} 退出码 {done.returncode}")
    return done.stdout


def run(args: argparse.Namespace) -> dict:
    out = must("split", args.beside, args.direction, "--cwd", args.cwd, "--keep-open", "--json",
               "--", "sh", "-c", MARK, "sh", *args.command)
    return {"block": json.loads(out)["block"]}


def send(args: argparse.Namespace) -> dict:
    must("send", args.block, "paste", args.text)
    must("send", args.block, "keys", "Enter")
    return {"block": int(args.block), "sent": True}


def exit_status(block: str) -> int | None:
    done = tern("wait", block, "--until", "exit", "--timeout", "1", "--json")
    try:
        return json.loads(done.stdout)["status"]
    except (ValueError, KeyError, TypeError):
        return None


def wait(args: argparse.Namespace) -> dict:
    deadline = time.monotonic() + args.timeout
    idle_since = None
    while (left := deadline - time.monotonic()) > 0:
        # 已经 idle 时每秒复核一次；否则让 tern 自己等，不轮询。
        done = tern("agents", "wait", args.block, "--until", "idle,waiting_input",
                    "--timeout", str(max(1, int(left)) if idle_since is None else 1), "--json")
        if done.returncode == 124:
            idle_since = None
            continue
        if done.returncode:
            status = exit_status(args.block)
            if status is None:
                raise RuntimeError(done.stderr.strip() or "tern agents wait 失败")
            return {"state": "exited", "status": status}
        state = json.loads(done.stdout)["state"]
        if state != "idle":
            return {"state": state}
        now = time.monotonic()
        idle_since = now if idle_since is None else idle_since
        if now - idle_since >= SETTLE:
            return {"state": "idle"}
        time.sleep(1)
    return {"state": "timeout"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="在编排者旁边新开窗格并启动 CLI")
    p.add_argument("--cwd", required=True)
    p.add_argument("--beside", default=os.environ.get("TERN_PANE"), help="默认为当前窗格")
    p.add_argument("--direction", choices=["right", "down"], default="right")
    p.add_argument("command", nargs="+", help="-- 之后写 CLI、参数与 prompt")
    p.set_defaults(func=run)
    p = sub.add_parser("send", help="向窗格粘贴文本并回车")
    p.add_argument("block")
    p.add_argument("text")
    p.set_defaults(func=send)
    p = sub.add_parser("wait", help="等到稳定 idle、等待输入、退出或超时")
    p.add_argument("block")
    p.add_argument("--timeout", type=int, default=100)
    p.set_defaults(func=wait)
    args = parser.parse_args()
    if args.cmd == "run" and not args.beside:
        parser.error("不在 Tern 窗格内，请用 --beside 指定窗格")
    try:
        print(json.dumps(args.func(args), ensure_ascii=False))
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"Tern 窗格操作失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
