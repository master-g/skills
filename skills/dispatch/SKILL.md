---
name: dispatch
description: 用户调用 /dispatch 时，将边界明确的实施任务外包给异构便宜 worker（无头 CLI、可见窗格或宿主原生子代理），并以确定性门禁独立验收。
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

- 无头 `pi` / `omp`：[无头后端](references/headless-worker.md)
- 可见窗格（Herdr App `hc` / Herdr TUI / `tmux`，覆盖 `pi`/`omp`/`claude`/`codex`/`grok`）：[可见窗格后端](references/pane-worker.md)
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

需要读取本地截图时，将 `输入类型` 改为 `local-image`，在「背景与相关文件」写明 worker 可访问的绝对图片路径。

## 2. 探测、选型与确认屏

1. **环境探测**：运行 `bash '<skill>/scripts/preflight.sh'`（当次点名加 `--named`）读取 `mux`、`herdrApp`、`clis` 与用户 pairs。
2. **列候选（自动按需刷新目录）**：对每份 brief 运行：

```sh
python3 '<skill>/scripts/plan.py' candidates .dispatch/<task>-brief.md --orchestrator <host:model>
```

脚本自动复用或刷新 `.dispatch/catalog.json`（含 `omp` 真实价格与 `pi` 7 档推理），并输出紧凑分组摘要，纯 CLI 场景无需手写 `session.json`；使用原生入口或需声明 `local_image` 取图方式时再传 `--session .dispatch/session.json`。用户点名传 `--named [<entry> <harness>] --model <完整 ID>`，要求可见窗格加 `--pane`，指定档位加 `--variant <档位>`。配置优先级：`DISPATCH_PAIRS` > `FARM_PAIRS` > `~/.config/dispatch/pairs` > `~/.config/farm/pairs` > 按任务选（内置 `pairs` 仅作参考）。

3. **锁定计划**：确认入口、模型与理由后落盘：

```sh
python3 '<skill>/scripts/plan.py' select .dispatch/<task>-brief.md \
  --select <entry> <harness> --model <完整 ID> --reason '<理由>' \
  --out .dispatch/<task>-plan.json
```

4. **并发数**：有 `-j N` 参数取 `min(N, k)` 不再追问；无参数时 `k = 1` 不问，`2 ≤ k ≤ 4` 问「并发 k 个 / 串行」，`k > 4` 问「最多 4 个（推荐）/ 自定义 / 串行」。`k ≥ 2` 按 [worker 池](references/pool.md) 用 `plan.py pool` 调度，Git 仓库内默认启用 `git worktree` 隔离。

5. **确认屏**：一屏列出每个子任务的任务名、项目路径、入口/harness、完整模型 ID、variant、模型来源、理由、隔离方式与并发数。仅请求计划时到此结束。

### 红线

- 无头 worker **仅允许 `pi` / `omp`**（用户调用 `/dispatch` 即接受无头改文件）。
- `claude` / `codex` / `grok` CLI 作为 worker **只能在 Herdr 可见窗格运行**（Herdr App 窗格或 Herdr TUI pane），且每次启动及返工重启前须取得用户对本次外部 CLI 进程的明确确认。
- `codex` 带 `--approve-for-me`（沙箱 `workspace-write`，Herdr App 下另加 `--no-daemon`）；`claude`/`grok` 审批由用户在窗格内处理。
- 宿主自带原生子代理不是外部 CLI 进程，按当前会话原生规则授权。

## 3. 基线快照、派发与等待

1. **拍基线快照**（`k = 1` 在项目根执行；`k ≥ 2` 且启用 worktree 时由 `worktree.py create` 自动生成）：

```sh
python3 '<skill>/scripts/gate.py' snapshot --root "$PWD" --out .dispatch/<task>.baseline.json
```

2. **启动 worker**：按已落盘的 `plan` 调用对应后端文档的「启动」动作。worker 的 prompt 统一为：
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

- **用量采集**：无头 `pi`/`omp`（启用 `--json`）运行 `python3 '<skill>/scripts/gate.py' usage --log .dispatch/<task>.log`；Claude Code 原生子代理运行 `gate.py usage --claude-agent <agent-id> --root "$PWD"`；其他后端写「未统计」。
- **向用户汇报**：每个子任务状态（通过 / 升级）与修正轮次；`git diff --stat` 与门禁真实输出；每个 worker 的模型、token 用量与费用/耗时；未运行检查与未决问题；下一步建议。
- 后端有窗格收尾动作的，只对本次新建的窗格询问是否关闭。建议将 `.dispatch/` 加入项目 `.gitignore`。
