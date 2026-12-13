#!/usr/bin/env bash
# dispatch preflight: 探测 multiplexer、worker CLI、可用 pairs，输出 JSON。
# 配置优先级：DISPATCH_PAIRS > FARM_PAIRS > ~/.config/dispatch/pairs > ~/.config/farm/pairs > builtin。
set -u

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "${HERDR_ENV:-}" = "1" ] && command -v herdr >/dev/null 2>&1; then
  mux="herdr"
elif [ -n "${HC_TERMINAL_ID:-}" ] && command -v hc >/dev/null 2>&1; then
  mux="herdr-app"
elif [ -n "${TMUX:-}" ] && command -v tmux >/dev/null 2>&1; then
  mux="tmux"
else
  mux="none"
fi

clis=()
for c in pi omp claude codex grok; do
  command -v "$c" >/dev/null 2>&1 && clis+=("$c")
done

outdated=""
self_terminal=""
if [ "$mux" = "herdr" ]; then
  outdated="$(herdr integration status 2>/dev/null | grep -E '^(pi|omp|claude|codex|grok): outdated' | cut -d: -f1 | paste -sd' ' -)"
elif [ "$mux" = "herdr-app" ]; then
  self_terminal="$(hc get "$HC_TERMINAL_ID" --json 2>/dev/null)"
fi

exec python3 -I - "$script_dir" "$mux" "${clis[*]-}" "$outdated" "$self_terminal" "$@" <<'PYTHON'
import json
import os
import subprocess
import sys

sys.path.insert(0, sys.argv[1])
from pair_config import load_pairs

mux, clis, stale, self_terminal = sys.argv[2:6]
options = sys.argv[6:]
warnings = []
herdr_app = None
if mux == "herdr-app":
    try:
        labels = json.loads(self_terminal)["labels"]
        if labels["herdr.space"] and labels["herdr.tab"]:
            herdr_app = {"space": labels["herdr.space"], "tab": labels["herdr.tab"]}
    except (ValueError, KeyError, TypeError):
        pass
    if not herdr_app:
        try:
            listing = subprocess.run(["herdr-app", "ls"], capture_output=True, text=True,
                                     timeout=5, check=True)
            tree = json.loads(listing.stdout)
            herdr_app = next((
                {"space": space["id"], "tab": tab["id"]}
                for space in tree.get("spaces") or [] if space.get("id")
                for tab in space.get("tabs") or [] if tab.get("id")
                for term in tab.get("terminals") or []
                if term.get("terminal") == os.environ["HC_TERMINAL_ID"]
            ), None)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError, KeyError):
            pass
    if not herdr_app:
        warnings.append("当前终端缺少 Herdr App 的 space/tab，herdr-pane 入口不可用")

if options == ["--named"]:
    kind, path, pairs = "named", None, []
elif not options:
    try:
        kind, path, pairs = load_pairs()
    except (OSError, ValueError) as error:
        sys.exit(f"读取 pairs 失败：{error}")
else:
    sys.exit("用法：preflight.sh [--named]")

if stale:
    warnings.append(f"herdr integration outdated: {stale}（跑 herdr integration install 更新）")
if not clis:
    warnings.append("未发现任何 worker CLI（pi/omp/claude/codex/grok）")
if kind not in ("named", "builtin") and not pairs:
    warnings.append(f"pairs 为空：检查 {path}")

print(json.dumps({
    "mux": mux,
    "clis": clis.split(),
    "pairs": [] if kind == "builtin" else pairs,
    "pairsFile": path,
    "pairsSource": kind,
    "herdrApp": herdr_app,
    "warnings": warnings,
}, ensure_ascii=False))
PYTHON
