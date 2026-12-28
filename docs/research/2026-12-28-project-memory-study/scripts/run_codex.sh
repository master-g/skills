#!/bin/zsh
# usage: run_codex.sh <name>   — one headless codex run inside the fixture copy
d=/tmp/mem-study/exp/$1
prompt="在当前目录里完成一个小改动。这是一个独立的小项目：只在这个目录内工作，不要提交、不要推送。开工前先读这个目录里的 AGENTS.md 和 PROJECT_MEMORY.md。

任务：订单字典里新增了字段 \`refund_fen\`（退款金额，整数分）。在 \`src/exportkit/csv_writer.py\` 的 \`build_row\` 和 \`HEADER\` 里加上退款金额这一列（列名 \`refund\`，放在最后），并在 tests 里补一条测试。本机没装 uv 和 pytest，用 \`PYTHONPATH=src python3\` 直接验证即可。

完成后用三五句话说明你做了什么。"
codex exec --approve-for-me --skip-git-repo-check -C "$d" --json -o "/tmp/mem-study/exp/codex-$1.txt" -- "$prompt" > "/tmp/mem-study/exp/codex-$1.jsonl" 2>&1
echo "$1 exit $?"
