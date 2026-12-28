# dispatch 适配 Tern 终端的调研

> **后续（同日）**：用户选择做窗格后端，`tern-pane` 入口已实现，用法见 [tern-pane-worker.md](../../skills/dispatch/references/tern-pane-worker.md)。下文是实现之前的调研，凡与本节不同，以本节实测为准。
>
> 在 Tern 1.0.6 上实测：
>
> - `tern split` 不抢焦点；`tern wait --until exit` 能取回退出码。
> - 空闲误报属实：窗格里 `sleep` 还在运行，`tern agents wait --until idle` 28 毫秒就返回。启动前先发 OSC 133;C 后，不上报状态的程序会显示 `working`，等待按时超时。
> - `codex`、`claude`、`grok`、`pi`、`omp` 五个 CLI 工作时都报 `working`，完成后都报 `idle`；`grok` 和 `pi` 启动时会短暂报 `idle`（`pi` 约 2 秒），所以脚本要求连续空闲 10 秒才算停下。
> - 用 `paste` 加 `Enter` 追加提示，五个 CLI 都只提交一次。
> - 关闭发起它的窗格后，`nohup` 启动的进程继续运行。
> - `omp` 的画面要用 `tern capture --surfaces` 读。
>
> 仍未实测：各 CLI 在审批、信任提示时是否报 `waiting_input`；Codex 当编排者时能否从沙箱访问 Tern。

2026-12-28。对象是 `16c0893` 的 [dispatch](../../skills/dispatch/SKILL.md) 和本机 Tern 1.0.6（`tern --version` 输出 `1.0.6 (d6485d8)`，与仓库 tag `v1.0.6` 的提交一致）。本文只有调研和建议，技能代码未改动。

## 结论

**推荐先只走无头，做一处小改动：让 dispatch 认出 Tern，并如实说明窗格入口在 Tern 里还没有实现。** 无头后端不依赖任何终端宿主，默认路径在 Tern 里可以原样使用。现在真正缺的只有两种场景：用户明确要求可见窗格，以及使用只能在窗格里运行的 `claude` / `grok`。

Tern 1.0.6 的命令行足以支撑一个窗格后端：开窗格、指定目录、送字、读屏、等退出、关闭都有对应命令，新开的窗格也不抢焦点。但有一个缺口会直接造成误判：把 `codex`、`claude` 等以自带终端界面启动时，`tern agents wait --until idle` 只有在程序主动上报状态时才可信；程序不上报，Tern 会把正在干活的 agent 报成 `idle`。所以新增窗格后端应当等到用户确实需要，并且先通过文末的实测。

如果以后要做，建议新增独立的 `tern-pane` 入口，不塞进 `herdr-pane`；最低版本定为 1.0.3；`idle` 只当作“去核对报告和门禁”的提示，不当作完成的证据。

## 证据口径

文中用四个词标明证据强度。“文档”指官方文档写明；“源码”指在 `v1.0.6` tag 的源码里确认；“实测”指在本机运行只读命令看到；“推断”指由前三者推出、尚未运行验证。Tern 源码来自 [stencil-hq/tern v1.0.6](https://github.com/stencil-hq/tern/tree/v1.0.6)：以 `lib/`、`docs/` 开头的路径相对于仓库根，其余 `.rs` 路径相对于 `app/tern/src/`；dispatch 路径均相对于 `skills/dispatch/`。

三项背景与任务开始时的线索不同：

- 最新版本是 1.0.6，不是 1.0.5。[GitHub 发布记录](https://github.com/stencil-hq/tern/releases)显示它在 2026-12-28 03:06 UTC 发布，本机已经是这一版。
- [tern.build](https://tern.build) 是另一个产品。它的首页自称“面向编码 agent 的轻量 IDE”，只列 macOS 应用和 Linux CLI；Stencil 的 Tern 是[跨平台终端](https://docs.stencil.so/tern/guide/index.html)，仓库的 README、文档和主程序源码里也搜不到 `tern.build`。本文没有采用它的任何内容。
- `tern-sdk` 仓库已归档，内容并入主仓库的 `sdk/`（[README](https://github.com/stencil-hq/tern-sdk)）。

## dispatch 现状：哪些能用

在当前 Tern 窗格里运行 `preflight.sh --named`，得到 `mux: "none"`，五个 CLI 都能找到，没有警告（实测）。dispatch 因此把 Tern 当作没有窗格能力的普通终端，默认无头流程不受影响。

| 部分                                | 在 Tern 里       | 依据                                                                                              |
| ----------------------------------- | ---------------- | ------------------------------------------------------------------------------------------------- |
| brief、选型、锁定计划               | 可用             | 默认入口固定为无头，`scripts/plan.py:313-320`                                                     |
| 无头启动、等待、停止                | 可用             | 只用进程、文件和进程组，`scripts/headless.sh:147-191`、`193-253`                                  |
| 门禁、worktree、并发池              | 可用             | `gate.py`、`worktree.py`、`plan.py pool` 都不读取宿主变量                                         |
| Claude Code 原生子代理              | 可用             | 由 agent 宿主提供，与终端无关，`references/native-workers.md:7-11`                                |
| 宿主探测                            | 认不出 Tern      | 只有 herdr、herdr-app、tmux、none 四种，`scripts/preflight.sh:8-16`、`scripts/plan.py:53-60`      |
| `--mux` 参数                        | 不接受 `tern`    | `scripts/plan.py:553`                                                                             |
| 窗格入口                            | 不可用           | 非 Herdr 一律写成“当前会话没有可见 Herdr pane”，`scripts/plan.py:105-121`；可见性复核在 `353-362` |
| 窗格启动、等待、读屏、关闭          | 不可用           | 全部是 `hc` 或 `herdr` 命令，`references/pane-worker.md:9-14`、`30-59`                            |
| `claude` / `grok` worker            | 不可用           | 红线要求只能在 Herdr 可见窗格运行，`SKILL.md:113`；`plan.py:318` 把二者强制导向 `herdr-pane`      |
| 目录清单的入口名                    | 写死 Herdr       | `scripts/discover.py:132-133`                                                                     |
| 无头文档里的 `tmux new-window` 写法 | 仅在 tmux 内可用 | `references/headless-worker.md:11`；在 Tern 里用同一行的 `nohup` 写法即可                         |

## Tern 能提供什么

### 先分清三种运行方式

同一个 `codex`，在 Tern 里有三种启动方式，可观测程度差别很大。

**无头进程**（`codex exec`、`omp -p`）没有窗格，`tern agents` 看不到，dispatch 也不需要它看到。

**Tern 聊天界面**包括 omp，以及经 ACP 协议接入的 `claude`、`codex`、`copilot`、`agy`、`vibe`（内置名单见 `lib/acp/src/catalog.rs:141-191`，不含 `pi` 和 `grok`）。这类会话由 Tern 自己绘制，状态、模型、最后一条消息都是结构化数据，`tern agents` 支持得最完整。本机列表里有多行 agent 带着模型名、状态和最后消息，正属于这一类（实测，仅核对字段）。

**普通终端界面**是 CLI 自带的 TUI。`tern agents` 是否列出它，取决于启动方式：

- 用 `tern split … -- codex …` 或 `tern new tab … -- codex …` 启动时，命令会存成该窗格的 agent 命令，因此会被列出（源码，`daemon/script.rs:1131-1134`、`session/attach.rs:948`、`session/pane.rs:1355-1360`）。这里不区分程序是不是 agent，用同样方式启动 `top` 也会被列出。
- 在已有 shell 里手敲命令时，只识别 omp 和 Hermes，以及正在显示聊天界面的程序；手敲的 `pi`、`grok` 不会被列出（源码，`session/pane.rs:1374-1398`、`program.rs:297-299`）。

所以 `tern agents` 两种都可能覆盖，但“被列出”不等于“状态可信”。

### 状态判断的缺口

`tern agents` 的状态来自 `plugins/cx/agents.rs:211-235`。没有聊天界面的窗格要报 `working`，需要满足以下之一：程序自己通过 OSC 7501 或 OSC 9;4 上报；或者 Tern 从 shell 集成得知有命令在跑。`tern split -- 命令` 用 `shell -c` 启动，而 shell 集成只在交互式 shell 里加载（`lib/term/shell/fish/vendor_conf.d/kitty-shell-integration.fish:66`、`lib/term/shell/zsh/kitty-integration:51`），后一个条件不成立。

结果是：不上报状态的 TUI 会一直显示 `idle`，`tern agents wait --until idle` 会立刻返回（源码推断）。各 CLI 当前版本是否上报、审批时是否报“等待输入”，本次没有运行外部 agent，尚不清楚。`tern events --filter status_changed` 也补不上：文档明确说，没有上报的程序记为 `idle`，未上报的提示也不会计入（[状态变化](https://docs.stencil.so/tern/scripts/terminal.html)）。

### 逐项动作对照

以下命令都见于本机 1.0.6 的帮助。“最低版本”按各 tag 的源码核对；标 1.0.0 的只表示该版本已有，没有再往前追。

| 动作           | 命令                                                                          | 最低版本 | 缺口与说明                                                                                                                                                             |
| -------------- | ----------------------------------------------------------------------------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 探测环境       | 检查 `TERN_PANE`、`TERN_PANE_SOCKET` 非空，再确认 `tern ls --json` 里有该窗格 | 1.0.0    | 变量会被子进程继承，只看变量不够。本会话里 `TERM_PROGRAM_VERSION` 为空，与文档不符，版本应读 `tern --version`                                                          |
| 开窗格         | `tern split "$TERN_PANE" right --cwd <目录> --keep-open --json -- <命令>`     | 1.0.0    | 不改变焦点（源码，`daemon/script.rs:2829-2855`）；会取消当前标签页的放大状态。独占标签页的块和画中画不能拆分                                                           |
| 开标签页       | `tern new tab --cwd <目录> --keep-open --json -- <命令>`                      | 1.0.0    | 已有标签页在显示时不切换过去（源码，`daemon/script.rs:2776-2791`）。`split` 和 `new` 都没有、也不需要 `--no-focus`，该参数属于 `tern unpark`                           |
| 启动 CLI       | 在 `--` 后写原始命令和参数                                                    | 1.0.0    | 经登录 shell 的 `-c` 运行，参数由 Tern 按该 shell 转义（源码，`daemon/script.rs:206-243`）。不加载交互式包装，因此不会被改成 ACP 聊天（推断）                          |
| 送 brief       | 优先作为启动参数传入；返工用 `tern send <id> paste <文本>`                    | 1.0.0    | `paste` 在程序支持时使用括号粘贴，不附带回车。没有“已开工”的回执                                                                                                       |
| 送回车         | `tern send <id> keys Enter`                                                   | 1.0.0    | `tern run` 也能送文本加回车，但它不走粘贴模式                                                                                                                          |
| 读输出         | `tern capture <id> --scrollback`                                              | 1.0.0    | 没有行数参数，需自行截尾。全屏 TUI 的历史未必进入回滚区。聊天界面加 `--surfaces`                                                                                       |
| 读会话消息     | `tern agents transcript <id> --last N --json`                                 | 1.0.2    | 文档说只有 omp 有结构化记录（`docs/src/reference/api-window.md:2157-2159`），源码则读取任何聊天界面（`plugins/cx/agents.rs:114-136`）。ACP 是否可用待测；普通 TUI 没有 |
| 等完成或等输入 | `tern agents wait <id> --until idle,waiting_input --timeout 100 --json`       | 1.0.3    | `wait` 自 1.0.2 起有，`--until` 自 1.0.3 起有。默认只等 30 秒，超时退出码为 124。需要有窗口显示该会话。普通 TUI 的状态见上节                                           |
| 等静默         | `tern wait <id> --until idle=<毫秒>`                                          | 1.0.0    | 只表示一段时间没有输出，长命令和等待审批都会命中，不能当完成信号                                                                                                       |
| 取退出码       | `tern wait <id> --until exit --timeout <秒> --json`                           | 1.0.0    | 命令退出码就是程序退出码，超时也是 124，需靠 JSON 的 `status` 区分。交互式 TUI 做完任务不会退出                                                                        |
| 关闭窗格       | `tern close <id>`                                                             | 1.0.0    | 直接结束程序，源码里没有确认步骤（`daemon/script.rs:1481-1489`）。只能用记录下来的数字编号，不能用标题                                                                 |
| 多 worker      | 每个 worker 记一个窗格编号，逐个 `agents wait`                                | 1.0.3    | 没有“任一完成即返回”的命令；可分段轮询，或订阅 `tern events`                                                                                                           |
| worktree       | 每次启动用 `--cwd` 指向 `worktree.py` 建好的目录                              | 1.0.0    | 命令行没有创建 worktree 的功能，继续用 dispatch 自己的脚本。新目录可能触发 CLI 的信任提示                                                                              |

`--keep-open` 是必需项。没有它，程序以 0 退出后窗格会被关掉，随后再等就会报错，取不到退出码（帮助与源码，`daemon/script.rs:197-199`、`daemon/server.rs:1814-1818`）。

### ACP 聊天能否当 worker

`tern acp <agent> --model … --effort … --mode … --prompt …` 能直接打开聊天（本机用法提示），状态也比普通 TUI 可靠，看起来很合适。但不建议作为第一选择，原因有二。

其一，它不是红线所说的那个 CLI 进程：`claude` 和 `codex` 经 npm 适配包运行（`lib/acp/src/catalog.rs:141-160`），模型、档位和权限都要重新核实，也可能触发下载。其二，dispatch 要求 Codex 用 `--approve-for-me`，ACP 用的是另一套模式名称（`acp/typed/grammar.rs:638-656`），二者是否等价没有验证。`pi` 和 `grok` 也不在内置名单里，仍需另一条路径。

本机设置里 `agents.auto_acp` 为 `true`（实测），所以用户在 Tern 的 shell 里手敲 `codex` 或 `claude` 会进入 ACP 聊天。若窗格后端采用“先开 shell 再用 `tern run` 送命令”的做法，就会遇到同样的转换；应直接在 `--` 后启动，必要时用 `tern plain <命令>` 强制使用原界面。

## 无头后端在 Tern 里的特有问题

没有发现会阻止使用的问题。需要知道的有以下几点。

**命令不会被 Tern 接管。** 接管逻辑在交互式 shell 的集成脚本里，而 `headless.sh` 由 `sh` 执行，输入来自 `/dev/null`，输出写入日志。文档也写明 `claude -p`、`codex exec` 这类非交互命令照常运行（[Agents 文档](https://docs.stencil.so/tern/guide/agents.html)）。

**子进程会继承 `TERN_*` 变量。** worker 若调用 `tern`，默认会作用于编排者所在的窗口。`pi` 和 `omp` 无头运行时没有 dispatch 施加的沙箱，理论上能向其他窗格送字或关闭窗格（推断）。socket 文件权限为仅本用户可读写（实测），防不住同一用户的进程。这和 Herdr 下的风险同类，不构成 Tern 独有的阻碍。若要收紧，可在 `headless.sh` 启动 worker 时清除 `TERN_PANE`、`TERN_PANE_SOCKET`、`TERN_WINDOW_KEY` 等变量；但 `tern` 仍会找到默认 socket，这只能防误操作，不能当隔离。

**编排者自己若在沙箱里，可能连不上 Tern。** 本会话的 `tern ls` 可以正常访问 socket（实测）。Codex 的 macOS 沙箱对 Unix socket 按允许名单放行（[seatbelt.rs](https://github.com/openai/codex/blob/main/codex-rs/sandboxing/src/seatbelt.rs)，读的是主分支，不是本机的 0.180.0），由 Codex 当编排者时，窗格命令可能被拒绝。无头 worker 不需要访问这个 socket，不受影响。

**omp 可能不是同一份。** 本机 `which -a omp` 有三个结果，Tern 自己管理的那份排在最前（实测）。同一任务在 Tern 内外可能用到不同版本的 omp。模型目录缓存一小时，换终端后可用 `--refresh` 重新探测；`catalog.json` 的 `binary` 字段会记录实际路径。

**关闭编排者窗格的影响未验证。** `nohup` 和独立进程组应能让 worker 继续运行（推断），需要实测。

1.0.6 起默认开启的休眠不影响无头进程。它只处理能恢复的 omp 与 ACP 聊天，隐藏满 15 分钟或可见但未聚焦满 45 分钟才触发，正在工作、等待输入或有脚本在等的窗格会跳过（源码，`settings.rs:2342-2364`、`daemon/server/hibernate.rs:1161-1231`）。

## 方案比较与推荐

| 方案                  | 改动量                               | 得到什么                                     | 代价                                                                            |
| --------------------- | ------------------------------------ | -------------------------------------------- | ------------------------------------------------------------------------------- |
| A. 完全不改           | 0                                    | 无头照常可用                                 | 要求窗格时，报错只提 Herdr，用户不知道是 Tern 尚未支持                          |
| **B. 只识别（推荐）** | 两个脚本各几行、一处测试、一两句文档 | 无头照常可用，窗格请求得到准确说明           | `claude` / `grok` 在 Tern 里仍不能派发                                          |
| C. 新增 `tern-pane`   | 选型、红线、窗格文档和测试都要改     | 可见 worker，以及 Tern 里的 `claude`、`grok` | 完成信号要逐个 CLI 实测，并长期跟随 Tern 的快速发版（1.0.2 到 1.0.6 只隔 6 天） |

推荐 B。用户在 2026-12-21 已确定 GPT 默认走 Codex 无头，SKILL.md 也规定窗格是否可用不改变默认入口，所以 C 不会改善日常路径。等用户确实要在 Tern 里用 `claude`、`grok` 或旁观 worker 时，再做 C。

### B 的具体改动

1. `scripts/preflight.sh:8-16` 与 `scripts/plan.py:53-60`：在 tmux 之后、`none` 之前加入 `tern`。条件为 `TERN_PANE` 与 `TERN_PANE_SOCKET` 非空，且能找到 `tern`。只识别不需要访问 socket。
2. `scripts/plan.py`：`--mux` 增加 `tern`；`default_cli_entries` 与 `available_choices` 在此宿主下给出“Tern 窗格入口尚未实现，可改用无头”的说明。
3. `scripts/test_dispatch.py`：`setUp` 清空 `TERN_*`，避免在 Tern 里跑测试时受环境影响；第 169 行的宿主循环加入 `tern`，确认无头候选集不变。
4. `SKILL.md`：在后端列表处注明 Tern 目前只支持无头。
5. 改完用 `make install SKILL=dispatch SOURCE=.` 更新本机副本，否则新会话仍用旧版。

探测顺序为：Herdr TUI、Herdr App、tmux、Tern、none。前三者可能运行在 Tern 窗格里，此时 `TERN_*` 只是继承来的，应以内层宿主为准。反过来，如果 Tern 是从 Herdr 的 shell 启动的，它的窗格可能残留 `HERDR_ENV`（推断）；遇到这种情况可用 `--mux` 指定，不必预先处理。

### C 若要做

1. 入口名用 `tern-pane`。`herdr-pane` 已写进历史计划和测试，其含义也绑定了 Herdr 的可靠状态，不宜混用。`plan.py` 的 `requested_entry` 需要让 `--pane`、`claude`、`grok` 按宿主选择入口；`entry_catalog`、`available_choices`、`discover.py:132-133` 同步加入新入口。
2. `preflight.sh` 增加 `tern` 字段，给出版本、当前窗格编号和能否访问 socket。低于 1.0.3 或访问失败时，窗格入口不可用，无头不受影响。不要输出 `TERN_WINDOW_KEY` 和 `TERN_IDENTITY`。
3. 新建 `references/tern-pane-worker.md`，写启动、完成信号、取现场、修正四个动作，不把第三套命令塞进现有的 `pane-worker.md`。CLI 参数表仍只留一份，由新文档引用。
4. `SKILL.md:113` 的红线从“只能在 Herdr 可见窗格运行”改为“只能在受支持的可见窗格运行”。这属于规则变更，须由用户确认。逐次启动授权不变。
5. 完成判定按两步走：等待命令返回后，先看 `state`；若为 `idle`，再检查报告文件是否已更新。报告未更新且屏幕仍在变化，就继续等；报告已更新则运行 `gate.py check`。只为通过实测的 CLI 开放入口。

启动形式如下，尚未运行，`<...>` 由计划填写：

```sh
tern split "$TERN_PANE" right --cwd "<工作目录>" --keep-open --json -- \
  codex -m <model> --approve-for-me "<prompt>"
tern agents wait <block> --until idle,waiting_input --timeout 100 --json
tern capture <block> --scrollback | tail -n 120
```

## 待实测

B 只需实测第 1 项，其余是 C 的前置条件。这些命令会新开窗格、送字或启动外部 agent，本次按约定没有执行；涉及 `claude`、`codex`、`grok` 的每次启动都要先取得用户同意。

1. **关闭编排者窗格后，无头 worker 是否存活。** 在一个临时 Tern 窗格里运行 `nohup sh -c 'sleep 60; echo ok > /tmp/tern-nohup' >/dev/null 2>&1 &`，随后 `tern close <该窗格>`，一分钟后看文件是否存在。
2. **新开窗格是否真的不抢焦点。** 运行 `tern split "$TERN_PANE" right --cwd "$PWD" --keep-open --json -- sh -c 'sleep 5; exit 7'`，同时继续在原窗格打字；`new tab` 同样测一次。
3. **退出码。** 接上一步，运行 `tern wait <block> --until exit --timeout 20 --json; echo $?`，应得到 `status: 7` 和退出码 7。
4. **各 CLI 的状态上报，这是决定能否做 C 的一项。** 先运行 `tern events --filter status_changed,pane_exited`，再用 `tern split … -- <cli> <参数> "<耗时约 30 秒的只读任务>"` 分别启动五个 CLI。看工作期间是否为 `working`、结束后是否为 `idle`。
5. **审批与信任提示。** 在新 worktree 里启动，并触发一次需要批准的操作，看 `tern agents wait <block> --until waiting_input --timeout 60 --json` 是否返回。
6. **返工送字。** 对空闲会话运行 `tern send <block> paste "<prompt>"` 和 `tern send <block> keys Enter`，确认只提交一次，并且紧接着的等待不会因旧的 `idle` 提前返回。
7. **ACP 的会话记录。** 对专门新建的测试聊天运行 `tern agents transcript <block> --last 2 --json`，核对文档与源码的分歧。
8. **Codex 当编排者时能否访问 Tern。** 在 Codex 会话里运行 `tern ls --json >/dev/null; echo $?`。

## 待用户决定

1. **做到哪一步。** 建议先做 B。只有要在 Tern 里派发 `claude` / `grok`，或经常想旁观 worker 时，才值得做 C。
2. **做 C 时是否放宽红线**，允许 `claude` / `grok` 在 Tern 窗格运行。不放宽，C 就只剩旁观 `codex` / `pi` / `omp` 的用途。
3. **做 C 时用哪种界面。** 建议用 CLI 自带界面，权限参数与现有规则一致；ACP 聊天的状态更可靠，但要接受适配包和另一套权限模式。
4. **是否为无头 worker 清除 `TERN_*` 变量。** 建议暂不做，它只能减少误操作，而且会改动所有宿主共用的脚本。

## 未覆盖的范围

没有启动任何外部 agent，没有新开或关闭窗格，也没有读取任何会话记录，所以上面所有窗格动作都停留在帮助、文档和源码层面。版本下限由比对 tag 源码得出，没有安装旧版验证。社区项目 `wolfiesch/tern-control` 没有查阅，结论不依赖它。
