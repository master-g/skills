# 可见窗格后端（Herdr App / Herdr TUI）

适用于计划入口为 `herdr-pane` 的 `codex`、`pi`、`omp`、`claude`、`grok` CLI 进程。遵循 `SKILL.md`「红线」：`claude` / `grok` 只能在可见窗格运行，`codex` / `pi` / `omp` 默认走无头、仅在用户显式指定 `--pane` 时进入本入口；`claude` / `codex` / `grok` 每次启动与返工重启前须取得本次外部 CLI 进程的明确确认。

启动前复核可见性。Herdr App 的 space/tab 须与 `plan.herdrApp` 相同。记录实际终端或 pane 标识、挂载结果与就绪状态，返工核对同一标识。

## 四动作对照

| 动作     | Herdr App（`mux == herdr-app`，走 `hc`）                            | Herdr TUI（`mux == herdr`，走 `herdr agent`）                        |
| :------- | :------------------------------------------------------------------ | :------------------------------------------------------------------- |
| 启动     | `hc run --bg ...` + `hc wait <t>` + `hc send --wait <t> "<prompt>"` | `herdr pane split` + `herdr agent start` + `herdr agent prompt`      |
| 完成信号 | `hc wait <t>` 返回 `idle` / `done`                                  | `herdr agent prompt --wait` 返回且 `agent_status` 为 `idle` / `done` |
| 取现场   | `hc read --lines 120 <t>`                                           | `herdr agent read <pane-id> --source recent-unwrapped --lines 120`   |
| 修正     | 对同一终端 `hc send --wait <t> "<prompt>"`，再 `hc wait <t>`        | 对同一 `pane-id` 再发 `herdr agent prompt`                           |

## CLI 模型与档位参数速查

计划 `variant` 为空时省略档位参数；指定档位时按计划的 `variant_input` 传入。

| CLI      | Herdr TUI 参数                                                    | Herdr App 额外参数     | 重置会话斜杠命令 |
| :------- | :---------------------------------------------------------------- | :--------------------- | :--------------- |
| `pi`     | `--model <model> [--thinking <level>]`                            | 同左                   | `/new`           |
| `omp`    | `--model <model> [--thinking <level>]`                            | 同左                   | `/new`           |
| `claude` | `--model <model>`                                                 | 同左                   | `/clear`         |
| `codex`  | `-m <model> --approve-for-me [-c model_reasoning_effort=<level>]` | **必加 `--no-daemon`** | `/new`           |
| `grok`   | `-m <model>`                                                      | 同左                   | `/new`           |

所有 CLI 均支持 `/compact`（修正轮次上下文过长时先压缩）和 `/exit`。

## Herdr App（`hc`）流程

命令细节以当前 `hc --skill` 为准；`<t>` 为 `hc run` 返回的 address（如 `t7`）或 `--name`（须匹配 `^[a-z][a-z0-9_-]{0,31}$`）。

1. **创建可见窗格**：必须带上 `preflight.sh` 输出的 `herdrApp` 标签，否则默认无窗格（不满足红线）：
   ```sh
   hc run --bg --name <name> --cwd "<工作目录>" \
     --label herdr.space=<space> --label herdr.tab=<tab> -- \
     <cli> <参数>
   ```
   启动后用 `herdr-app ls` 确认已挂载窗格（不用 `herdr-app do pane.split`）。
2. **就绪与派发**：先 `hc wait <t>` 等进入 `idle`，再 `hc send --wait <t> "<prompt>"`；确认返回 `started: true`。若就绪等待返回 `blocked`、`status: null` 或退出，先跑 `hc get <t> --json` 核对 `records`（如 Codex 在新目录或 worktree 启动时的 `startup/trust` 阻塞）并用 `hc read <t>` 取屏交用户处理，不替用户确认信任提示。
3. **等待**：每次工具调用只跑一次 `hc wait <t>`（多 worker 时用 `hc wait --children any`），禁止写循环或 sleep 轮询。`reason: timeout` 是例行检查，下一轮继续等；`blocked` 告知用户到哪个窗格处理；`idle`/`done` 进入 `SKILL.md`「确定性门禁」；`error` 或退出用 `hc read <t>` 取现场。
4. **复用**：`hc ls --json` 筛 `parent == $HC_TERMINAL_ID`、`agent == <cli>`、`cwd == <工作目录>`、状态 `idle`/`done`；核对模型与档位（codex 另用 `/status` 核对 `workspace-write` 与自动审核）且征得用户同意后，发重置命令再派发。
5. **状态上报检查**：`hc get <t>` 的 `status` 持续为 `null` 的 CLI 缺少完成信号，不得走本入口。worker 作为子终端随编排者生命周期结束（不加 `--outlive-parent`）。

## Herdr TUI（`herdr agent`）流程

1. **复用检查**：`herdr agent list` 筛同 `tab_id == $HERDR_TAB_ID`、同 `cli`、同 `cwd`、`idle`/`done` 且非自身 `pane_id` 的 pane；核对模型与档位并获用户确认后发重置命令（`--wait` 返回 `agent_prompt_stalled` 属正常）。
2. **新开窗格**：
   ```sh
   herdr pane split --current --direction right --cwd "<工作目录>" --no-focus
   herdr agent start <name> --kind <cli> --pane <pane-id> -- <参数>
   ```
   返回 `agent_not_ready` 时用 `herdr agent get <name>` 查登录/trust 提示交用户处理。
3. **派发与等待**：单 worker 用 `herdr agent prompt <pane-id> "<prompt>" --wait --timeout 1800000`；多 worker 池开局加 `--until working --until blocked --timeout 15000` 确认开工后轮流 `herdr agent wait <pane-id> --timeout 10000`。注意 `--wait` 在 `blocked` 审批态也会返回，须检查 `agent_status` 确认为 `idle`/`done` 才进门禁。

## 收尾

全部验收通过后，仅对本次新开的 worker 窗格询问用户是否关闭（Herdr App：`hc kill <t>` 再 `hc rm <t>`；Herdr TUI：`herdr pane close <pane-id>`）；未确认前保留。
