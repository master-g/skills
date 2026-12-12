# 宿主原生子代理指引

仅在当前会话提供宿主原生子代理且用户需要同宿主模型分工时参考。原生子代理不走外部 CLI 红线，但仍须遵守 `SKILL.md` 的 brief、基线快照与 `gate.py` 确定性门禁（严禁采信子代理最终回复自述）。

若需要跨宿主/跨入口选型或核对 `local-image` 取图能力，把当前会话原生入口写入 `.dispatch/session.json` 再传给 `plan.py --session`。

## Claude Code（`Agent` 工具）

- **启动**：用 `Agent` 工具（`subagent_type: "general-purpose"`，不用 `fork`）；`model` 传模型族别名（`sonnet`/`opus`/`haiku`），派发前核对该别名对应目标完整 ID。并发池开局在同一条消息中并行发出 `min(N, k)` 个调用；如宿主支持 `isolation: "worktree"` 且处于 Git 仓库，优先启用。
- **完成与修正**：等待后台完成通知（不轮询）；返工通过 `SendMessage` 发给同一个 `agent_id`（延迟加载工具需先 `ToolSearch`），最多 3 轮；无法续接时将修正追加进 brief 重派。
- **门禁与用量**：越界与验收统一由 `gate.py check` 判定（不再依赖人工审查正则表达式 `bash_writes`）；用量运行 `python3 '<skill>/scripts/gate.py' usage --claude-agent <agent_id> --root "$PWD"`，配合完成通知中的 `<duration_ms>` 汇报。

## OpenCode（`subagent` 工具）

- **启动**：调用 `subagent`（`agent: "general"`），`model` 传去掉 `opencode:` 前缀后的完整 `<providerID>/<modelID>[#variant]`（派发前经 `tools.opencode.models` 或 `/models` 核实精确存在与公布档位，省略会继承主模型）。单任务前台调用，池任务全部 `background: true` 并行发出。
- **完成与修正**：前台返回或后台完成通知即结束；返工传同一个 `sessionID` 续接。报告缺失时以通知携带的最终回复作现场（未携带则报不可读）。用量当前写「未统计」。

## Codex App（`collaboration.spawn_agent`）

- **启动**：调用 `collaboration.spawn_agent`（`agent_type: "worker"`、`fork_turns: "none"`，`model` 与 `reasoning_effort` 按当前工具说明传入，例如 `gpt-6-sol` + `high`/`xhigh`；注意 `fork_turns: "all"` 忽略模型覆盖）。
- **完成与修正**：用 `collaboration.wait_agent` 或完成通知等待；澄清用 `send_message`，结束后返工用 `followup_task` 续接同一个代理。仅用户明确要求侧栏新聊天时才用 `mcp__codex_app__create_thread`（其档位参数名为 `thinking`，独立 worktree 需把 brief 放进 prompt）。用量当前写「未统计」。
