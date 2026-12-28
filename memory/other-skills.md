# 其余技能

> 项目记忆的主题文件，索引与回写状态见 [PROJECT_MEMORY.md](../PROJECT_MEMORY.md)。

## 已验证的事实

<!-- 追加：确认过的决策和约束，每条一行：结论 + 原因 + 来源。同主题改写既有条目，不追加第二条。 -->

- [2026-10-13] guide-me 的高视角（趋势、前提重审、暂停/改范围）只做观察标出、取舍留给用户，不建独立技能也不并入 grilling；依据是本机 223 份实际输出里 0 份提过节奏、1 份重审目标，缺口是结构性的（第 2 步锚最新原话、第 3 步保用户决定）
- [2026-10-21] bench 的规划和用户定下的约束（只用公开 repo、无头红线不约束 bench、研究分支不推送、不替用户启动选手运行）以 `.scratch/llm-bench/map.md` 为准，决策细节在各票里
- [2026-10-24] `xcrun simctl runtime delete` 返回后镜像空间在后台回收：紧接着的 df 只多 0.5 GiB，约 7 GiB 落进下一项的差值；storage 技能逐项记释放量时把这种差额记回 runtime 那一项。来源：storage 技能首跑
- [2026-12-08] delusional-prompting 定为用户触发、只交付改写后的 prompt：自动触发会把普通优化擅自放大成删代码，违背最小改动且耗 token（用户选定）〔核对：skills/delusional-prompting/SKILL.md 含 "disable-model-invocation: true"〕
- [2026-12-09] better-writing（原 writing，未提交过）定为用户触发：本机 writing-shape/beats/fragments 均为用户触发，humanizer 已占「修改文字」自动触发场景，「非虚构/说明」太宽会把议论文流程套到文档上（用户选定）
- [2026-12-09] better-writing 检查入口 eval（shelf 趣味与美第 1 章，3 次）：入口一致，9 条结构问题 3/3 找到；分歧在连接词条目（1 次判「可」、2 次判「由此」）、通过标签、补法与候选论点；执行者都读了书的 NOTES，无无技能基线。其中三处分歧已由 349abd3 修正；稿件未保留
- [2026-12-27] reflect 加「护栏回填」分支（用户选并入 reflect，不另立技能）：实测历史回填率能到 93%，换到之后的补丁只剩可拦的 4%／13%，所以覆盖率不能当拦截率报；用户定：勾选后由 reflect 直接实现，90% 只作报告数字，回填默认窗口 90 天；数据见 docs/research/2026-12-27-reflect-guardrails/

## 失败尝试

<!-- 追加：走不通的路径及原因，每条一行。 -->
