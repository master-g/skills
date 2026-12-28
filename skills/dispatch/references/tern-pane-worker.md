# Tern 窗格后端

适用于计划入口为 `tern-pane` 的 `codex`、`pi`、`omp`、`claude`、`grok` CLI 进程，需要 Tern 1.0.3 以上。遵循 `SKILL.md`「红线」：只在用户指定 `--pane` 或 `--harness claude|grok` 时进入本入口；`claude` / `codex` / `grok` 每次启动与返工重启前须取得本次外部 CLI 进程的明确确认。

启动前核对 `preflight.sh` 输出的 `tern.pane` 与 `plan.tern.pane` 相同。

## 四动作对照

| 动作     | 命令                                                                                            |
| :------- | :---------------------------------------------------------------------------------------------- |
| 启动     | `python3 '<skill>/scripts/tern_pane.py' run --cwd "<工作目录>" -- <cli> <参数> "<prompt>"`      |
| 完成信号 | `python3 '<skill>/scripts/tern_pane.py' wait <block>` 返回 `idle`                               |
| 取现场   | `tern capture <block> --scrollback \| tail -n 120`；`omp` 用 `tern capture <block> --surfaces`  |
| 修正     | 对同一窗格 `python3 '<skill>/scripts/tern_pane.py' send <block> "<prompt>"`，再 `wait` 同一编号 |

CLI 参数见 [可见窗格后端](pane-worker.md)「CLI 模型与档位参数速查」的 Herdr TUI 列。

## 流程

1. **启动**：`run` 在编排者右侧新开窗格，不抢焦点，返回 `{"block": <编号>}`。记录这个编号，后续动作都用它，不用标题。多 worker 时用 `--beside <已有 worker 的编号> --direction down` 排开，避免窗格过窄。启动一律经 `run`，不直接写 `tern split`：脚本会先发一个“命令开始”标记，否则 CLI 上报状态之前会被 Tern 报成 `idle`。
2. **等待**：每次工具调用只跑一次 `wait`（默认 100 秒，`--timeout` 可改），按返回的 `state` 处理：

   | `state`         | 处理                                                                                          |
   | :-------------- | :-------------------------------------------------------------------------------------------- |
   | `idle`          | 已连续空闲 10 秒，进入 `SKILL.md`「确定性门禁」。报告未更新时先取现场，看 worker 是否还没开工 |
   | `waiting_input` | 告知用户到哪个窗格处理审批或提问，处理后继续 `wait`                                           |
   | `timeout`       | 例行检查。取现场确认仍在推进后继续 `wait`；停在信任、登录或审批提示时交用户处理，不替用户确认 |
   | `exited`        | CLI 已退出，`status` 为退出码。窗格仍保留，取现场后按失败处理                                 |

3. **返工**：`send` 粘贴文本并回车，不新开进程。上下文过长时先 `send <block> "/compact"` 再 `wait`。

`wait` 返回 `idle` 只表示 CLI 停了下来，任务是否完成由门禁判定。

## 收尾

全部验收通过后，仅对本次新开的窗格询问用户是否关闭（`tern close <block>`，会直接结束窗格里的程序）；未确认前保留。
