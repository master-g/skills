# 初始化与兼容

本文中的 `<skill>` 指本技能根目录，所有 scripts/assets 路径均相对该目录。

## Mode 1 — Bootstrap

### Step 1: run the setup script

```bash
python3 <skill>/scripts/setup_context.py --dir <workspace>
```

It ensures the context file has the seven required sections and the memory
writeback section from `assets/AGENTS.template.md`, creates the project memory
(`PROJECT_MEMORY.md` as the index and `memory/general.md` as the first topic file),
keeps `AGENTS.md` as the single source of truth, makes `CLAUDE.md` a one-line
`@AGENTS.md` import, and converges any legacy `CLAUDE.md` or `GEMINI.md` layout
automatically (see [Compatibility](#compatibility) below). It **never
overwrites** existing real content — it only appends missing sections and prints
exactly what it changed. Read that output so you know which file is the source of
truth and what's still a placeholder.

「项目记忆 (回写约定)」一节的文字归本技能所有，以节末 `<!-- bootstrap-agents convention vN -->`
标记为边界（同样识别历史 `<!-- bootstrap-claude convention vN -->` 标记以便无损升级）。脚本每次运行都把它和
`assets/AGENTS.template.md` 比对并按状态处理：缺失就追加；文字相同但无标记就补标记；
有标记的块整块替换，块内不属于新模板的旧行打印出来由你补回标记之后，标记之后的文字保留；
以模板正文开头的块补标记并保留尾随的自定义段；无标记且已分叉的旧块只报告 `OUTDATED (legacy)`，
加 `--upgrade-convention` 才替换并打印旧文，被替换掉的自定义行由你补回标记之后；
`unmanaged`（只提到 `PROJECT_MEMORY.md` 而无该节标题）不改。
约定的文字描述分主题布局。`PROJECT_MEMORY.md` 还是单文件布局时，带标记的旧约定块保持原样，脚本输出
`memory-layout: single-file (legacy)` 一行，`--upgrade-convention` 会拒绝执行；先按
[项目记忆维护](maintain.md)「迁移到分主题布局」迁移。
项目自定义内容一律写在结束标记之后，写在块内的会在下次升级时被替换。
升级模板时改正文并把标记版本号加一。

If it exits with a `CONFLICT` (two or more of `AGENTS.md` / `CLAUDE.md` / `GEMINI.md`
are independent real files with different content), the script refuses to guess.
Show the user the conflicting files, ask whose content should become `AGENTS.md`,
then re-run with `--resolve-conflict agents`, `--resolve-conflict claude`, or
`--resolve-conflict gemini` (the others are backed up as `*.bak`, `CLAUDE.md`
becomes the one-line `@AGENTS.md` import, and `GEMINI.md` is removed).

### Step 2: fill the sections with real facts

The script leaves `_待填写_` placeholders. An empty skeleton is nearly useless —
the value is in the content. Investigate the repo and replace the placeholders in
the **source-of-truth file** (always `AGENTS.md`; editing the `@AGENTS.md` pointer in
`CLAUDE.md` does nothing useful). Look for the evidence each section needs:

- **技术栈** — language/framework versions from `package.json`, `pyproject.toml`,
  `go.mod`, `Cargo.toml`, lockfiles, `.tool-versions`, Dockerfiles.
- **导航** — top-level directory layout; the docs maintainers say to read first
  (`ARCHITECTURE.md`, `docs/` entry points, `CONTRIBUTING.md`); existing nested
  instruction files (`find . -name AGENTS.md -o -name CLAUDE.md -o -name GEMINI.md -not -path './node_modules/*'`);
  any repo-specific search/index tool. A small single-package repo gets one line.
- **命令** — real scripts: `package.json` "scripts", `Makefile`, `justfile`, CI
  workflows, README. Prefer the exact command someone runs to build/test/lint.
- **工作流与陷阱** — CI config for slow steps and build/test variants; `CONTRIBUTING.md`
  and PR templates for approval gates (what needs a human before it runs: push, publish,
  paid CI, production config); scripts that touch shared state. Every entry carries its
  reason — a rule without a reason reads as arbitrary and gets skipped. Keep push gated
  by default (conservative baseline); for a solo personal repository, ask the user during
  bootstrap whether to enable auto push/PR/merge once all local gates pass with zero
  unverified gaps. New repos legitimately start with only the approval-gate line; the rest
  accrues from incidents (see [项目记忆维护](maintain.md) → 「怎么写（compound 六步）」).
- **代码风格** — linter/formatter configs (eslint, prettier, ruff, gofmt),
  `.editorconfig`, plus conventions you can see in the existing code.
- **禁止文件** — generated output, lockfiles, vendored deps, secrets, migration
  history, anything a `.gitignore` or build step owns. Files an agent must not hand-edit.
- **审查规则** — `CONTRIBUTING.md`, PR templates, `CODEOWNERS`, required CI checks,
  commit-message conventions.

If a section genuinely has no answer yet (e.g., no tests exist), say so explicitly
rather than leaving a bare placeholder — `- 暂无测试 (待补充)` tells the next session
something true. Silent placeholders read as "covered" when they aren't.

Only write commands whose definitions you verified in the repository.

### Step 3: validate the result

```bash
python3 <skill>/scripts/setup_context.py --dir <workspace> --validate
```

Read-only. It reports each required section as 已填写 / 占位符 / 空, checks
`AGENTS.md` / `CLAUDE.md` / `GEMINI.md` layout consistency, warns when
`AGENTS.override.md` is present (Codex ignores `AGENTS.md` in the same directory
while an override exists), gates `AGENTS.md` at 200 lines (`--max-lines`) and
24,000 bytes (`--max-context-bytes`), runs the project
memory gates that need no baseline (sizes, index, anchors; both layouts), warns when no
commit hook or `Makefile` runs `scripts/memory.py`, and validates project hook integrity (`.githooks/*` executable bit,
`.claude/settings.json` / `.codex/hooks.json` JSON validity, missing local scripts,
explicit `timeout`, Codex `PreToolUse` forbidding `permissionDecision: "allow"`, Codex
`tool_input.cmd` compatibility, `Stop` hooks checking `stop_hook_active`, and
cross-client script drift between Claude and Codex). Fix every `FAIL` before calling the
bootstrap done — a surviving placeholder reads as "covered" when it isn't. Exit code 1
means at least one `FAIL` (`WARN` does not fail).

### Step 4: offer a commit hook

The gates only run when someone runs `memory.py check`; a commit hook runs them on every
commit. In the 5 repositories measured with a hook all 180 removed entries were accounted
for; in the 8 without one, 22 of 344 were. Changing hooks affects every commit in the
repository, so propose it and edit only after the user agrees.

- The repository already has a hook system (husky, `.githooks`, pre-commit, lefthook, a `Makefile`
  check target the hook calls): offer to add this command to it. It probes the standard
  skill install roots across Codex, Claude Code, and Antigravity and exits 0 on machines
  where the skill is not installed, so it never blocks a teammate:

  ```bash
  s=""; for p in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.gemini/config/skills" "$HOME/.codex/skills"; do [ -f "$p/bootstrap-agents/scripts/memory.py" ] && { s="$p/bootstrap-agents/scripts/memory.py"; break; }; done; [ -n "$s" ] || exit 0; python3 "$s" check PROJECT_MEMORY.md
  ```

  Run it on every commit, not only when memory files change (`always_run: true` and
  `pass_filenames: false` in pre-commit): an anchor breaks when the code it points at
  changes. The argument stays `PROJECT_MEMORY.md` in both layouts.

- For a GNU `Makefile` target (especially a local mandatory gate where a missing checker
  should fail loudly instead of silently skipping), probe all four roots with `wildcard`
  and allow callers to override `MEMORY_CHECKER`:

  ```makefile
  MEMORY_CHECKER ?= $(firstword $(wildcard \
  	$(HOME)/.agents/skills/bootstrap-agents/scripts/memory.py \
  	$(HOME)/.claude/skills/bootstrap-agents/scripts/memory.py \
  	$(HOME)/.gemini/config/skills/bootstrap-agents/scripts/memory.py \
  	$(HOME)/.codex/skills/bootstrap-agents/scripts/memory.py))

  memory-check: ## 检查 PROJECT_MEMORY 大小／章节／行长（MEMORY_CHECKER 可覆盖）
  	@test -n "$(MEMORY_CHECKER)" || { echo "memory-check: 未找到 bootstrap-agents/scripts/memory.py，请先安装 bootstrap-agents 或传 MEMORY_CHECKER=<路径>" >&2; exit 2; }
  	$(PYTHON) "$(MEMORY_CHECKER)" check PROJECT_MEMORY.md
  ```

- The repository has no hook system: tell the user the option exists and leave it there.
- **Do not scaffold project-level `PreToolUse` hooks during bootstrap.** Empty or generic hooks add Codex `trusted_hash` approval friction and false prompts on Day 0; promote a repo-specific hook only when a recurring mechanical trap earns it (see [项目记忆维护](maintain.md) → 「把高频机械陷阱晋升为确定性 Hook」).

### Step 5: upgrade legacy `bootstrap-claude` artifacts

`setup_context.py` proactively detects five kinds of legacy `bootstrap-claude` artifacts on every run and in `--validate`:

| Kind               | What it detects                                                                                        | How it upgrades                                                                                                                 |
| ------------------ | ------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `context-layout`   | `CLAUDE.md` as real source, `AGENTS.md`/`CLAUDE.md` symlink, or `GEMINI.md` present                    | Auto-converged by default `setup_context.py`                                                                                    |
| `convention-block` | `<!-- bootstrap-claude convention vN -->` marker or unmarked block mentioning the old skill            | Marked blocks auto-upgrade, or stay until a single-file memory is migrated; unmarked blocks upgrade with `--upgrade-convention` |
| `makefile-checker` | `Makefile` `MEMORY_CHECKER` variable or recipe line pointing to `bootstrap-claude`                     | Upgraded with `--upgrade-legacy` to 4-root `wildcard` + empty guard (idempotent)                                                |
| `hook-command`     | `.pre-commit-config.yaml`, `lefthook.yml`, `.lefthook.yml`, `.husky/*`, `.githooks/*` calling old path | Upgraded with `--upgrade-legacy` to 4-root shell probe preserving soft-skip vs strict mode                                      |
| `stale-reference`  | Remaining `bootstrap-claude` prose/script mentions (e.g. `AGENTS.md` body, `package.json`)             | Reported with `file:line` (`WARN` in `--validate`) for manual update                                                            |

Default `setup_context.py --dir <workspace>` never mutates `Makefile` or hook files on its own; it prints a `legacy:` summary with `[可自动升级]` / `[需手动更新]` entries and the exact `--upgrade-legacy` command. In `--validate`, broken executable `makefile-checker` and `hook-command` entries fail validation (`FAIL`), so a migration cannot pass until hooks and `Makefile` are upgraded:

```bash
python3 <skill>/scripts/setup_context.py --dir <workspace> --upgrade-legacy
python3 <skill>/scripts/setup_context.py --dir <workspace> --validate
```

## Compatibility

Claude Code, Codex, and Antigravity all support `AGENTS.md`, while each has its own
precedence rules and limits:

- **Claude Code**: reads `CLAUDE.md` (expanding `@AGENTS.md` imports without
  double-loading). Claude Code ≥ 2.1.277 can also read `AGENTS.md` directly when no
  `CLAUDE.md` or `CLAUDE.local.md` exists, but older versions, disabled built-in
  plugins, and projects with `CLAUDE.local.md` still rely on `CLAUDE.md`, so the
  one-line `@AGENTS.md` pointer stays. Plain text survives Windows checkouts without
  `core.symlinks`.
- **Codex**: walks from the Git root down to `cwd`, loading at most one non-empty file
  per directory in order `AGENTS.override.md` → `AGENTS.md` → `project_doc_fallback_filenames`,
  with a default combined cap of 32 KiB (`project_doc_max_bytes`). It ignores
  `AGENTS.md` in any directory that also has `AGENTS.override.md`.
- **Antigravity**: walks from the workspace folder up to the repository root,
  cumulatively loading `AGENTS.md`, `GEMINI.md`, `.agents/AGENTS.md`, `.agents/GEMINI.md`,
  and `.agents/rules/*.md`, and rereads them before every turn. Each single rule file is
  hard-capped at 24,000 bytes (and shares a 20,000-token aggregate rules budget). Because
  Antigravity loads `AGENTS.md` natively and merges `GEMINI.md` alongside it (and treats
  `@AGENTS.md` as a path rewrite rather than an inline include), the skill converges
  `GEMINI.md` into `AGENTS.md` and removes `GEMINI.md`.

`setup_context.py` resolves every layout automatically and creates no symlinks:

| Situation                                                       | Result                                                                                |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| None exist, or only a lone `@AGENTS.md` pointer                 | `AGENTS.md` created from the template; `CLAUDE.md` = `@AGENTS.md`                     |
| Only `AGENTS.md` (real)                                         | left as-is; `CLAUDE.md` = `@AGENTS.md` written; redundant `GEMINI.md` symlink removed |
| `AGENTS.md` real + `CLAUDE.md` already `@AGENTS.md`             | left as-is                                                                            |
| `AGENTS.md` real + `CLAUDE.md` a symlink to it                  | symlink replaced by the `@AGENTS.md` pointer                                          |
| `CLAUDE.md` real, `AGENTS.md` missing or a symlink to it        | **migrated**: content moves to `AGENTS.md`, `CLAUDE.md` becomes `@AGENTS.md`          |
| `GEMINI.md` real, `AGENTS.md` missing or a symlink to it        | **migrated**: content moves to `AGENTS.md`, `GEMINI.md` removed, pointer written      |
| 2+ independent real files (`AGENTS.md`/`CLAUDE.md`/`GEMINI.md`) | **CONFLICT** → ask the user, re-run with `--resolve-conflict agents\|claude\|gemini`  |

Always edit `AGENTS.md`. Avoid `@path` file-inlining syntax inside `AGENTS.md` itself
(Claude Code inlines `@path`, Codex does not expand it, and Antigravity only inlines
`@[label](path)` while rewriting `@path` to a path reference). `PROJECT_MEMORY.md`
and `memory/*.md` are real files, linked rather than inlined, so agents open only the
topics a task needs.

### Nested and modular instruction files

Keep cross-agent rules that every session must follow in the root `AGENTS.md` (within
200 lines and 24,000 bytes), because the three tools handle nested and modular rules
differently:

- **Subdirectory `AGENTS.md` files**: Claude Code loads a subdirectory's `AGENTS.md` /
  `CLAUDE.md` on demand when reading or editing files there. Codex and Antigravity only
  walk between the workspace `cwd` and the repository root, so they do **not** auto-load
  files under subfolders when launched from the repo root. Move module-specific details
  into subdirectory `AGENTS.md` files or `docs/` to keep the root small, **list their
  paths explicitly in the root 「导航」 section** so Codex/Antigravity agents know to
  read them on demand, and open each child file with `../AGENTS.md 仍然适用`. Write child
  files by hand rather than running `setup_context.py --dir <subdir>`.
- **Tool-specific modular rules**: `.claude/rules/*.md` is read only by Claude Code
  (files with `paths:` load on demand and summarize on compaction; files without `paths:`
  stay active and re-inject from disk). `.agents/rules/*.md` is read only by Antigravity
  (one directory level deep unless listed in `.agents/rules.json`, and every file **must**
  start with YAML frontmatter declaring `trigger: always_on | model_decision | glob | manual`,
  or Antigravity silently discards it). Use these only for tool-specific or scoped
  guidance; put shared invariants in the root `AGENTS.md`.
