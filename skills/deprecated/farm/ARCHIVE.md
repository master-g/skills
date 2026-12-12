---
name: farm
deprecated: true
description: "DEPRECATED — 已更名并重构为 dispatch（合并模型目录发现、新增后端无关 SHA-256 确定性门禁与 k≥2 默认 git worktree 隔离）。原用途：用户调用 /farm 时，将明确的实施任务交给宿主原生子代理或选定 worker CLI，并独立验证结果。"
disable-model-invocation: true
---

# farm (DEPRECATED)

> **历史档案，不是活动技能入口。** 本文件改名后不再作为 SKILL.md 发现。替代技能是 `dispatch`（见 `skills/dispatch/SKILL.md`）。

orchestrator（当前模型）只做四件事：计划、写 brief、定验收门禁、独立复验。
worker 只做一件事：按 brief 实施并写报告。

任务已有方案或明确目标才派发。没有就先规划，farm 不做探索。仅分析或编辑 farm 不代表要启动 worker。

流程六步，顺序固定。本文件写每一步的语义和完成标准，与宿主无关；具体工具和命令在所选入口对应的后端文件里。

## 1. 检测环境与能力

依据本次会话实际提供的工具列表和模型列表作答。宿主或 GUI 的名称本身不证明支持派发。

先确定环境：GUI App，还是终端里的代理 CLI。再确定能力：后端要提供下面四个动作，逐个找到本会话里对应的工具或命令。

| 动作     | 含义                                          |
| -------- | --------------------------------------------- |
| 启动     | 起一个 worker，指定它的模型，把 prompt 交给它 |
| 完成信号 | 得知 worker 已结束                            |
| 取现场   | 报告缺失时拿到 worker 的原始输出              |
| 修正     | 把修正内容发给同一个 worker，让它接着做       |

按当前项目和会话列候选入口，拆出 brief 后再逐项选。CLI 查 [CLI 后端](references/cli-worker.md) 的预检步骤，读取 clis、mux（当次点名用 `preflight.sh --named`）；核对当前 Herdr 标签页（Herdr TUI 或 Herdr App）确实能开可见窗格、能等待该 harness。原生工具按宿主查 [OpenCode](references/opencode-worker.md)、[Claude Code](references/claude-code-worker.md) 或 [App](references/app-worker.md)；其他宿主直接查当前工具说明。后端文档提供调用方法，具体组合以当前工具能传入的模型、档位为准。

用 [会话入口清单](references/entry-plan.md) 记录各入口的启动方式、完成信号、模型目录或查询错误。缺少启动或完成信号就排除该入口，继续核对其他入口。修正工具缺失时，将失败输出追加到 brief，按当前授权重新启动。

## 2. 通信

orchestrator 与 worker 之间只靠两个文件和一句 prompt，所有后端相同：

- 下行是 brief：`.farm/<task>-brief.md`，worker 需要知道的一切都写在里面。
- 上行是报告：`.farm/<task>-report.md`。worker 的口头回复和最终消息只是自述，不算结果。
- worker 的 prompt 永远是同一句：`读 <$PWD/.farm/<task>-brief.md> 并执行,报告按其中要求落盘`。
- 修正也走 brief：把门禁的失败输出写成修正 brief，用后端的「修正」动作发给同一个 worker。
- worker 之间不通信。子任务靠互不重叠的文件边界隔离，需要协调的事由 orchestrator 写进各自的 brief。

brief 模板：

```markdown
# <task>

输入类型：text

## 目标

<一句话>

## 背景与相关文件

<路径 + 各一句为什么相关>

## 边界

可改:<...>;不可改:<...>

## 验收命令

<一条可执行命令,退出码 0 = 通过>

## 报告

把结果写入 .farm/<task>-report.md:完成了什么 / 改动文件列表 / 验收命令输出 / 未决问题。

## 停止条件

验收命令连试 2 轮仍不过,或需要超出边界的改动 → 把现状写进报告并停止。
```

需要查看本地截图时，把模板中的 text 改为 local-image，在「背景与相关文件」写入 worker 可访问的图片路径。已有纯文本 brief 可以省略输入类型。

## 3. 拆分、并发数与确认

### 拆分与并发数

把任务拆成 k 个子任务。子任务同时满足三条才成立：负责的文件与其他子任务互不重叠；有只覆盖自己范围、可单独运行的验收命令；不依赖其他子任务的产出。拆不出来就合并，k = 1 走单 worker 流程。

并发上限 N 来自用户参数 `-j N`（“并发 3”“4 个 worker”等说法同样算；`-j 1` 即串行）：

- 给了参数：参数即授权，不再问是否并发，取 min(N, k)，在确认屏用一行说明取值。
- 没给参数：k = 1 不问；2 ≤ k ≤ 4 问“并发 k 个 / 串行”；k > 4 问“同时最多 4 个（推荐）/ 自定义数量 / 串行”。4 是可见 pane 里同时等审批、人还盯得住的上限。

这个问题并入下面的确认屏，一屏答完。k ≥ 2（含串行）时，派发与门禁按 [worker 池](references/pool.md) 执行。

### worker 模型

先按「通信」模板将每份 brief 写入当前项目的 .farm 目录，再逐份选择。用户点名优先；把当次点名或编排者的 pairs 键传给 `entry_plan.py`。它从 `FARM_PAIRS` 或用户默认文件按精确项 → `<host>:*` → `*` 匹配，并在计划中记录来源。将匹配到的入口、完整模型 ID、variant 作为硬约束；指定项失效时展示具体原因，由用户决定是否替换。技能内置 pairs 和后端示例可作偏好参考。

按 [会话入口清单](references/entry-plan.md) 运行 `entry_plan.py`，先看符合 brief 约束的候选，再选入口、harness 和完整模型 ID，写一句与任务有关的理由。多个合格项难分时说明实际采用的偏好。全部不合格时报告各入口缺少的条件。仅请求计划时到确认屏结束。

### 确认屏

逐项列出子任务、项目、运行位置、harness、完整模型 ID、variant（或入口默认）、模型来源、理由和并发数。计划确认与实际调用分别遵守当前会话的授权。逐次授权的外部 CLI 每次启动前单独确认，返工重启同样处理。

### 红线

无头 worker 只允许 **pi / omp**（用户调用本技能即接受 pi / omp 无头改文件）。claude / codex / grok CLI 当 worker 只能在 Herdr 的可见窗格里跑（Herdr TUI 的 pane 或 Herdr App 的窗格），运行过程对用户可见。claude / grok 的审批弹窗在 pane 里由用户处理；codex 的审批交给它自己的自动审核，沙箱仍把写操作限在项目目录（参数见 [CLI 后端](references/cli-worker.md)），用户同意启动即接受由自动审核代为审批。宿主自带的原生子代理不是外部 CLI 进程，不受这条限制，按对应后端文件执行。

## 4. 派发与等待

1. 核对项目目录与未提交改动。请求启动授权前，用实际交给 worker 的 brief 按「会话入口清单」运行 `entry_plan.py --select`。命令成功且输出含 `plan` 时，将完整 JSON 保存到本项目的 `.farm/`，用其中的 `plan` 展示确认屏。选型失败时报告原因。
2. 取得当前环境要求的授权后，按已保存计划的 `entry`、`harness`、`model` 和 `variant` 调用后端的「启动」动作，将 `plan.brief` 交给 worker。
3. 等后端的「完成信号」，不猜结果。等待期间 orchestrator 不改 worker 负责的文件。

完成标准：已保存实际 brief 的派发计划，且按后端文件的判据确认计划中的 worker 已启动。随后按「门禁」独立验收。

## 5. 门禁

worker 结束后逐个过门禁：

1. 读 `.farm/<task>-report.md`。报告缺失：用后端的「取现场」动作拿到 worker 输出，判断 worker 是死了还是违约，显式报告给用户。
2. 看负责范围内的实际 diff。
3. **独立重跑验收命令**，不信 worker 自述。

每个子任务据此落到三种状态之一：

- 通过：验收命令退出码 0，diff 在边界内。
- 返工：把失败输出写成修正 brief，用「修正」动作发给同一个 worker，再过一次门禁。**最多 3 轮**。
- 升级：3 轮仍失败，或需要超出 brief 边界的改动。保留现场，带报告与门禁输出交给用户。

k ≥ 2 时，逐个审计之后还有集成门禁，见 [worker 池](references/pool.md)。

## 6. 汇报与下一步

向用户汇报：

- 每个子任务的状态（通过 / 升级）和用掉的修正轮次。
- 改动摘要（git 仓库用 `git diff --stat`）和门禁的实际输出。
- 每个 worker 的模型、token 用量和耗时：后端文件写了取法的按它取（Claude Code 后端见 [Claude Code 原生 worker 用例](references/claude-code-worker.md)「核对实际写入与用量」），其他后端写「未统计」。
- 限制：没运行的检查、worker 报告里的未决问题。
- 下一步建议：只列本次结果直接引出的事项，例如升级项需要用户决定什么、通过的改动是否提交、方案里还没派发的部分。

代理创建成功、worker 自述完成都不等于验收通过。后端有收尾动作的（如关闭 pane），按后端文件执行。

## 失败处理

任何一步失败都显式说明：哪一步、为什么、现场在哪（log / 报告 / pane 名 / agent ID）。不静默重试，不替 worker 宣布完成。

建议把 `.farm/` 加入项目 `.gitignore`。
