# skills Makefile —— 统一技能操作入口
#
# 用法: make <target> [SOURCE=master-g/skills] [SKILL=<name>]
#
# 前置条件:
#   - Node.js
#   - npx

NPX ?= npx

# SOURCE: Agent Skills 仓库地址或本地目录
SOURCE ?= master-g/skills

# SKILL: install / deprecate 操作的技能名称
SKILL ?=

# AGENTS: install 写入的 harness。实体放在共享目录 ~/.agents/skills，Codex、pi 直接读它；
# claude-code 在 ~/.claude/skills、antigravity 在 ~/.gemini/config/skills 建链接。
# 显式指定并加 -y，避免 CLI 按运行环境（终端、Claude Code、Codex、pi）选出不同目标。
AGENTS ?= claude-code codex pi antigravity

.DEFAULT_GOAL := help

.PHONY: help list install install-all check deprecate

help: ## 显示本帮助
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

list: ## 列出可用技能
	$(NPX) skills add $(SOURCE) --list

install: ## 全局安装指定技能（需要 SKILL=<name>）
	@test -n "$(SKILL)" || { echo "错误: 请指定 SKILL=<name>" >&2; exit 2; }
	$(NPX) skills add $(SOURCE) --skill "$(SKILL)" -g -a $(AGENTS) -y

install-all: ## 全局安装全部技能
	$(NPX) skills add $(SOURCE) --skill '*' -g -a $(AGENTS) -y

check: ## 检查技能文档的交叉引用、自带样式表、show-me-html 页面自检和项目记忆门禁
	node scripts/check-skills.mjs
	node scripts/check-styles.mjs
	python3 -B skills/show-me-html/tests/test_page_contract.py
	python3 -B skills/bootstrap-agents/scripts/memory.py check PROJECT_MEMORY.md

deprecate: ## 从仓库删除并卸载指定技能，历史由 Git 保存（需要 SKILL=<name>）
	@test -n "$(SKILL)" || { echo "错误: 请指定 SKILL=<name>" >&2; exit 2; }
	@test -f "skills/$(SKILL)/SKILL.md" || { echo "错误: skills/$(SKILL)/SKILL.md 不存在" >&2; exit 2; }
	@test ! -d "skills/$(SKILL)/scripts" || echo "注意: $(SKILL) 包含 scripts/，请检查外部仓库的 Makefile、pre-commit 钩子与指令文件是否仍硬编码旧路径。"
	@# 不加 -f：技能目录有未提交改动时 git rm 会拒绝，避免丢掉改动
	git rm -rq "skills/$(SKILL)"
	@test ! -e "skills/$(SKILL)" || echo "注意: skills/$(SKILL) 里还有未跟踪文件，确认后手工删除。"
	-$(NPX) skills remove "$(SKILL)" -g -y
	@# skills remove 不清理部分代理目录里的链接（含 pi、agy 的两层目录），卸载后它们指向已删除的目录
	-find "$$HOME"/.*/skills "$$HOME"/.pi/agent/skills "$$HOME"/.gemini/*/skills -maxdepth 1 -name "$(SKILL)" -type l ! -exec test -e {} \; -print -delete 2>/dev/null
	@echo "还需手工完成: 删掉 README.md 里 $(SKILL) 那一行，并清理其他技能文档对它的引用。"
