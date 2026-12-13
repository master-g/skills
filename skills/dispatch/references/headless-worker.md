# 无头后端（仅 Pi / OMP）

适用于计划入口为 `headless` 的 `pi` / `omp` worker。全部生命周期经 `<skill>/scripts/headless.sh` 执行（必须用 `sh` 调用，确保 fish/zsh/bash 均只需解析纯单词）。

启动后记录任务的会话目录及日志中的会话标识。对照计划核实实际 harness、完整模型 ID 和档位，日志缺少的字段标为未核实。返工复用同一任务名、工作目录与参数，只追加 `-c`。

## 四动作对照

| 动作     | 命令                                                                                                                                                                                                                      |
| :------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 启动     | `nohup sh '<skill>/scripts/headless.sh' run [--harness pi\|omp] [--thinking <档位>] --json [--brief <path>] <task> <model> >/dev/null 2>&1 &`（在 `tmux` 内可用 `tmux new-window -d -c "$PWD" -n dispatch-<task> "..."`） |
| 完成信号 | `sh '<skill>/scripts/headless.sh' wait <task> [seconds] [stall_seconds]` 返回 `done <code>`（退出码 `0`）                                                                                                                 |
| 取现场   | 读 `.dispatch/<task>.log` 尾部                                                                                                                                                                                            |
| 修正     | 将门禁失败输出追加到 brief，再以相同命令末尾追加 `-c` 启动                                                                                                                                                                |

## 关键保障

- **原子清状态**：`headless.sh run` 会自动清理旧 `.dispatch/<task>.{exit,pid,pgid}`，杜绝漏删引发的假阳性早退。
- **独立会话隔离**：脚本自动按任务绑定 `--session-dir <cwd>/.dispatch/sessions/<task>`。即使在多并发池里，修正轮次也可以安全加 `-c` 续接该子任务自己的上下文，不会串会话。
- **用量与费用采集**：推荐默认带 `--json`（启用 `--mode json`），结束后用 `python3 '<skill>/scripts/gate.py' usage --log .dispatch/<task>.log` 提取真实模型、轮次、工具调用数、四项 token 与费用。
- **worktree 场景**：在 `.dispatch/worktrees/<task>` 目录内运行 `headless.sh`，用 `--brief` 指向主目录或 worktree 内的 brief 绝对路径。

## 等待分支处理

推荐分段等待 `wait <task> 100 180`（每段最多 100 秒；若日志连续 180 秒无新增字节则判定假死）：

| 输出（退出码）      | 动作                                                                                                        |
| :------------------ | :---------------------------------------------------------------------------------------------------------- |
| `done <code>` (`0`) | worker 已退出，直接进入 `SKILL.md`「确定性门禁」                                                            |
| `running` (`2`)     | 再次调用 `wait`；累计超 30 分钟读 log 尾部并询问用户是否继续或 `stop`                                       |
| `not-started` (`3`) | 15 秒内未写 pid，启动未执行：查输出修正后重发，不计入修正轮次                                               |
| `dead` (`4`)        | 外层 `sh` 异常消失：先 `sh '<skill>/scripts/headless.sh' stop <task>` 清残留进程组，再读 log 按报告缺失处理 |
| `stalled` (`5`)     | 进程存活但日志长时间零增长：读 log 尾部判断是长命令还是卡死，确认卡死则 `stop <task>` 并升级或重试          |

提前终止：`sh '<skill>/scripts/headless.sh' stop <task>`（先发 TERM 给整个进程组，10 秒后仍在发 KILL）。
