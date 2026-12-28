#!/usr/bin/env python3
"""Fails if layout convergence, convention upgrade, or validation in setup_context.py breaks.
Run: python3 test_setup_context.py"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import setup_context as sc

TPL = sc.template_convention()
assert TPL.rstrip("\n").endswith("-->"), "template convention must end with the marker"
assert "<!-- bootstrap-agents convention v" in TPL, "template convention must carry bootstrap-agents marker"


def run_proc(d, *flags):
    return subprocess.run(
        [sys.executable, str(HERE / "setup_context.py"), "--dir", str(d), *flags],
        capture_output=True,
        text=True,
    )


def run(d, *flags):
    return run_proc(d, *flags).stdout


def seed_memory(d):
    """A current-layout memory and a hook that runs its gate."""
    sc.ensure_memory(d, "t", [])
    if not (d / ".husky").exists():
        (d / ".husky").mkdir()
    (d / ".husky" / "commit-msg").write_text(sc.HOOK_PROBE_SOFT + "\n")


SINGLE_FILE = """# 项目记忆 — t

## 已验证的事实

- [2026-01-01] 事实 A

## 失败尝试

## 上次会话

## 下次运行
"""

BASE = (
    "# x\n\n## 技术栈\n- go\n\n## 导航\n- src/\n\n## 命令\n- make\n\n"
    "## 工作流与陷阱\n- push 前先问\n\n## 代码风格\n- fmt\n\n"
    "## 禁止文件\n- dist\n\n## 审查规则\n- ci\n\n"
)

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # fresh dir -> created from template, marker present, CLAUDE.md pointer written, no GEMINI.md
    out = run(d)
    assert "created AGENTS.md from template" in out, out
    assert sc.convention_state((d / "AGENTS.md").read_text())["state"] == "latest"
    assert (d / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert not (d / "GEMINI.md").exists()
    # the memory starts in the topics layout and passes its own gate
    assert "](memory/general.md)" in (d / "PROJECT_MEMORY.md").read_text() and (d / "memory" / "general.md").is_file()
    assert "created memory/general.md" in out and "memory-layout" not in out, out
    v = run(d, "--validate")
    assert "PASS 项目记忆: 索引与 1 个主题文件一一对应" in v and "PASS 项目记忆 (回写约定): latest" in v, v
    # no hook runs the gate -> WARN; a commented call does not count, a Makefile target does
    assert "WARN 没有提交钩子在跑记忆门禁" in v, v
    (d / "Makefile").write_text("# python3 scripts/memory.py\n")
    assert "没有提交钩子" in run(d, "--validate")
    (d / "Makefile").write_text("check:\n\tpython3 ~/x/scripts/memory.py check PROJECT_MEMORY.md\n")
    assert "没有提交钩子" not in run(d, "--validate")

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # hooks reached through core.hooksPath and .git/hooks count as well
    seed_memory(d)
    (d / ".husky" / "commit-msg").unlink()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    assert not sc.memory_gate_wired(d)
    (d / ".git" / "hooks").mkdir(exist_ok=True)
    (d / ".git" / "hooks" / "pre-commit").write_text(sc.HOOK_PROBE_SOFT)
    assert sc.memory_gate_wired(d)
    (d / "tools").mkdir()
    subprocess.run(["git", "-C", str(d), "config", "core.hooksPath", "tools"], check=True)
    assert not sc.memory_gate_wired(d), "git ignores .git/hooks once core.hooksPath is set"
    (d / "tools" / "pre-commit").write_text(sc.HOOK_PROBE_SOFT)
    assert sc.memory_gate_wired(d)

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # single-file memory: a marked older convention stays, with the migration hint
    f = d / "AGENTS.md"
    old = BASE + "## 项目记忆 (回写约定)\n旧正文 PROJECT_MEMORY.md\n<!-- bootstrap-agents convention v5 -->\n"
    f.write_text(old)
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    (d / "PROJECT_MEMORY.md").write_text(SINGLE_FILE)
    out = run(d)
    assert "memory-layout: single-file (legacy)" in out and "「迁移到分主题布局」" in out, out
    assert f.read_text() == old and (d / "PROJECT_MEMORY.md").read_text() == SINGLE_FILE and not (d / "memory").exists()
    v = run_proc(d, "--validate")
    assert v.returncode == 0 and "PASS 项目记忆 (回写约定): 旧布局（v5 约定）" in v.stdout, v.stdout
    assert "PASS PROJECT_MEMORY.md: 总大小" in v.stdout and "(max 24000)" in v.stdout, v.stdout
    r = run_proc(d, "--upgrade-convention")
    assert r.returncode == 2 and "memory-layout: single-file (legacy)" in r.stderr and f.read_text() == old, r.stderr
    # an old bootstrap-claude marker is not advertised as auto-upgradable either
    f.write_text(old.replace("bootstrap-agents convention v5", "bootstrap-claude convention v3"))
    out = run(d)
    assert "可自动升级 0 项" in out and "旧正文" in f.read_text(), out
    # once migrated, the block upgrades as before
    subprocess.run(
        [sys.executable, str(HERE / "memory.py"), "split", str(d / "PROJECT_MEMORY.md"), "--topic", "a=说明"],
        check=True, capture_output=True,
    )
    out = run(d, "--upgrade-convention")
    assert "convention: upgraded" in out and "memory-layout" not in out, out
    assert sc.convention_state(f.read_text())["state"] == "latest" and run_proc(d, "--validate").returncode == 0

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # legacy diverged block: reported, untouched without flag; replaced (old text printed) with flag
    f.write_text(BASE + "## 项目记忆 (回写约定)\n跨会话信息记录在 [PROJECT_MEMORY.md](./PROJECT_MEMORY.md)。完成任务后回写。\n")
    out = run(d)
    assert "OUTDATED (legacy" in out and "完成任务后回写" in f.read_text(), out
    out = run(d, "--upgrade-convention")
    t = f.read_text()
    assert "完成任务后回写" in out and "完成任务后回写" not in t and t.rstrip().endswith("-->") and "- go" in t, out
    assert sc.convention_state(t)["state"] == "latest"

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # legacy bootstrap-claude marked block + custom text after marker -> lossless auto upgrade to bootstrap-agents
    f.write_text(BASE + "## 项目记忆 (回写约定)\n旧正文\n<!-- bootstrap-claude convention v4 -->\n\n自定义补充段\n")
    out = run(d)
    t = f.read_text()
    assert "upgraded" in out and "旧正文" not in t and "自定义补充段" in t and "memory.py check" in t, out
    assert "<!-- bootstrap-agents convention v" in t and "bootstrap-claude convention" not in t, t
    assert t.index("-->") < t.index("自定义补充段")

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # project-custom lines INSIDE a marked block (before the marker) are dropped on upgrade,
    # but printed so the operator can re-add them; lines that match the template are not printed
    tpl_first = TPL.split("\n")[2]
    f.write_text(
        BASE
        + "## 项目记忆 (回写约定)\n\n"
        + tpl_first
        + "\n\n@PROJECT_MEMORY.md\n\n"
        "回写按 PR 合并后的状态写。\n<!-- bootstrap-claude convention v2 -->\n\n标记后的段落\n"
    )
    out = run(d)
    t = f.read_text()
    assert "upgraded" in out and "AFTER the end marker" in out, out
    assert "@PROJECT_MEMORY.md" in out and "回写按 PR 合并后的状态写。" in out, out
    assert out.count(tpl_first) == 0, out
    assert "@PROJECT_MEMORY.md" not in t and "标记后的段落" in t and sc.convention_state(t)["state"] == "latest"

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # a missing required section is inserted BEFORE the convention block, which stays last
    f.write_text(BASE.replace("## 导航\n- src/\n\n", "") + TPL + "\n标记后的段落\n")
    out = run(d)
    t = f.read_text()
    assert "appended missing sections" in out and "导航" in out, out
    assert t.index("## 导航") < t.index("## 项目记忆 (回写约定)") and "\n\n## 项目记忆" in t, t
    assert t.rstrip().endswith("标记后的段落") and sc.convention_state(t)["state"] == "latest"

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # same text, no marker, custom trailing paragraph -> marker inserted before custom text (prefix rule)
    body = TPL.rstrip("\n").rsplit("\n", 1)[0]
    f.write_text(BASE + body + "\n\n事实写回速查:\n- 决策 → ADR\n")
    out = run(d)
    t = f.read_text()
    assert "upgraded" in out and "-->\n\n事实写回速查" in t, out
    assert sc.convention_state(t)["state"] == "latest"
    before = t
    out = run(d)
    assert "convention: latest" in out and f.read_text() == before, out

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # unmanaged: mentions memory file, no heading -> reported, file untouched
    f.write_text(BASE + "读 PROJECT_MEMORY.md 再开工。\n")
    before = f.read_text()
    out = run(d)
    assert "unmanaged" in out and f.read_text() == before, out
    assert "FAIL 项目记忆" in run(d, "--validate")

BASE_EN = (
    "# x\n\n## Tech Stack\n- go\n\n## Repo Map\n- src/\n\n## Commands\n- make\n\n"
    "## Workflow\n- ask before push\n\n## Code Style\n- fmt\n\n"
    "## Protected Files\n- dist\n\n## Code Review\n- ci\n\n"
)

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # English headings are recognised by alias: nothing appended except the convention block
    f.write_text(BASE_EN)
    out = run(d)
    t = f.read_text()
    assert "already has all required sections" in out, out
    assert "_待填写_" not in t and "## 技术栈" not in t, t
    v = run(d, "--validate")
    assert "缺失" not in v and "占位符" not in v, v
    assert "技术栈 (匹配 ## Tech Stack): 已填写" in v, v

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # Firefox layout: AGENTS.md real + CLAUDE.md is the one-line import -> no CONFLICT, nothing rewritten
    (d / "AGENTS.md").write_text(BASE)
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    r = run_proc(d)
    assert r.returncode == 0 and "source of truth: AGENTS.md" in r.stdout, r.stdout + r.stderr
    assert (d / "CLAUDE.md").read_text() == "@AGENTS.md\n" and "pointer:" not in r.stdout
    assert "指向一致" in run(d, "--validate")

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # legacy Claude layout: CLAUDE.md real + AGENTS.md symlink -> migrated, no symlink left anywhere
    (d / "CLAUDE.md").write_text(BASE)
    os.symlink("CLAUDE.md", d / "AGENTS.md")
    out = run(d)
    assert "migrated: CLAUDE.md content moved to AGENTS.md" in out, out
    a, c = d / "AGENTS.md", d / "CLAUDE.md"
    assert a.is_file() and not a.is_symlink() and "- go" in a.read_text()
    assert c.is_file() and not c.is_symlink() and c.read_text() == "@AGENTS.md\n"
    before = (a.read_text(), c.read_text())
    run(d)
    assert (a.read_text(), c.read_text()) == before

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # legacy Gemini layout: only GEMINI.md -> migrated to AGENTS.md, GEMINI.md removed, CLAUDE.md pointer written
    (d / "GEMINI.md").write_text(BASE)
    out = run(d)
    assert "migrated: GEMINI.md content moved to AGENTS.md" in out, out
    assert (d / "AGENTS.md").is_file() and "- go" in (d / "AGENTS.md").read_text()
    assert not (d / "GEMINI.md").exists() and not (d / "GEMINI.md").is_symlink()
    assert (d / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert run_proc(d, "--validate").returncode == 0

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # redundant GEMINI.md symlink pointing to AGENTS.md -> validate FAILs, bootstrap cleans it
    (d / "AGENTS.md").write_text(BASE + TPL)
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    seed_memory(d)
    os.symlink("AGENTS.md", d / "GEMINI.md")
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and "冗余 GEMINI.md" in v.stdout, v.stdout
    out = run(d)
    assert "removed redundant GEMINI.md symlink" in out, out
    assert not (d / "GEMINI.md").exists() and not (d / "GEMINI.md").is_symlink()
    assert run_proc(d, "--validate").returncode == 0

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # lone pointer: CLAUDE.md = @AGENTS.md, no AGENTS.md -> AGENTS.md created, pointer untouched
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    out = run(d)
    assert "created AGENTS.md from template" in out, out
    assert (d / "CLAUDE.md").read_text() == "@AGENTS.md\n" and (d / "AGENTS.md").is_file()

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # 2-way conflict: CLAUDE.md + AGENTS.md -> exit 2 without flag; --resolve-conflict claude moves CLAUDE.md
    (d / "CLAUDE.md").write_text(BASE)
    (d / "AGENTS.md").write_text("# other\n")
    r = run_proc(d)
    assert r.returncode == 2 and "CONFLICT" in r.stderr, r.stderr
    out = run(d, "--resolve-conflict", "claude")
    assert (d / "AGENTS.md.bak").read_text() == "# other\n" and "- go" in (d / "AGENTS.md").read_text(), out
    assert (d / "CLAUDE.md").read_text() == "@AGENTS.md\n"

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # 3-way conflict: AGENTS.md + CLAUDE.md + GEMINI.md -> exit 2; --resolve-conflict gemini converges all
    (d / "AGENTS.md").write_text("# agents\n")
    (d / "CLAUDE.md").write_text("# claude\n")
    (d / "GEMINI.md").write_text(BASE)
    r = run_proc(d)
    assert r.returncode == 2 and "CONFLICT" in r.stderr and "GEMINI.md" in r.stderr, r.stderr
    out = run(d, "--resolve-conflict", "gemini")
    assert (d / "AGENTS.md.bak").read_text() == "# agents\n"
    assert (d / "CLAUDE.md.bak").read_text() == "# claude\n"
    assert not (d / "GEMINI.md").exists()
    assert "- go" in (d / "AGENTS.md").read_text() and (d / "CLAUDE.md").read_text() == "@AGENTS.md\n", out
    assert run_proc(d, "--validate").returncode == 0

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # line gate: a ~290-line context file FAILs at default 200 and passes with --max-lines 400
    f.write_text(BASE + "".join(f"- filler {i}\n" for i in range(250)))
    run(d)
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and "FAIL AGENTS.md:" in v.stdout and "行 (max 200" in v.stdout, v.stdout
    v = run_proc(d, "--validate", "--max-lines", "400")
    assert v.returncode == 0 and "PASS AGENTS.md:" in v.stdout, v.stdout

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    f = d / "AGENTS.md"
    # byte gate: short line count (<200 lines) but >24,000 bytes FAILs validate; --max-context-bytes overrides
    long_lines = "".join(f"- {'a' * 300} {i}\n" for i in range(90))
    f.write_text(BASE + long_lines)
    run(d)
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and "B (max 24000" in v.stdout and "FAIL AGENTS.md:" in v.stdout, v.stdout
    v = run_proc(d, "--validate", "--max-context-bytes", "40000")
    assert v.returncode == 0, v.stdout

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # AGENTS.override.md -> WARN on both bootstrap and validate, but validate still exits 0
    (d / "AGENTS.md").write_text(BASE)
    (d / "AGENTS.override.md").write_text("# local override\n")
    seed_memory(d)
    out = run(d)
    assert "WARNING: AGENTS.override.md" in out, out
    v = run_proc(d, "--validate")
    assert v.returncode == 0 and "WARN 根目录存在 AGENTS.override.md" in v.stdout and "1 WARN" in v.stdout, v.stdout

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # legacy CLAUDE.md real + AGENTS.md symlink -> validate MUST FAIL as legacy layout (not false PASS)
    (d / "CLAUDE.md").write_text(BASE + TPL)
    os.symlink("CLAUDE.md", d / "AGENTS.md")
    seed_memory(d)
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and "FAIL" in v.stdout and "legacy:" in v.stdout, v.stdout
    assert "PASS 指向一致" not in v.stdout, v.stdout

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # stale bootstrap-claude references in Makefile / pre-commit / AGENTS.md body:
    # - default run detects them and offers --upgrade-legacy without mutating Makefile/hooks
    # - --validate FAILs on executable hook/Makefile legacy artifacts and WARNs on prose ref
    # - --upgrade-legacy upgrades Makefile and hook idempotently, leaving prose ref as manual WARN
    (d / "AGENTS.md").write_text(
        BASE
        + "旧指引: python3 ~/.claude/skills/bootstrap-claude/scripts/memory.py check PROJECT_MEMORY.md\n\n"
        + TPL
    )
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    seed_memory(d)
    old_mk = (
        "PYTHON ?= python3\n"
        "# MEMORY_CHECKER: bootstrap-claude 的记忆格式检查脚本\n"
        "MEMORY_CHECKER ?= $(HOME)/.claude/skills/bootstrap-claude/scripts/memory.py\n"
        "memory-check:\n"
        "\t$(PYTHON) \"$(MEMORY_CHECKER)\" check PROJECT_MEMORY.md\n"
    )
    old_pc = (
        "repos:\n"
        "  - repo: local\n"
        "    hooks:\n"
        "      - id: project-memory\n"
        "        entry: bash -c 's=\"$HOME/.claude/skills/bootstrap-claude/scripts/memory.py\"; [ -f \"$s\" ] || exit 0; python3 \"$s\" check PROJECT_MEMORY.md'\n"
    )
    (d / "Makefile").write_text(old_mk)
    (d / ".pre-commit-config.yaml").write_text(old_pc)

    out = run(d)
    assert "legacy:" in out and "--upgrade-legacy" in out, out
    assert "Makefile:3" in out and ".pre-commit-config.yaml:5" in out and "AGENTS.md:" in out, out
    # default run must NOT touch Makefile or pre-commit
    assert (d / "Makefile").read_text() == old_mk
    assert (d / ".pre-commit-config.yaml").read_text() == old_pc

    v = run_proc(d, "--validate")
    assert v.returncode == 1 and "FAIL" in v.stdout and "Makefile:3" in v.stdout and ".pre-commit-config.yaml:5" in v.stdout, v.stdout
    assert "WARN" in v.stdout and "AGENTS.md:" in v.stdout, v.stdout

    up = run(d, "--upgrade-legacy")
    assert "upgraded legacy" in up, up
    new_mk = (d / "Makefile").read_text()
    new_pc = (d / ".pre-commit-config.yaml").read_text()
    assert "bootstrap-claude" not in new_mk and "$(firstword $(wildcard" in new_mk, new_mk
    assert "@test -n \"$(MEMORY_CHECKER)\"" in new_mk, new_mk
    assert "bootstrap-claude" not in new_pc and "$HOME/.agents/skills" in new_pc and "$HOME/.claude/skills" in new_pc, new_pc
    assert "[ -n \"$s\" ] || exit 0" in new_pc, new_pc

    # idempotent on second --upgrade-legacy run
    up2 = run(d, "--upgrade-legacy")
    assert (d / "Makefile").read_text() == new_mk
    assert (d / ".pre-commit-config.yaml").read_text() == new_pc
    assert "upgraded legacy" not in up2, up2

    # after --upgrade-legacy, validate exits 0 (only manual AGENTS.md prose WARN remains)
    v2 = run_proc(d, "--validate")
    assert v2.returncode == 0 and "FAIL" not in v2.stdout and "WARN" in v2.stdout and "AGENTS.md:" in v2.stdout, v2.stdout

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # direct hook invocation in .husky/pre-commit and lefthook.yml -> strict 4-root probe on --upgrade-legacy
    (d / "AGENTS.md").write_text(BASE + TPL)
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    seed_memory(d)
    (d / ".husky" / "pre-commit").write_text(
        "#!/bin/sh\npython3 ~/.claude/skills/bootstrap-claude/scripts/memory.py check PROJECT_MEMORY.md\n"
    )
    (d / "lefthook.yml").write_text(
        "pre-commit:\n  commands:\n    memory:\n      run: s=\"$HOME/.claude/skills/bootstrap-claude/scripts/memory.py\"; [ -f \"$s\" ] || exit 0; python3 \"$s\" check PROJECT_MEMORY.md\n"
    )
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and ".husky/pre-commit:2" in v.stdout and "lefthook.yml:4" in v.stdout, v.stdout
    run(d, "--upgrade-legacy")
    husky_t = (d / ".husky" / "pre-commit").read_text()
    lh_t = (d / "lefthook.yml").read_text()
    assert "bootstrap-claude" not in husky_t and "$HOME/.agents/skills" in husky_t and "exit 2" in husky_t, husky_t
    assert "bootstrap-claude" not in lh_t and "$HOME/.agents/skills" in lh_t and "exit 0" in lh_t, lh_t
    assert run_proc(d, "--validate").returncode == 0

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # legacy convention marker alone is handled by convention_state, not double-warned as a stale ref
    (d / "AGENTS.md").write_text(BASE + "## 项目记忆 (回写约定)\n旧正文\n<!-- bootstrap-claude convention v3 -->\n")
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    seed_memory(d)
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and "outdated (marked)" in v.stdout and "legacy:" in v.stdout, v.stdout
    assert "WARN" not in v.stdout, v.stdout
    # after running bootstrap, convention upgrades cleanly with no stale-ref warning
    out = run(d)
    assert "upgraded" in out, out
    v2 = run_proc(d, "--validate")
    assert v2.returncode == 0 and "WARN" not in v2.stdout and "legacy:" not in v2.stdout, v2.stdout

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    # .githooks/pre-commit multiline legacy bootstrap-claude check -> FAIL, upgraded idempotently with --upgrade-legacy
    (d / "AGENTS.md").write_text(BASE + TPL)
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    seed_memory(d)
    (d / ".githooks").mkdir()
    gh = d / ".githooks" / "pre-commit"
    gh.write_text(
        "#!/bin/sh\n"
        'MEMORY_CHECK="$HOME/.claude/skills/bootstrap-claude/scripts/memory.py"\n'
        'if [ -f "$MEMORY_CHECK" ]; then\n'
        '    python3 "$MEMORY_CHECK" check PROJECT_MEMORY.md\n'
        "fi\n"
    )
    # non-executable .githooks/pre-commit should also WARN
    v = run_proc(d, "--validate")
    assert v.returncode == 1 and ".githooks/pre-commit:2" in v.stdout and "缺少可执行权限" in v.stdout, v.stdout
    gh.chmod(0o755)
    run(d, "--upgrade-legacy")
    gh_t = gh.read_text()
    assert "bootstrap-claude" not in gh_t and "$HOME/.agents/skills" in gh_t and "exit 0" in gh_t, gh_t
    v2 = run_proc(d, "--validate")
    assert v2.returncode == 0 and "WARN" not in v2.stdout, v2.stdout
    # second upgrade is 0-diff idempotent
    run(d, "--upgrade-legacy")
    assert gh.read_text() == gh_t

with tempfile.TemporaryDirectory() as tmp:
    import json
    d = Path(tmp)
    (d / "AGENTS.md").write_text(BASE + TPL)
    (d / "CLAUDE.md").write_text("@AGENTS.md\n")
    seed_memory(d)

    # --sync-hooks auto on clean repo with zero hooks -> must NOT create empty configs
    s0 = run_proc(d, "--sync-hooks")
    assert s0.returncode == 0 and not (d / ".claude/settings.json").exists() and not (d / ".codex/hooks.json").exists(), s0.stdout

    # Existing custom Claude settings + 1 existing repo hook without timeout -> validate warns timeout + cross-client drift
    (d / "scripts/hooks").mkdir(parents=True)
    existing_guard = d / "scripts/hooks/guard-existing.py"
    existing_guard.write_text(
        'import json, sys\n'
        'ti = json.load(sys.stdin).get("tool_input", {})\n'
        'cmd = ti.get("command") or ti.get("cmd") or ""\n'
    )
    (d / ".claude").mkdir()
    (d / ".claude/settings.json").write_text(json.dumps({
        "permissions": {"allow": ["Bash(make test)"]},
        "hooks": {
            "PreToolUse": [{
                "matcher": "Bash",
                "hooks": [{"type": "command", "command": 'python3 "$CLAUDE_PROJECT_DIR/scripts/hooks/guard-existing.py"'}],
            }]
        },
    }, indent=2) + "\n")
    v = run_proc(d, "--validate")
    assert v.returncode == 0 and "未显式设置 timeout" in v.stdout and "跨端护栏漂移" in v.stdout, v.stdout

    # --sync-hooks auto syncs existing script to .codex/hooks.json without duplicating Claude entry or losing permissions
    s1 = run_proc(d, "--sync-hooks")
    assert s1.returncode == 0 and (d / ".codex/hooks.json").is_file(), s1.stdout + s1.stderr
    c_cfg = json.loads((d / ".claude/settings.json").read_text())
    x_cfg = json.loads((d / ".codex/hooks.json").read_text())
    assert c_cfg["permissions"] == {"allow": ["Bash(make test)"]}
    assert len(c_cfg["hooks"]["PreToolUse"][0]["hooks"]) == 1
    assert len(x_cfg["hooks"]["PreToolUse"][0]["hooks"]) == 1

    # Add a second script via --sync-hooks <script>: lossless merge + 2nd run 0-diff idempotent
    g2 = d / "scripts/hooks/guard-second.py"
    g2.write_text(
        'import json, sys\n'
        'ti = json.load(sys.stdin).get("tool_input", {})\n'
        'cmd = ti.get("command") or ti.get("cmd") or ""\n'
    )
    s2 = run_proc(d, "--sync-hooks", "scripts/hooks/guard-second.py")
    assert s2.returncode == 0, s2.stderr
    c_after1 = (d / ".claude/settings.json").read_text()
    x_after1 = (d / ".codex/hooks.json").read_text()
    s3 = run_proc(d, "--sync-hooks", "scripts/hooks/guard-second.py")
    assert s3.returncode == 0 and (d / ".claude/settings.json").read_text() == c_after1 and (d / ".codex/hooks.json").read_text() == x_after1
    assert len(json.loads(c_after1)["hooks"]["PreToolUse"][0]["hooks"]) == 2
    assert len(json.loads(x_after1)["hooks"]["PreToolUse"][0]["hooks"]) == 2

    # Reject Codex-incompatible PreToolUse allow script, Stop script without stop_hook_active, and outside-repo script
    bad_allow = d / "scripts/hooks/bad-allow.py"
    bad_allow.write_text('print(\'{"hookSpecificOutput":{"permissionDecision":"allow"}}\')\n')
    assert run_proc(d, "--sync-hooks", "scripts/hooks/bad-allow.py").returncode == 2
    bad_stop = d / "scripts/hooks/bad-stop.py"
    bad_stop.write_text('print("{}")\n')
    assert run_proc(d, "--sync-hooks", "scripts/hooks/bad-stop.py", "--hook-event", "Stop").returncode == 2
    assert run_proc(d, "--sync-hooks", "/tmp/outside.py").returncode == 2

    # Validate detects missing script, Codex allow violation, Codex missing cmd compat, and Stop missing stop_hook_active
    (d / ".codex/hooks.json").write_text(json.dumps({
        "hooks": {
            "PreToolUse": [{"matcher": "^(Bash|exec)$", "hooks": [
                {"type": "command", "command": "python3 scripts/hooks/missing.py", "timeout": 5},
                {"type": "command", "command": "python3 scripts/hooks/bad-allow.py", "timeout": 5},
            ]}],
            "Stop": [{"hooks": [
                {"type": "command", "command": "python3 scripts/hooks/bad-stop.py", "timeout": 5},
            ]}],
        }
    }))
    v_bad = run_proc(d, "--validate")
    assert v_bad.returncode == 1
    assert "引用的脚本不存在" in v_bad.stdout
    assert "不支持返回 permissionDecision='allow'" in v_bad.stdout
    assert "未检查 stop_hook_active" in v_bad.stdout

print("test_setup_context: ok")
