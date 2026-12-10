# CLI 后端：worker CLI 进程

适用于该 brief 选中 CLI 入口的情况。worker 是 pi / omp / claude / codex / grok 的 CLI 进程,跑在 Herdr 的可见窗格里(Herdr TUI 的 pane 或 Herdr App 的窗格,计划入口都叫 `herdr-pane`)或无头运行。SKILL.md「红线」决定哪个 CLI 能用哪种方式。确认计划中的 harness 决定使用哪个 CLI。

SKILL.md 四个动作在本后端的对应:

| 动作     | Herdr TUI pane                                                     | Herdr App 窗格（见「Herdr App」）         | headless（仅 Pi / OMP）                                                                           |
| -------- | ------------------------------------------------------------------ | ----------------------------------------- | ------------------------------------------------------------------------------------------------- |
| 启动     | `herdr agent start` + `herdr agent prompt`                         | `hc run --bg` + `hc send --wait`          | `headless.sh run`                                                                                 |
| 完成信号 | `agent prompt --wait` 返回且状态为 idle/done（见「等待」）         | `hc wait <t>` 返回 idle/done              | `headless.sh wait` 返回 `done`                                                                    |
| 取现场   | `herdr agent read <pane-id> --source recent-unwrapped --lines 120` | `hc read --lines 120 <t>`                 | `.farm/<task>.log`                                                                                |
| 修正     | 对同一 agent 再 `agent prompt`                                     | 对同一终端 `hc send --wait`，再 `hc wait` | 修正追加进 brief,清标记后 `headless.sh run [--harness omp] [--thinking <档位>] <task> <model> -c` |

## Preflight

按 brief 核对环境。当次点名用 `preflight.sh --named`，只探测 mux 和 CLI；其余用 `preflight.sh` 同时读取 pairs。脚本位于本技能目录，输出 JSON。

- `mux`: `herdr`（Herdr TUI）| `herdr-app`（Herdr App）| `tmux` | `none`，表示当前环境
- `herdrApp`: 仅 `herdr-app` 时有值，编排者终端所在的 `{space, tab}`，启动可见 worker 要用；为 null 时 `herdr-pane` 入口不可用，原因在 warnings
- `clis`: 可用的 worker CLI
- `pairs`: orchestrator→worker 对,匹配规则见 SKILL.md「worker 模型」
- `warnings`: 如 herdr integration outdated(提示用户跑 `herdr integration install <cli>`,可继续,但 agent 状态判定可能失真——显式告知用户)

选型前核对当前入口的模型目录。点名时将同一约束传给 `entry_plan.py --named`；使用固定映射时核对配置来源及匹配项。

SKILL.md「确认屏」里每个 worker 的运行位置写成:cli:model、无头,或 herdr 下复用哪个 pane / 新开。

## 派发

按每份已确认计划的 `entry` 选择启动、等待、取现场和修正的方式。文本和截图使用同一规则。若入口不可用，重新展示受影响的计划并确认。

| 计划入口               | 环境                          | 启动                                                                                                                            |
| ---------------------- | ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `herdr-pane`           | Herdr TUI                     | 按「herdr pane 复用」取得 pane_id，再运行 `herdr agent prompt <pane-id> "<prompt>" --wait --timeout 1800000`                    |
| `herdr-pane`           | Herdr App                     | 按「Herdr App」启动并发送 prompt                                                                                                |
| `headless`（Pi / OMP） | tmux                          | `tmux new-window -d -c "$PWD" -n farm-<task> "sh '<skill>/headless.sh' run [--harness omp] [--thinking <档位>] <task> <model>"` |
| `headless`（Pi / OMP） | Herdr TUI、Herdr App 或无 mux | `nohup sh '<skill>/headless.sh' run [--harness omp] [--thinking <档位>] <task> <model> >/dev/null 2>&1 &`                       |

**无头派发**一律经本技能目录的 `headless.sh` 启动(`<skill>` 为其绝对路径，harness 为 `omp` 时传 `--harness omp`，指定档位时传 `--thinking <档位>`；省略 `--harness` 默认 `pi`)。启动命令只由纯单词和单引号组成,fish/zsh/bash 都能解析;退出码、日志、pid 和 worker 的进程组 id 由脚本在 sh 里写入 `.farm/<task>.{exit,log,pid,pgid}`,手写 `; echo DONE_$?` 之类的 shell 哨兵在 fish 里会让整行不执行。每次派发前先 `rm -f .farm/<task>.pid .farm/<task>.exit .farm/<task>.pgid` 清掉上一轮标记。要提前结束无头 worker,运行 `sh '<skill>/headless.sh' stop <task>`:它结束 worker 和它派生的全部进程(先 TERM,10 秒后仍在就 KILL),打印 `stopped` 或 `killed`;任务已结束时打印 `not-running`。

**herdr pane 复用**(Herdr TUI;Herdr App 见「Herdr App」。单 worker 时一个 farm 会话只维护一个 worker pane;池见下文「池」):

1. `herdr agent list`,筛 `tab_id == $HERDR_TAB_ID` 且 `agent == <cli>` 且 `cwd == $PWD` 且 `agent_status` 为 `idle`/`done` 的 agent(排除 `pane_id == $HERDR_PANE_ID` 即自己)。
2. 先核对候选 pane 的模型和档位。仅将两项都与计划一致的 pane 交给用户选择；不匹配或无法核实时转到新开流程。匹配时问用户:复用这个 pane(列出 pane_id / name / terminal_title)还是新开。复用时先重置会话再派发:`herdr agent prompt <pane-id> "<reset-cmd>" --wait --timeout 60000`,reset-cmd 见下表;`--wait` 返回 `agent_prompt_stalled` 属正常(斜杠命令不产生 working 态),继续即可。
3. 没有可复用的 pane 或用户选新开 → `herdr pane split --current --direction right --cwd "$PWD" --no-focus`(从返回 JSON 的 `.result.pane.pane_id` 读 pane id)→ `herdr agent start <name> --kind <cli> --pane <pane-id> -- <modelflag> <档位参数>`。`<name>` 须匹配 `^[a-z][a-z0-9_-]{0,31}$`，取任务名，不合规时改写（如 `332-switch` → `w332-switch`）。
4. 后续 `agent prompt` 一律用 pane_id 做目标(复用的 pane 名字是旧任务名,不可靠);记住 pane_id,收尾要用。

Grok 启动时使用计划中的完整 ID，每次启动须取得用户对本次进程的明确确认，复用同模型会话用 `/new`。Codex 的启动同样逐次确认。Codex 一律带 `--approve-for-me` 启动：审批请求交给 codex 的自动审核，沙箱为 workspace-write（写操作限于项目目录）。被自动审核拒绝或被沙箱挡住的命令按门禁处理。在 Herdr App 里 codex 还要加 `--no-daemon`，否则它的命令跑在 herdr-core 之外。复用 codex pane 前在第 2 步一并用 `/status` 核对沙箱为 workspace-write、审批由自动审核处理，核对不了就新开。

worker CLI 通用斜杠命令(用 `agent prompt` 发送,等价于用户在 pane 里输入):

| 动作              | pi         | omp        | claude     | codex      |
| ----------------- | ---------- | ---------- | ---------- | ---------- |
| 清空上下文/新会话 | `/new`     | `/new`     | `/clear`   | `/new`     |
| 压缩上下文        | `/compact` | `/compact` | `/compact` | `/compact` |
| 退出              | `/exit`    | `/exit`    | `/exit`    | `/exit`    |

修正轮次上下文太长时,先发 `/compact` 再发修正 brief,不用重开 pane。

modelflag 见下表。计划的 variant 为空时省略档位参数；指定档位时按计划中已核实的 variant_input 传入该值（如 `omp` 用 `--thinking <档位>`，或通过模型引用传档位并合并到 modelflag）。启动和重启用同一规则。

| cli    | herdr pane                    | 无头                                                 |
| ------ | ----------------------------- | ---------------------------------------------------- |
| pi     | `--model <model>`             | `headless.sh` 内置                                   |
| omp    | `--model <model>`             | `headless.sh run --harness omp`（支持 `--thinking`） |
| claude | `--model <model>`             | 禁用(见红线)                                         |
| grok   | `-m <model>`                  | 禁用(见红线)                                         |
| codex  | `-m <model> --approve-for-me` | 禁用(见红线)                                         |

`herdr agent start` 返回 `agent_not_ready`:用 `herdr agent get <name>` 查看,通常是登录或 trust 提示,报告用户处理。

已启动的判据——herdr:`agent prompt --wait` 没有返回 `agent_prompt_stalled`;无头:派发后立即开始下文的 `wait`,首次返回不是 `not-started`。

## Herdr App

preflight 的 `mux` 为 `herdr-app` 时，worker 由 herdr-core 的 `hc` 管理，`herdr agent` 系列命令看不到这些终端。`<t>` 是 `hc run` 返回的 `address`（如 `t7`）或 `--name`。命令细节以 `hc --skill` 的当前输出为准。

1. 可见：`hc run` 启动的终端默认没有窗格，不满足红线。启动时带上 preflight 输出的 `herdrApp`：`--label herdr.space=<space> --label herdr.tab=<tab>`，worker 会作为新窗格出现在编排者所在的标签页，不抢焦点。启动后用 `herdr-app ls` 确认该终端有 `pane`。不用 `herdr-app do pane.split`：它默认拆用户焦点所在的窗格，可能在别的 space。
2. 启动：`hc run --bg --name <name> --cwd "$PWD" --label herdr.space=<space> --label herdr.tab=<tab> -- <cli> <modelflag> <档位参数>`，`<name>` 规则同「herdr pane 复用」第 3 步。接着 `hc wait <t>` 等它就绪（返回 idle），再 `hc send --wait <t> "<prompt>"`；跳过就绪等待，任务可能在 CLI 还没起来时丢失。就绪等待返回 `blocked` 或进程已退出，多半是登录或 trust 提示：`hc read <t>` 取屏幕，报告用户处理。
3. 已启动的判据：`send --wait` 的结果里 `started` 为 true。它后面附带的等待返回 `timeout` 时转到第 4 步继续等；返回 `not_started` 时先 `hc read <t>` 再决定，不盲目重发。
4. 等待：每次工具调用只跑一个 `hc wait <t>`，不写循环，不用 sleep 轮询。返回的 `status` 为 `idle`/`done` 时进入门禁。`reason: timeout`（默认 180 秒）是例行返回，下一次工具调用再等。`blocked` 表示在等审批：告诉用户到哪个窗格处理，再继续等。`error` 或进程退出：`hc read` 取现场，按门禁的「报告缺失」处理。
5. 修正和重置：`hc send --wait <t> "<prompt>"`，之后同第 4 步；重置发 reset-cmd（见下文斜杠命令表）。worker 处于 `blocked` 时 `send` 会被拒绝，不加 `--force` 绕过审批。
6. 复用：`hc ls --json` 筛 `parent == $HC_TERMINAL_ID`、`agent == <cli>`、`cwd == $PWD`、状态为 idle/done 的终端，之后同「herdr pane 复用」第 2 步：核对模型与档位、问用户、先重置再派发。
7. 状态上报：`hc wait` 靠 CLI 自己上报状态。已实测 pi、codex 会上报；`hc get <t>` 的 `status` 一直为 null 的 CLI 没有完成信号，不用本入口，报告用户。
8. 生命周期：worker 是编排者终端的子终端，编排者会话结束或其窗格被关时一并结束（用户选定，不加 `--outlive-parent`：没有编排者就没人验收）。确认屏提醒用户 worker 运行期间不要关闭编排者会话。关闭用 `hc kill <t>` 再 `hc rm <t>`，窗格随之关闭。只处理本次 farm 启动的终端。

## 等待

worker 结束(Herdr App 见「Herdr App」第 4 步;herdr:`agent prompt` 返回且 `herdr agent get <name>` 的 `agent_status` 为 `idle`/`done`;无头:`headless.sh wait` 返回 `done`)后进入 SKILL.md「门禁」。herdr 的 `--wait` 在 worker 等审批(`blocked`)时也会返回:告诉用户到哪个 pane 批准,然后每 20 秒查一次 `agent_status`,直到 `idle`/`done`。无头等待是分段的,每段最长 100 秒,按结果分支:

| `sh '<skill>/headless.sh' wait <task>` | 含义与动作                                                                                                                                                                             |
| -------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `done <code>`(退出码 0)                | worker 已退出,进入门禁                                                                                                                                                                 |
| `running`(2)                           | 再调一次;累计超过 30 分钟仍 running → 读 `.farm/<task>.log` 尾部,向用户报告并问是否继续等;用户决定不再等 → `sh '<skill>/headless.sh' stop <task>`,该任务按门禁的升级处理,附上 log 尾部 |
| `not-started`(3)                       | 15 秒内脚本没写 pid,启动命令从未执行:查 tmux 窗口 / 后台命令输出 / pane 内容找原因,修正后重发(pane 里重发前先 `herdr pane send-keys <pane> ctrl+c` 清掉提示符残留),不计入修正轮次      |
| `dead`(4)                              | 外层 sh 消失且没写退出码(被 KILL 或崩溃),worker 可能还在运行:先 `sh '<skill>/headless.sh' stop <task>` 结束残留进程,再读 log,按门禁的「报告缺失」处理                                  |

## 收尾

只对本次使用的 worker pane 询问是否关闭（Herdr TUI 用 `herdr pane close <pane-id>`，Herdr App 用 `hc kill <t>` 再 `hc rm <t>`）；用户未确认时保留。

## 池

k ≥ 2 时在 [worker 池](pool.md) 之上补充本后端的做法。子任务 i 的 headless 标记是 `.farm/<task>-<i>.{pid,exit,log,pgid}`,提前结束用 `sh '<skill>/headless.sh' stop <task>-<i>`。

派发:

- `herdr-pane`：每个使用该入口的槽一个 pane。复用哪个、新开几个已在确认屏定下,不再逐个询问:复用前按「herdr pane 复用」核对模型与档位，确认匹配后重置。新开的槽使用独立 pane。槽位接新子任务前，重新核对该 brief 的入口、harness、模型和档位。全部一致才复用并发 reset-cmd；否则按新计划的后端和授权启动 worker。派发用 `herdr agent prompt <pane-id> "<prompt>" --wait --until working --until blocked --timeout 15000`:确认已开工就返回,不等完成。Herdr App 里每个槽按「Herdr App」启动，派发用 `hc send --wait <t> "<prompt>" --timeout 15`，`started` 为 true 即返回处理下一个槽。
- `headless`：按「派发」中对应环境的无头命令,task 取 `<task>-<i>`,tmux 窗口名 `farm-<task>-<i>`。

等待:轮流检查未完成的 worker,哪个先结束就先审计哪个。

- `herdr-pane`（Herdr App）：每次工具调用跑一个 `hc wait --children any`，返回哪个 worker 的消息就处理哪个；状态的处理同「Herdr App」第 4 步。不对各终端逐个轮询。
- `herdr-pane`（Herdr TUI）：`herdr agent wait <pane-id> --timeout 10000`。返回 idle / done 表示已结束;timeout 表示仍在运行;blocked 表示在等审批,告诉用户是哪个 pane,然后继续检查其他 worker。
- 无头:派发后先对每个子任务跑一次 `sh '<skill>/headless.sh' wait <task>-<i> 20`,用来识别 not-started;之后轮询用 `wait <task>-<i> 5`。返回值的处理同「等待」。

单个 worker 累计运行超过 30 分钟的处理同「等待」。

修正:无头修正不带 `-c`。同一目录里跑过多个 pi / omp,`-c` 接上的“上一个会话”不一定是这个子任务的。修正内容已追加进子 brief,新会话读 brief 即可。

集成门禁通过后，按「收尾」处理本次使用的 worker pane。
