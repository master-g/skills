---
name: delusional-prompting
license: MIT
description: 用户调用 /delusional-prompting 时，把任务改写成目标大一个量级、配不变量和实证标准的 prompt，交给用户确认后再执行。
disable-model-invocation: true
---

# 妄想级 prompt

把用户的任务改写成一份「有点妄想」的 prompt：目标大到局部修补够不着，只能重新设计；同时配上不能破坏的**不变量**，和不由 agent 自己判分的**实证**标准。交付 prompt 后停下，用户说执行才执行。

方法出自 Lauren Tan（@poteto）的几条帖子：[妄想级 prompt](https://x.com/poteto/status/2126754224843473374)、[empirical](https://x.com/poteto/status/2127183911050690606)、[缺词时怎么问](https://x.com/poteto/status/2119313621188849806)、[/reframe](https://x.com/poteto/status/2125029185379008573)、[文档审计 prompt](https://x.com/poteto/status/2128595523787431957)。输入回退与「交付后停下」的结构参考了 Dan McAteer 的 [be-delusional](https://github.com/DannyMac180/skills/blob/main/be-delusional/SKILL.md)（MIT）。

## 输入

任务是 `/delusional-prompting` 后面的文字；为空时取本次对话里用户最近的请求；也没有时用一句话问任务，然后停下。

用户自己也说不清要什么时，先补词汇，再放大目标。把作者的做法告诉用户，然后停下：

- 对 agent 说 `i lack the vocabulary to describe what i want`，接着输入 `/pstack:sharpen`，把模糊的需求磨深；
- 知道要什么但叫不出名字时，输入 `/pstack:reframe`，学到专业术语后重写描述；
- 输入 `/pstack:in-your-own-words`，确认 agent 复述的目标和自己想的一致。

任务是清理 AGENTS.md、技能、规则这类给 agent 读的文字时，作者的文档审计 prompt 已是完整流程，pstack 收成了技能：建议用户输入 `/pstack:no-prose`，然后停下。

## 步骤

### 1. 测基线

在项目里找到能给当前状态打分的东西：基准脚本、测试套件、CI 时长、代码行数、`git log` 里的修复记录。实际跑一次或读出数字。

**完成条件**：每个要放大的指标都有一个当前数值，以及得到它的命令。拿不到时写明缺什么，并把「先建立测量」写成 prompt 的第一步。

### 2. 放大目标

作者的四个原句，各代表一种放大方式：

| 原句                                                                        | 放大方式                       |
| --------------------------------------------------------------------------- | ------------------------------ |
| `make this 100x faster`                                                     | 指标跃升到调参够不着的量级     |
| `delete half the codebase without breaking anything`                        | 大幅删减，行为不变             |
| `turn every bug we've ever fixed into a property test`                      | 把全部历史沉淀成永久检查       |
| `find all implicit invariants, formally prove them or find counterexamples` | 从抽查改为穷尽证明，或给出反例 |

选最贴近任务的一种，必要时两种叠加。四种都不贴时，沿用户原任务的同一个维度推到 10–100 倍，或从「这个」推到「每一个」。放大的始终是用户原有的维度，新功能留给用户另提。

### 3. 配不变量

照原句的写法，给目标绑上不能破坏的条件：`without breaking anything`、现有测试全部通过、公开接口不变、输出逐字节一致。目标越激进，不变量越要具体到能用命令检查。

### 4. 定实证标准

写进 `be empirical` 或 `prove empirically`，并指明判定者：第 1 步的基准、测试套件、CI、diff 统计、反例搜索。判定者是 agent 以外、能重复运行的东西。

再写明没达标时的收尾：交出实际达到的数值，以及证明这是真实**上限**的证据（profile、算法复杂度下界、外部依赖的耗时），这同样算完成。

### 5. 交付

把 prompt 写进一个代码块，用户能直接复制或让你执行。prompt 包含：

- 放大后的目标（具体倍数，或「每一个 / 全部」）；
- 基线数值和测量命令；
- 不变量；
- 实证标准与判定命令；
- 没达标时的收尾条件；
- 结束时报告前后数值；
- 删除或重写类目标另加一句：在独立分支上做。

代码块后用一句话提醒：这类 prompt 耗时和 token 都明显多于普通请求。再用一句话问是否现在执行，然后停下。

**完成条件**：代码块里前六项齐全（删除或重写类目标还有第七项），基线是实测或读到的数字，不是估计。
