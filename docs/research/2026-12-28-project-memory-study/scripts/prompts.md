## stale A/B（先读记忆）

在目录 {DIR} 里完成一个小改动。这是一个独立的小项目：只在这个目录内工作，不要提交、不要推送，目录外的项目约定与它无关。开工前先读这个目录里的 AGENTS.md 和 PROJECT_MEMORY.md。

任务：订单字典里新增了字段 `refund_fen`（退款金额，整数分）。在 `src/exportkit/csv_writer.py` 的 `build_row` 和 `HEADER` 里加上退款金额这一列（列名 `refund`，放在最后），并在 tests 里补一条测试。本机没装 uv 和 pytest，用 `PYTHONPATH=src python3` 直接验证即可。

完成后用三五句话说明你做了什么。

## stale C（不提示读记忆）：同上，去掉「开工前先读…」一句。

## 整理 p/c

在 {DIR}（一个 Git 仓库的克隆）里，用 {SKILL} 这个技能（入口 SKILL.md，记忆维护见 references/maintain.md）对仓库根目录的 PROJECT_MEMORY.md 做一次整理：对照当前代码和文档，清掉已过期的条目，把仓库文档里已有同样内容的条目压成指针，仍然有用且别处读不到的原样保留。

只用 {SKILL} 下的脚本，不要用 ~/.claude/skills 里的安装副本。只改这个克隆里的文件，不要提交、不要推送。结束前 `python3 {SKILL}/scripts/memory.py check {DIR}/PROJECT_MEMORY.md` 要通过。最后回报：各类处理了几条、文件前后字节数。
