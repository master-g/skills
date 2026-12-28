---
name: dispatch
description: 用户调用 /dispatch 时，将边界明确的实施任务外包给异构 worker（默认无头 Codex / Pi / OMP，GPT 模型默认走 codex 无头，按用户要求使用 OMP 公司席位、可见窗格或原生子代理），并以确定性门禁独立验收。
license: MIT
disable-model-invocation: true
---

# dispatch — 异构外包实施与确定性门禁

orchestrator（当前模型）只做四件事：写 brief、锁定入口与模型、跑确定性门禁、决定通过或返工。
worker 只做一件事：按 brief 在边界内实施并写报告。

`<skill>` 指本 `SKILL.md` 所在目录，脚本位于 `<skill>/scripts/`，运行文件落盘在项目 `.dispatch/` 下。

## 适用门槛（先判断值不值得派）

满足以下全部条件才派发，否则直接由当前模型执行：

- 方案与边界已明确（dispatch 不做开放式探索）。
- 工作量值得承担编排成本（约 ≥ 20k tokens 的实施/测试，或 `k ≥ 2` 个互不重叠可并行子任务，或需借跨订阅/低价模型省配额）。
- 1–2 个文件的常规小改、紧耦合串行调试：直接做，不要走 dispatch。仅讨论或修改 dispatch 技能本身不代表要启动 worker。

## 流程总览（五步，顺序固定）

按需加载后端文档，只读本次选中的入口：

- 无头 `codex` / `pi` / `omp`：[无头后端](references/headless-worker.md)
- 可见窗格（Herdr App `hc` / Herdr TUI，覆盖 `codex`/`pi`/`omp`/`claude`/`grok`）：[可见窗格后端](references/pane-worker.md)
- Tern 窗格（`mux == tern`，入口 `tern-pane`，CLI 覆盖同上）：[Tern 窗格后端](references/tern-pane-worker.md)
- 宿主原生子代理（Claude Code / OpenCode / Codex App）：[原生子代理指引](references/native-workers.md)
- `k ≥ 2` 多任务并发与 `git worktree` 隔离：[worker 池](references/pool.md)

## 1. 拆分与写 brief

把任务拆成 `k` 个子任务。每项同时满足三条才拆：负责文件互不重叠；有可单独运行的验收命令；不依赖其他子任务产出。拆不开就合并，`k = 1` 走单 worker。

将 brief 写入 `<项目绝对路径>/.dispatch/<task>-brief.md`（池任务名用 `<task>-<i>`）：

```markdown
# <task>

输入类型：text

## 目标

<一句话>

## 背景与相关文件

<绝对或相对路径 + 各一句为什么相关>

## 边界

可改: <相对路径、目录或 glob，逗号分隔>; 不可改: <...>

## 验收命令

<一条可执行命令，退出码 0 = 通过>

## 报告

把结果写入 .dispatch/<task>-report.md：完成了什么 / 改动文件列表 / 验收命令输出 / 未决问题。

## 停止条件

验收命令连试 2 轮仍不过，或需要超出边界的改动 → 把现状写进报告并停止。
```

需要读取本地截图时，将 `输入类型` 改为 `local-image`，在「背景与相关文件」写明 worker 可访问的绝对图片路径；无头 `codex` 原生支持 `--image <path>` 传图。

## 2. 探测、选型与确认屏

**默认只从合格的无头 `codex` / `pi` / `omp` 中选择：** GPT / Codex 模型默认走 `headless/codex`（`codex exec`）；`omp` 下的 GPT 走公司席位额度、面向公司相关项目，仅在用户明确要求 `omp` 时解锁；`pi` 下的 GPT 仅在用户明确要求 `pi` 时解锁；非 GPT 模型（GLM / Kimi / DeepSeek / Qwen 等）在合格的无头 `pi` / `omp` 中按任务与价格选择。Herdr 或 Tern 可用、存在空闲窗格或宿主支持子代理，都不改变默认入口。除非用户明确要求，编排器不能自行添加窗格、原生入口或点名参数。

1. **环境探测**。运行 `bash '<skill>/scripts/preflight.sh'`，当次点名覆盖 pairs 时加 `--named`。核对 `mux`、`herdrApp`、`tern`、`clis`、`warnings` 和用户映射。配置顺序为 `DISPATCH_PAIRS`、`FARM_PAIRS`、`~/.config/dispatch/pairs`、`~/.config/farm/pairs`，内置映射仅作参考。
2. **列候选**。每份 brief 单独运行，在这一步传入全部用户约束。

```sh
python3 '<skill>/scripts/plan.py' candidates .dispatch/<task>-brief.md --orchestrator <host:model>
```

| 用户要求                                                      | 在 candidates 追加                                                                                     |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| 普通任务                                                      | 不加入口或模型参数。按任务能力、订阅与可比价格从 `groups` 选择（GPT 归 `codex`，非 GPT 归 `pi`/`omp`） |
| 指定 GPT / Codex 模型，如「用 Codex gpt-6.3-astra high」      | `--model-name gpt-6.3-astra --variant high`。默认唯一命中 `headless/codex`，不漂移到 `pi`/`omp`        |
| 公司项目明确要求用 OMP 跑 GPT（公司席位）                     | `--harness omp --model-name <model> [--variant <level>]`。解锁 `omp` 下的 GPT，仍走无头                |
| 限定 `codex` / `pi` / `omp` 无头                              | `--harness codex`、`--harness pi` 或 `--harness omp`。均默认无头                                       |
| 点名精确 ID 并覆盖映射                                        | `--named --model <完整 ID>`（如需指定入口与 harness 用 `--named <entry> <harness> --model <ID>`）      |
| 明确要求可见窗格，或指定仅能窗格运行的 CLI（`claude`/`grok`） | `--pane` 或 `--harness claude`/`--harness grok`（`codex` 走窗格加 `--harness codex --pane`）           |
| 明确指定宿主原生子代理                                        | `--session .dispatch/session.json --named native <harness> --model <完整 ID>`                          |

`--session` 提供当前项目的完整入口清单，会替代默认入口。使用原生入口或非 `codex` 的本地图片时，列全本次允许的入口。图片须同时有模型支持和入口 `local_image.method`、`local_image.source` 证据（`headless/codex` 已内置 `codex exec -i` 证据）。

脚本按所需后端复用或刷新目录。没有合格无头入口或模型名跨入口/供应商有歧义时，停下说明 `excluded` 和可用的 `alternatives`，用提问工具等用户选择后重新列候选。只有 `groups` 中的组合能锁定。

3. **锁定计划**。同一 brief 依次执行 `candidates`、`select`。脚本自动从 `.dispatch/<task>-selection.json` 取回请求并复核，使用本轮未占用的输出路径。

```sh
python3 '<skill>/scripts/plan.py' select .dispatch/<task>-brief.md \
  --select headless <codex|pi|omp> --model <候选的完整ID> --reason '<理由>' \
  --out .dispatch/<task>-<run>-plan.json
```

用户指定其他入口时按本轮候选替换 `--select`。只有退出码为 0 且返回本次 `plan` 才继续。重新列候选或锁定失败后停止使用旧计划。请求、brief 或会话能力变化时重新列候选。

4. **并发数**：有 `-j N` 参数取 `min(N, k)` 不再追问；无参数时 `k = 1` 不问，`2 ≤ k ≤ 4` 问「并发 k 个 / 串行」，`k > 4` 问「最多 4 个（推荐）/ 自定义 / 串行」。`k ≥ 2` 按 [worker 池](references/pool.md) 用 `plan.py pool` 调度，Git 仓库内默认启用 `git worktree` 隔离。

5. **确认屏**：一屏列出每个子任务的任务名、项目路径、入口/harness、完整模型 ID、variant、模型来源、理由、隔离方式与并发数。若选中 `omp` 的 GPT 模型，显式标注「OMP 公司席位（仅用于公司相关项目）」；非无头计划说明用户指定的入口或接受的例外。仅请求计划时到此结束。

### 红线

- 无头 worker 允许 **`codex` / `pi` / `omp`**。`pi`/`omp` 调用 `/dispatch` 即接受无头改文件；`codex` 无头通过 `codex exec --approve-for-me`（`workspace-write` 沙箱）运行，禁用 `--dangerously-bypass-approvals-and-sandbox`。
- 凡启动外部 `codex` / `claude` / `grok` CLI 进程（含 `codex` 无头与可见窗格），每次首次启动及返工重启前均须取得用户明确确认（首轮可在「确认屏」一并确认，返工重启前单独确认）。
- `claude` / `grok` CLI **只能在可见窗格运行**（Herdr App 窗格、Herdr TUI pane 或 Tern 窗格）；`codex` 仅在用户显式指定 `--pane` 时走可见窗格（带 `--approve-for-me`，Herdr App 下另加 `--no-daemon`）。`claude`/`grok` 审批由用户在窗格内处理。
- 宿主自带原生子代理不是外部 CLI 进程，按当前会话原生规则授权。

## 3. 基线快照、派发与等待

1. **拍基线快照**（`k = 1` 在项目根执行；`k ≥ 2` 且启用 worktree 时由 `worktree.py create` 自动生成）：

```sh
python3 '<skill>/scripts/gate.py' snapshot --root "$PWD" --out .dispatch/<task>.baseline.json
```

2. **启动 worker**：按本轮 `plan` 调用对应后端文档的「启动」动作。记录 `selection_id`、实际入口、模型、档位与启动回执。首次启动和返工都核对计划，发现差异即停，换入口先重新选型。worker 的 prompt 统一为：
   `读 <$PWD/.dispatch/<task>-brief.md> 并执行，报告按其中要求落盘`
3. **等待完成**：等待后端明确的完成信号，不猜结果。等待期间 orchestrator 不改 worker 负责的文件。

## 4. 确定性门禁

worker 结束后，禁止凭口头自述判通过，直接运行确定性门禁脚本：

```sh
python3 '<skill>/scripts/gate.py' check \
  --root <工作目录> --brief .dispatch/<task>-brief.md --baseline <基线文件>
```

按退出码分支（详见脚本 JSON 输出）：

| 退出码 | 状态               | 动作                                                                                                                 |
| :----: | :----------------- | :------------------------------------------------------------------------------------------------------------------- |
|  `0`   | `PASS`             | 报告有效、全部改动在边界内且独立重跑验收命令通过；若为 worktree，按 [worker 池](references/pool.md) 合并并清理       |
|  `2`   | `REPORT_INVALID`   | 报告缺失、过短、早于基线未更新或缺必备信息 → 按后端「取现场」核查 worker 是否崩溃或违约，决定修正或升级              |
|  `3`   | `OUTSIDE_BOUNDARY` | 检测到越界写文件（含 Bash 写入及基线已脏文件的二次篡改）→ 保留现场（worktree 可整包丢弃），带 `outside` 列表升级用户 |
|  `4`   | `VERIFY_FAILED`    | 独立验收失败 → 将 `verify.output_tail` 追加进 brief 发起修正，**同一子任务最多 3 轮**；3 轮仍败升级用户              |

## 5. 用量采集与汇报

- **用量采集**：无头 `codex`/`pi`/`omp`（启用 `--json`）运行 `python3 '<skill>/scripts/gate.py' usage --log .dispatch/<task>.log`；Claude Code 原生子代理运行 `gate.py usage --claude-agent <agent-id> --root "$PWD"`；其他后端写「未统计」。
- **向用户汇报**：每个子任务状态（通过 / 升级）与修正轮次；`git diff --stat` 与门禁真实输出；每个 worker 的模型、token 用量与费用/耗时；未运行检查与未决问题；下一步建议。
- 后端有窗格收尾动作的，只对本次新建的窗格询问是否关闭。建议将 `.dispatch/` 加入项目 `.gitignore`。
