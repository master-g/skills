---
name: bootstrap-agents
license: MIT
disable-model-invocation: true
description: 仅在用户明确要求初始化、修复或升级项目的 AGENTS.md / CLAUDE.md / GEMINI.md 与 PROJECT_MEMORY.md，迁移旧 bootstrap-claude 产物（含旧布局、回写约定、Makefile 与提交钩子），或要求执行项目记忆回写、晋升与压缩时使用；兼顾 Claude Code、Codex 与 Antigravity。普通编码、问答或未要求维护项目记忆的任务不使用本技能。
---

# bootstrap-agents

维护进仓库、供团队和多个 AI 编码代理（Claude Code、Codex、Antigravity）共享的项目上下文：`AGENTS.md` 记录操作事实（`CLAUDE.md` 为指向它的一行导入，不保留冗余 `GEMINI.md`），`PROJECT_MEMORY.md`（索引）与 `memory/*.md`（分主题的条目）记录无法从代码或 Git 推导的决策与失败原因。它与各工具私有的个人记忆或全局配置互不替代。

`<skill>` 为本 SKILL.md 所在目录。

## 入口

任何时候先跑 `python3 <skill>/scripts/setup_context.py --dir <workspace>`，按输出走：

- **旧 `bootstrap-claude` 产物（输出含 `legacy:`）**：主动向用户列出检出的旧产物（旧布局、旧回写约定、`Makefile`、提交钩子含 `.githooks/*` 或残留引用）。指令文件布局已自动升级，带标记的旧约定块也已升级（记忆仍是单文件布局时除外）；若仍有可自动升级的 `Makefile` 或提交钩子，征得用户确认（或用户本就要求升级时直接执行）后运行 `python3 <skill>/scripts/setup_context.py --dir <workspace> --upgrade-legacy`，再手工更新剩余 `[需手动更新]` 引用，最后跑 `--validate` 确认旧产物清零。
- 新目录（`created AGENTS.md from template`，或迁移输出 `migrated:`）：按 [初始化与兼容](references/bootstrap.md) 填真实事实。初始化期不预装空壳项目级 `PreToolUse` hooks。
- 已初始化：看 `convention:` 一行。`latest` 不动；`upgraded` / `end marker added` 已自动升级到最新回写约定（兼容旧 `bootstrap-claude` 标记），输出里列出的旧行若是项目自己写的，补回结束标记之后；`OUTDATED (legacy …)` 先读该节，再加 `--upgrade-convention` 重跑并把打印出的自定义行补回结束标记之后；`unmanaged` 说明项目自写了约定，只报告不改。
- 输出含 `memory-layout: single-file (legacy)`：记忆是旧的单文件布局，照常可用，回写约定也保持原样。用户要求升级时按 [项目记忆维护](references/maintain.md)「迁移到分主题布局」做；没要求就告诉用户可以迁移，继续原任务。
- 会话收尾回写、沉淀经验、整理或压缩记忆，或将反复踩坑的机械规则晋升为仓级确定性 hook：读 [项目记忆维护](references/maintain.md)。回写是提炼不是记录，结束前必须过 `scripts/memory.py check`；需把仓内共享 hook 幂等同步到 `.claude/settings.json` 与 `.codex/hooks.json` 时运行 `python3 <skill>/scripts/setup_context.py --dir <workspace> --sync-hooks [script]`，再用 `--validate` 检查协议与跨端一致性。
- 两者都要时先指令文件，后记忆。

## 所有分支共用的不变量

只编辑脚本报告的真源文件（`AGENTS.md`），已有内容一律保留，追加或定点修改。所有事实来自当前代码、配置和文档，找不到定义的命令不写入。
