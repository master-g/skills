# 无头后端（Codex / Pi / OMP）

适用于计划入口为 `headless` 的 `codex` / `pi` / `omp` worker。全部生命周期经 `<skill>/scripts/headless.sh` 执行（必须用 `sh` 调用，确保 fish/zsh/bash 均只需解析纯单词）。遵循 `SKILL.md`「红线」：`codex` 无头首次启动及返工重启前均须取得用户明确确认。

启动后记录任务的会话标识（`pi`/`omp` 记会话目录，`codex` 记 `.dispatch/<task>.session` 中的 `thread_id`）。对照计划核实实际 harness、完整模型 ID 和档位，日志缺少的字段标为未核实。返工复用同一任务名、工作目录与参数，只追加 `-c`。

## 四动作对照

| 动作     | 命令                                                                                                                                                                                                                                                 |
| :------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 启动     | `nohup sh '<skill>/scripts/headless.sh' run [--harness codex\|pi\|omp] [--thinking <档位>] --json [--brief <path>] [--image <path>]... <task> <model> >/dev/null 2>&1 &`（在 `tmux` 内可用 `tmux new-window -d -c "$PWD" -n dispatch-<task> "..."`） |
| 完成信号 | `sh '<skill>/scripts/headless.sh' wait <task> [seconds] [stall_seconds]` 返回 `done <code>`（退出码 `0`）                                                                                                                                            |
| 取现场   | 读 `.dispatch/<task>.log` 尾部                                                                                                                                                                                                                       |
| 修正     | 将门禁失败输出追加到 brief，经确认后（`codex` 必确认）以相同命令末尾追加 `-c` 启动                                                                                                                                                                   |

## 关键保障

- **原子清状态**：`headless.sh run` 会自动清理旧 `.dispatch/<task>.{exit,pid,pgid}`，杜绝漏删引发的假阳性早退。
- **独立会话隔离**：
  - `pi` / `omp`：脚本自动绑定 `--session-dir <cwd>/.dispatch/sessions/<task>`，`-c` 安全续接当前子任务。
  - `codex`：首次启动调用 `codex exec --approve-for-me --skip-git-repo-check -m <model> [-c model_reasoning_effort=<level>] [--json] [-i <image>]... -- <prompt>`（用 `--` 终结 `-i <FILE>...`，避免 prompt 被吞进图片列表），结束后自动从日志提取 `thread_id` 写入 `.dispatch/<task>.session`；`-c` 读取该文件调用 `codex exec resume ... -- <session_id> <prompt>`（绝不使用 `--last`，缺少 `.session` 时报错退出），保证并发池不串会话。
- **本地图片传递（`codex`）**：`local-image` 任务可重复传入 `--image <绝对路径>`，`headless.sh` 自动转交 `codex exec -i`（`pi`/`omp` 不支持 `--image`，传入会直接报错）。
- **用量与费用采集**：推荐默认带 `--json`（`pi`/`omp` 启用 `--mode json`，`codex` 启用 `codex exec --json`），结束后用 `python3 '<skill>/scripts/gate.py' usage --log .dispatch/<task>.log` 提取模型/会话 ID、轮次、工具调用数、token 与费用。
- **worktree 场景**：在 `.dispatch/worktrees/<task>` 目录内运行 `headless.sh`，用 `--brief` 指向主目录或 worktree 内的 brief 绝对路径。

## 等待分支处理

推荐分段等待 `wait <task> 100 180`（每段最多 100 秒；若日志连续 180 秒无新增字节则判定假死；`codex` 使用 `high`/`xhigh`/`ultra` 档位时可配 `--json` 并将 `stall_seconds` 放宽至 `300`）：

| 输出（退出码）      | 动作                                                                                                        |
| :------------------ | :---------------------------------------------------------------------------------------------------------- |
| `done <code>` (`0`) | worker 已退出，直接进入 `SKILL.md`「确定性门禁」                                                            |
| `running` (`2`)     | 再次调用 `wait`；累计超 30 分钟读 log 尾部并询问用户是否继续或 `stop`                                       |
| `not-started` (`3`) | 15 秒内未写 pid，启动未执行：查输出修正后重发，不计入修正轮次                                               |
| `dead` (`4`)        | 外层 `sh` 异常消失：先 `sh '<skill>/scripts/headless.sh' stop <task>` 清残留进程组，再读 log 按报告缺失处理 |
| `stalled` (`5`)     | 进程存活但日志长时间零增长：读 log 尾部判断是长命令还是卡死，确认卡死则 `stop <task>` 并升级或重试          |

提前终止：`sh '<skill>/scripts/headless.sh' stop <task>`（先发 TERM 给整个进程组，10 秒后仍在发 KILL）。
