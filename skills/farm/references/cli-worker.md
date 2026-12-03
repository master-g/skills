# CLI 后端：worker CLI 进程

适用于该 brief 选中 CLI 入口的情况。worker 是 pi / claude / codex / grok 的 CLI 进程,跑在 herdr pane 里或无头运行。SKILL.md「红线」决定哪个 CLI 能用哪种方式。确认计划中的 harness 决定使用哪个 CLI。

SKILL.md 四个动作在本后端的对应:

| 动作     | herdr pane                                                         | headless（仅 Pi）                                             |
| -------- | ------------------------------------------------------------------ | ------------------------------------------------------------- |
| 启动     | `herdr agent start` + `herdr agent prompt`                         | `headless.sh run`                                             |
| 完成信号 | `agent prompt --wait` 返回且状态为 idle/done（见「等待」）         | `headless.sh wait` 返回 `done`                                |
| 取现场   | `herdr agent read <pane-id> --source recent-unwrapped --lines 120` | `.farm/<task>.log`                                            |
| 修正     | 对同一 agent 再 `agent prompt`                                     | 修正追加进 brief,清标记后 `headless.sh run <task> <model> -c` |

## Preflight

按 brief 核对环境。当次点名用 `preflight.sh --named`，只探测 mux 和 CLI；其余用 `preflight.sh` 同时读取 pairs。脚本位于本技能目录，输出 JSON。

- `mux`: `herdr` | `tmux` | `none`，表示当前环境
- `clis`: 可用的 worker CLI
- `pairs`: orchestrator→worker 对,匹配规则见 SKILL.md「worker 模型」
- `warnings`: 如 herdr integration outdated(提示用户跑 `herdr integration install <cli>`,可继续,但 agent 状态判定可能失真——显式告知用户)

选型前核对当前入口的模型目录。点名时将同一约束传给 `entry_plan.py --named`；使用固定映射时核对配置来源及匹配项。

SKILL.md「确认屏」里每个 worker 的运行位置写成:cli:model、无头,或 herdr 下复用哪个 pane / 新开。

## 派发

按每份已确认计划的 `entry` 选择启动、等待、取现场和修正的方式。文本和截图使用同一规则。若入口不可用，重新展示受影响的计划并确认。

| 计划入口         | 环境           | 启动                                                                                                         |
| ---------------- | -------------- | ------------------------------------------------------------------------------------------------------------ |
| `herdr-pane`     | Herdr          | 按「herdr pane 复用」取得 pane_id，再运行 `herdr agent prompt <pane-id> "<prompt>" --wait --timeout 1800000` |
| `headless`（Pi） | tmux           | `tmux new-window -d -c "$PWD" -n farm-<task> "sh '<skill>/headless.sh' run <task> <model>"`                  |
| `headless`（Pi） | Herdr 或无 mux | `nohup sh '<skill>/headless.sh' run <task> <model> >/dev/null 2>&1 &`                                        |

**无头派发**一律经本技能目录的 `headless.sh` 启动(`<skill>` 为其绝对路径)。启动命令只由纯单词和单引号组成,fish/zsh/bash 都能解析;退出码、日志、pid 和 pi 的进程组 id 由脚本在 sh 里写入 `.farm/<task>.{exit,log,pid,pgid}`,手写 `; echo DONE_$?` 之类的 shell 哨兵在 fish 里会让整行不执行。每次派发前先 `rm -f .farm/<task>.pid .farm/<task>.exit .farm/<task>.pgid` 清掉上一轮标记。要提前结束无头 worker,运行 `sh '<skill>/headless.sh' stop <task>`:它结束 pi 和它派生的全部进程(先 TERM,10 秒后仍在就 KILL),打印 `stopped` 或 `killed`;任务已结束时打印 `not-running`。

**herdr pane 复用**(单 worker 时一个 farm 会话只维护一个 worker pane;池见下文「池」):

1. `herdr agent list`,筛 `tab_id == $HERDR_TAB_ID` 且 `agent == <cli>` 且 `cwd == $PWD` 且 `agent_status` 为 `idle`/`done` 的 agent(排除 `pane_id == $HERDR_PANE_ID` 即自己)。
2. 先核对候选 pane 的模型和档位。仅将两项都与计划一致的 pane 交给用户选择；不匹配或无法核实时转到新开流程。匹配时问用户:复用这个 pane(列出 pane_id / name / terminal_title)还是新开。复用时先重置会话再派发:`herdr agent prompt <pane-id> "<reset-cmd>" --wait --timeout 60000`,reset-cmd 见下表;`--wait` 返回 `agent_prompt_stalled` 属正常(斜杠命令不产生 working 态),继续即可。
3. 没有可复用的 pane 或用户选新开 → `herdr pane split --current --direction right --cwd "$PWD" --no-focus`(从返回 JSON 的 `.result.pane.pane_id` 读 pane id)→ `herdr agent start <name> --kind <cli> --pane <pane-id> -- <modelflag> <档位参数>`。`<name>` 须匹配 `^[a-z][a-z0-9_-]{0,31}$`，取任务名，不合规时改写（如 `332-switch` → `w332-switch`）。
4. 后续 `agent prompt` 一律用 pane_id 做目标(复用的 pane 名字是旧任务名,不可靠);记住 pane_id,收尾要用。

Grok 启动时使用计划中的完整 ID，每次启动须取得用户对本次进程的明确确认，复用同模型会话用 `/new`。Codex 的启动同样逐次确认。Codex 一律带 `--dangerously-bypass-approvals-and-sandbox`（即 yolo）启动，pane 里不再弹审批；复用 codex pane 前在第 2 步一并用 `/status` 核对审批策略为 never、沙箱为 danger-full-access，不符就新开。

worker CLI 通用斜杠命令(用 `agent prompt` 发送,等价于用户在 pane 里输入):

| 动作              | pi         | claude     | codex      |
| ----------------- | ---------- | ---------- | ---------- |
| 清空上下文/新会话 | `/new`     | `/clear`   | `/new`     |
| 压缩上下文        | `/compact` | `/compact` | `/compact` |
| 退出              | `/exit`    | `/exit`    | `/exit`    |

修正轮次上下文太长时,先发 `/compact` 再发修正 brief,不用重开 pane。

modelflag 见下表。计划的 variant 为空时省略档位参数；指定档位时按计划中已核实的 variant_input 传入该值（如通过模型引用传档位，合并到 modelflag）。启动和重启用同一规则。

| cli    | herdr pane                                              | 无头               |
| ------ | ------------------------------------------------------- | ------------------ |
| pi     | `--model <model>`                                       | `headless.sh` 内置 |
| claude | `--model <model>`                                       | 禁用(见红线)       |
| grok   | `-m <model>`                                            | 禁用(见红线)       |
| codex  | `-m <model> --dangerously-bypass-approvals-and-sandbox` | 禁用(见红线)       |

`herdr agent start` 返回 `agent_not_ready`:用 `herdr agent get <name>` 查看,通常是登录或 trust 提示,报告用户处理。

已启动的判据——herdr:`agent prompt --wait` 没有返回 `agent_prompt_stalled`;无头:派发后立即开始下文的 `wait`,首次返回不是 `not-started`。

## 等待

worker 结束(herdr:`agent prompt` 返回且 `herdr agent get <name>` 的 `agent_status` 为 `idle`/`done`;无头:`headless.sh wait` 返回 `done`)后进入 SKILL.md「门禁」。herdr 的 `--wait` 在 worker 等审批(`blocked`)时也会返回:告诉用户到哪个 pane 批准,然后每 20 秒查一次 `agent_status`,直到 `idle`/`done`。无头等待是分段的,每段最长 100 秒,按结果分支:

| `sh '<skill>/headless.sh' wait <task>` | 含义与动作                                                                                                                                                                             |
| -------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `done <code>`(退出码 0)                | worker 已退出,进入门禁                                                                                                                                                                 |
| `running`(2)                           | 再调一次;累计超过 30 分钟仍 running → 读 `.farm/<task>.log` 尾部,向用户报告并问是否继续等;用户决定不再等 → `sh '<skill>/headless.sh' stop <task>`,该任务按门禁的升级处理,附上 log 尾部 |
| `not-started`(3)                       | 15 秒内脚本没写 pid,启动命令从未执行:查 tmux 窗口 / 后台命令输出 / pane 内容找原因,修正后重发(pane 里重发前先 `herdr pane send-keys <pane> ctrl+c` 清掉提示符残留),不计入修正轮次      |
| `dead`(4)                              | 外层 sh 消失且没写退出码(被 KILL 或崩溃),pi 可能还在运行:先 `sh '<skill>/headless.sh' stop <task>` 结束残留进程,再读 log,按门禁的「报告缺失」处理                                      |

## 收尾

只对本次使用的 worker pane 询问是否关闭（`herdr pane close <pane-id>`）；用户未确认时保留。

## 池

k ≥ 2 时在 [worker 池](pool.md) 之上补充本后端的做法。子任务 i 的 headless 标记是 `.farm/<task>-<i>.{pid,exit,log,pgid}`,提前结束用 `sh '<skill>/headless.sh' stop <task>-<i>`。

派发:

- `herdr-pane`：每个使用该入口的槽一个 pane。复用哪个、新开几个已在确认屏定下,不再逐个询问:复用前按「herdr pane 复用」核对模型与档位，确认匹配后重置。新开的槽使用独立 pane。槽位接新子任务前，重新核对该 brief 的入口、harness、模型和档位。全部一致才复用并发 reset-cmd；否则按新计划的后端和授权启动 worker。派发用 `herdr agent prompt <pane-id> "<prompt>" --wait --until working --until blocked --timeout 15000`:确认已开工就返回,不等完成。
- `headless`：按「派发」中对应环境的无头命令,task 取 `<task>-<i>`,tmux 窗口名 `farm-<task>-<i>`。

等待:轮流检查未完成的 worker,哪个先结束就先审计哪个。

- `herdr-pane`：`herdr agent wait <pane-id> --timeout 10000`。返回 idle / done 表示已结束;timeout 表示仍在运行;blocked 表示在等审批,告诉用户是哪个 pane,然后继续检查其他 worker。
- 无头:派发后先对每个子任务跑一次 `sh '<skill>/headless.sh' wait <task>-<i> 20`,用来识别 not-started;之后轮询用 `wait <task>-<i> 5`。返回值的处理同「等待」。

单个 worker 累计运行超过 30 分钟的处理同「等待」。

修正:无头修正不带 `-c`。同一目录里跑过多个 pi,`-c` 接上的“上一个会话”不一定是这个子任务的。修正内容已追加进子 brief,新会话读 brief 即可。

集成门禁通过后，按「收尾」处理本次使用的 worker pane。
