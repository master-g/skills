# bootstrap-agents（含旧名 bootstrap-claude）

> 项目记忆的主题文件，索引与回写状态见 [PROJECT_MEMORY.md](../PROJECT_MEMORY.md)。

## 已验证的事实

<!-- 追加：确认过的决策和约束，每条一行：结论 + 原因 + 来源。同主题改写既有条目，不追加第二条。 -->

- [2026-10-12] 英文模板（--lang en）暂不做，等有真实需求再议：见 plans/README.md「Open decisions for the maintainer (not planned)」
- [2026-11-17] 条目去向检查的 eval 只在「消失的条目有去向」上分出新旧版（0/3 对 3/3），真实历史里「进指令文件的少」没被复现、不算已解决，分流文字因此没做：见 plans/README.md「执行记录（034）」
- [2026-12-07] bootstrap-agents（原 bootstrap-claude）兼顾 Claude Code/Codex/Antigravity：AGENTS.md 唯一真源、CLAUDE.md 只写一行 `@AGENTS.md`、GEMINI.md 收敛进 AGENTS.md、不建 symlink；理由见 plans/README.md「Decisions recorded (2026-10-12, by the maintainer)」和 references/bootstrap.md「Compatibility」
- [2026-12-28] 记忆布局改成「PROJECT_MEMORY.md 索引 + memory/ 分主题文件」（用户 12-28 拍板；实测两种布局避坑都是 3/3，我的推荐原是维持单文件）；旧单文件布局脚本必须继续支持，因为其他仓库的钩子直接调用安装副本的 memory.py；迁移在升级约定时做并顺带整理一次。数据见 docs/research/2026-12-28-project-memory-study/README.md
- [2026-12-28] 可选功能允许第三方依赖，核心门禁仍只用标准库（用户 12-28 拍板）；本次没有用到，本机也没装：整理实验里代理不靠脚本已处理 39 条重复中的 33–35 条，装库提高查重率的收益没有测过

## 失败尝试

<!-- 追加：走不通的路径及原因，每条一行。 -->

- [2026-12-28] 用脚本查记忆过期走不通：按引用是否存在，8 条过期查出 1 条、误报 16 条；按措辞精度 0%，按日期 9%–17%。只有作者写的核对锚点可用（回溯 8 条报警 4 条）。模板不加「以代码为准」一句：Claude 15 次、Codex 6 次都按代码实现。见 docs/research/2026-12-28-project-memory-study/README.md
