#!/usr/bin/env python3
"""Bootstrap & reconcile a project's multi-agent context files (Claude Code, Codex, Antigravity).

Idempotent — safe to run on every invocation. It guarantees that:
  1. A single *source-of-truth* context file (`AGENTS.md`) exists with every `## ` section
     of assets/AGENTS.template.md (the template is the only place section text lives);
     the seven REQUIRED_SECTIONS must be filled with real facts.
  2. CLAUDE.md is the one-line `@AGENTS.md` import so Claude Code reads the same
     content in every version/config; no symlinks are created.
  3. GEMINI.md is converged into AGENTS.md and removed (Antigravity reads AGENTS.md
     directly and loads both files cumulatively if GEMINI.md remains).
  4. PROJECT_MEMORY.md (index) and memory/general.md exist. A single-file PROJECT_MEMORY.md is
     left as it is, and so is its marked convention block, until the memory is migrated.
  5. The 「项目记忆 (回写约定)」 block matches the template (the skill owns that text):
     missing -> appended; same text -> end marker added; marked block (including legacy
     `bootstrap-claude convention vN` markers) -> replaced, in-block lines missing from
     the new template printed; template-prefixed block -> end marker inserted before its
     trailing custom text; a diverged legacy block -> reported, replaced only with
     --upgrade-convention.

Layout (AGENTS.md is always the source of truth; CLAUDE.md is `@AGENTS.md`; no GEMINI.md):
  - None exist / only lone @AGENTS.md pointer             -> create AGENTS.md from template, write CLAUDE.md pointer
  - Only AGENTS.md (real)                                 -> write CLAUDE.md pointer (clean redundant GEMINI.md symlink)
  - Only CLAUDE.md (real)                                 -> migrate content to AGENTS.md, write CLAUDE.md pointer
  - Only GEMINI.md (real)                                 -> migrate content to AGENTS.md, remove GEMINI.md, write pointer
  - 2+ independent real files (AGENTS/CLAUDE/GEMINI)      -> CONFLICT, refuse unless --resolve-conflict given

Existing real files are never overwritten — missing sections are appended,
present content is left untouched.
"""
import argparse
import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from memory import (  # noqa: E402
    DEFAULT_MAX_BYTES, DEFAULT_MAX_TOPICS_BYTES, GENERAL, TOPIC_DIR,
    check_project, index_rows, is_topics_layout, topic_template,
)

ASSETS = SCRIPT_DIR.parent / "assets"
TEMPLATE_FILE = "AGENTS.template.md"
REQUIRED_SECTIONS = ["技术栈", "导航", "命令", "工作流与陷阱", "代码风格", "禁止文件", "审查规则"]
# Canonical section -> lowercase aliases. Matching is substring, case-insensitive,
# against any heading line. Chinese names are the template's; English names cover
# the common AGENTS.md vocabulary (see memory.py REPLACE_SECTIONS for the precedent).
SECTION_ALIASES = {
    "技术栈": ["技术栈", "tech stack", "technology stack", "stack"],
    "导航": ["导航", "navigation", "repo map", "where things live", "architecture", "directory layout"],
    "工作流与陷阱": ["工作流与陷阱", "工作流", "陷阱", "workflow", "gotchas", "pitfalls"],
    "命令": ["命令", "commands", "scripts", "build and test", "build & test"],
    "代码风格": ["代码风格", "code style", "coding style", "style guide", "conventions"],
    "禁止文件": ["禁止文件", "do not edit", "protected files", "forbidden files", "never edit"],
    "审查规则": ["审查规则", "code review", "review rules", "reviewing", "pull request", "merge rules"],
}


def match_section(heading: str, canonical: str) -> bool:
    """Does this heading line name the canonical section (by any alias)?"""
    h = heading.lstrip("#").strip().lower()
    return any(a in h for a in SECTION_ALIASES[canonical])


PLACEHOLDER = "_待填写_"
DEFAULT_MAX_LINES = 200           # Claude Code docs: keep each root context file under ~200 lines
DEFAULT_MAX_CONTEXT_BYTES = 24000 # Antigravity hard cap per rule file (24,000 B); also safely under Codex's 32 KiB total

MEMORY_LINK = "PROJECT_MEMORY.md"
CONV_HEADING_RE = re.compile(r"^##\s+.*(项目记忆|回写约定|project memory|writeback).*$", re.M | re.I)
CONV_MARKER_RE = re.compile(r"^<!-- bootstrap-(?:claude|agents) convention v\d+ -->[ \t]*$", re.M)
LEGACY_MARKER_RE = re.compile(r"^<!-- bootstrap-claude convention v\d+ -->[ \t]*$", re.M)
LEGACY_SKILL_NAME = "bootstrap-claude"
LEGACY_LAYOUT_NOTE = (
    "memory-layout: single-file (legacy) — 旧布局照常可用；迁移见 references/maintain.md"
    "「迁移到分主题布局」，迁移后加 --upgrade-convention 重跑"
)
GATE_CALL = "scripts/memory.py"
HOOK_FILE_NAMES = (".pre-commit-config.yaml", "lefthook.yml", ".lefthook.yml")
MANUAL_SCAN_FILES = ("package.json",)
CONTEXT_FILE_NAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")

HOOK_PROBE_SOFT = (
    's=""; for p in "$HOME/.agents/skills" "$HOME/.claude/skills" '
    '"$HOME/.gemini/config/skills" "$HOME/.codex/skills"; do '
    '[ -f "$p/bootstrap-agents/scripts/memory.py" ] && { '
    's="$p/bootstrap-agents/scripts/memory.py"; break; }; done; '
    '[ -n "$s" ] || exit 0; python3 "$s" check PROJECT_MEMORY.md'
)
HOOK_PROBE_STRICT = (
    's=""; for p in "$HOME/.agents/skills" "$HOME/.claude/skills" '
    '"$HOME/.gemini/config/skills" "$HOME/.codex/skills"; do '
    '[ -f "$p/bootstrap-agents/scripts/memory.py" ] && { '
    's="$p/bootstrap-agents/scripts/memory.py"; break; }; done; '
    '[ -n "$s" ] || { echo "bootstrap-agents/scripts/memory.py not found" >&2; exit 2; }; '
    'python3 "$s" check PROJECT_MEMORY.md'
)
LEGACY_SOFT_HOOK_RE = re.compile(
    r'''s=["'](?:(?:\$HOME|\$\{HOME\}|~|/[^"'\s]+))(?:/\.[^/"'\s]+)*/skills/bootstrap-claude/scripts/memory\.py["'];\s*'''
    r'''\[\s*-f\s+"\$s"\s*\]\s*\|\|\s*exit\s+0;\s*python3?(?:\s+-B)?\s+"\$s"\s+check\s+PROJECT_MEMORY\.md'''
)
LEGACY_DIRECT_CMD_RE = re.compile(
    r'''(?:python3?(?:\s+-B)?|\$\(PYTHON\))\s+["']?(?:(?:\$HOME|\$\{HOME\}|\$\(HOME\)|~|/[^"'\s]+))'''
    r'''(?:/\.[^/"'\s]+)*/skills/bootstrap-claude/scripts/memory\.py["']?\s+check\s+PROJECT_MEMORY\.md'''
)
LEGACY_MULTILINE_SOFT_HOOK_RE = re.compile(
    r'''^([A-Za-z_][A-Za-z0-9_]*)=["']?(?:(?:\$HOME|\$\{HOME\}|~|/[^"'\s]+))(?:/\.[^/"'\s]+)*/skills/bootstrap-claude/scripts/memory\.py["']?[ \t]*\n'''
    r'''if\s+\[\s+-f\s+"?\$\1"?\s+\];\s*then[ \t]*\n'''
    r'''[ \t]*python3?(?:\s+-B)?\s+"?\$\1"?\s+check\s+PROJECT_MEMORY\.md[ \t]*\n'''
    r'''fi[ \t]*$''',
    re.M,
)
LEGACY_HOOK_VAR_ASSIGN_RE = re.compile(
    r'''^[ \t]*[A-Za-z_][A-Za-z0-9_]*=["']?(?:(?:\$HOME|\$\{HOME\}|~|/[^"'\s]+))(?:/\.[^/"'\s]+)*/skills/bootstrap-claude/scripts/memory\.py["']?[ \t]*$'''
)
LEGACY_MAKE_VAR_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)\s*(\?=|:=|=)\s*[^\n]*bootstrap-claude/scripts/memory\.py\s*$"
)


class LegacyFinding(NamedTuple):
    kind: str
    path: str
    line: int | None
    upgradable: bool
    detail: str


def _hook_files(root: Path) -> list:
    files = [root / name for name in HOOK_FILE_NAMES]
    for dirname in (".husky", ".githooks"):
        hdir = root / dirname
        if hdir.is_dir():
            files.extend(sorted(hdir.iterdir()))
    return [p for p in files if not p.is_symlink() and p.is_file()]


def memory_gate_wired(root: Path) -> bool:
    """Does any commit hook or the Makefile call memory.py? Comment lines do not count."""
    files = _hook_files(root) + [root / "Makefile"]
    for args in (["config", "--type=path", "core.hooksPath"], ["rev-parse", "--git-path", "hooks/pre-commit"]):
        try:
            r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
        except OSError:
            break
        if r.returncode == 0 and r.stdout.strip():
            found = root / r.stdout.strip()
            files += sorted(found.iterdir()) if found.is_dir() else [found]
    return any(
        GATE_CALL in line and not line.lstrip().startswith("#")
        for f in files if f.is_file()
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines()
    )


def single_file_memory(root: Path) -> bool:
    memory = root / "PROJECT_MEMORY.md"
    return ultimate(memory) is not None and not is_topics_layout(memory)


def _make_checker_assignment(var: str, op: str) -> str:
    return (
        f"{var} {op} $(firstword $(wildcard \\\n"
        "\t$(HOME)/.agents/skills/bootstrap-agents/scripts/memory.py \\\n"
        "\t$(HOME)/.claude/skills/bootstrap-agents/scripts/memory.py \\\n"
        "\t$(HOME)/.gemini/config/skills/bootstrap-agents/scripts/memory.py \\\n"
        "\t$(HOME)/.codex/skills/bootstrap-agents/scripts/memory.py))"
    )


def _loc(f: LegacyFinding) -> str:
    return f"{f.path}:{f.line}" if f.line is not None else f.path


def detect_legacy_artifacts(root: Path) -> list:
    """Detect legacy `bootstrap-claude` layouts, convention blocks, hooks, Makefiles, and prose refs."""
    findings = []
    agents, claude, gemini = root / "AGENTS.md", root / "CLAUDE.md", root / "GEMINI.md"
    au = ultimate(agents)

    if claude.is_file() and not claude.is_symlink() and not is_import_pointer(claude):
        if not agents.exists() or (agents.is_symlink() and au == ultimate(claude)):
            findings.append(LegacyFinding(
                "context-layout", "CLAUDE.md", None, True,
                "CLAUDE.md 为旧真源布局（应迁至 AGENTS.md，CLAUDE.md 改为 @AGENTS.md）",
            ))
    if claude.is_symlink():
        findings.append(LegacyFinding(
            "context-layout", "CLAUDE.md", None, True,
            "CLAUDE.md 为旧符号链接（应改为 @AGENTS.md 导入）",
        ))
    if gemini.exists() or gemini.is_symlink():
        findings.append(LegacyFinding(
            "context-layout", "GEMINI.md", None, True,
            "存在旧 GEMINI.md（Antigravity 直接读取 AGENTS.md，应收敛移除）",
        ))

    for name in CONTEXT_FILE_NAMES:
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if LEGACY_SKILL_NAME not in text:
            continue
        st = convention_state(text)
        skip_range = None
        if st.get("state") in ("latest", "outdated"):
            start_line = text[:st["start"]].count("\n") + 1
            end_line = text[:st["end"]].count("\n") + 1
            if st.get("marked"):
                skip_range = (start_line, end_line)
                if LEGACY_MARKER_RE.search(st["old"]):
                    kept = single_file_memory(root)
                    findings.append(LegacyFinding(
                        "convention-block", name, end_line, not kept,
                        "回写约定仍使用旧 bootstrap-claude 标记" + ("（记忆迁移到分主题布局时一起升级）" if kept else ""),
                    ))
            elif LEGACY_SKILL_NAME in st["old"]:
                skip_range = (start_line, end_line)
                findings.append(LegacyFinding(
                    "convention-block", name, start_line, True,
                    "无标记的旧 bootstrap-claude 回写约定块（需 --upgrade-convention）",
                ))
        for lineno, line in enumerate(text.splitlines(), start=1):
            if LEGACY_SKILL_NAME not in line or CONV_MARKER_RE.match(line):
                continue
            if skip_range and skip_range[0] <= lineno <= skip_range[1]:
                continue
            findings.append(LegacyFinding(
                "stale-reference", name, lineno, False,
                f"残留 {LEGACY_SKILL_NAME} 文本引用",
            ))

    makefile = root / "Makefile"
    if not makefile.is_symlink() and makefile.is_file():
        mk_text = makefile.read_text(encoding="utf-8", errors="replace")
        if LEGACY_SKILL_NAME in mk_text:
            has_checker = any(
                LEGACY_MAKE_VAR_RE.match(l) or LEGACY_DIRECT_CMD_RE.search(l)
                for l in mk_text.splitlines()
            )
            for lineno, line in enumerate(mk_text.splitlines(), start=1):
                if LEGACY_SKILL_NAME not in line:
                    continue
                if LEGACY_MAKE_VAR_RE.match(line) or LEGACY_DIRECT_CMD_RE.search(line):
                    findings.append(LegacyFinding(
                        "makefile-checker", "Makefile", lineno, True,
                        "Makefile 硬编码旧 bootstrap-claude/scripts/memory.py 路径",
                    ))
                elif has_checker and (line.lstrip().startswith("#") or "memory-check" in line or "MEMORY_CHECKER" in line):
                    findings.append(LegacyFinding(
                        "makefile-checker", "Makefile", lineno, True,
                        "Makefile 注释或帮助文本提及旧 bootstrap-claude",
                    ))
                else:
                    findings.append(LegacyFinding(
                        "stale-reference", "Makefile", lineno, False,
                        f"残留 {LEGACY_SKILL_NAME} 文本引用",
                    ))

    for path in _hook_files(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        if LEGACY_SKILL_NAME not in text:
            continue
        rel = path.relative_to(root).as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            if LEGACY_SKILL_NAME not in line:
                continue
            if (
                LEGACY_SOFT_HOOK_RE.search(line)
                or LEGACY_DIRECT_CMD_RE.search(line)
                or (LEGACY_HOOK_VAR_ASSIGN_RE.match(line) and LEGACY_MULTILINE_SOFT_HOOK_RE.search(text))
            ):
                findings.append(LegacyFinding(
                    "hook-command", rel, lineno, True,
                    "提交钩子硬编码旧 bootstrap-claude/scripts/memory.py 路径",
                ))
            else:
                findings.append(LegacyFinding(
                    "stale-reference", rel, lineno, False,
                    f"残留 {LEGACY_SKILL_NAME} 文本引用",
                ))

    for name in MANUAL_SCAN_FILES:
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if LEGACY_SKILL_NAME not in text:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if LEGACY_SKILL_NAME in line:
                findings.append(LegacyFinding(
                    "stale-reference", name, lineno, False,
                    f"残留 {LEGACY_SKILL_NAME} 文本引用",
                ))

    return findings


def _upgrade_makefile(path: Path, actions: list) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    changed = False
    upgraded_vars = []
    out = []
    for line in lines:
        m = LEGACY_MAKE_VAR_RE.match(line)
        if m:
            var, op = m.group(1), m.group(2)
            out.extend(_make_checker_assignment(var, op).splitlines())
            upgraded_vars.append(var)
            changed = True
            continue
        if LEGACY_DIRECT_CMD_RE.search(line):
            make_probe = HOOK_PROBE_STRICT.replace("$", "$$")
            out.append(LEGACY_DIRECT_CMD_RE.sub(lambda _: make_probe, line))
            changed = True
            continue
        out.append(line)

    if changed:
        final_lines = []
        joined = "\n".join(out)
        for line in out:
            if LEGACY_SKILL_NAME in line and (
                line.lstrip().startswith("#") or "memory-check" in line or "MEMORY_CHECKER" in line
            ):
                line = line.replace(LEGACY_SKILL_NAME, "bootstrap-agents")
            for var in upgraded_vars:
                guard_token = f'test -n "$({var})"'
                if (
                    line.startswith("\t")
                    and f"$({var})" in line
                    and "check PROJECT_MEMORY.md" in line
                    and guard_token not in joined
                ):
                    final_lines.append(
                        f'\t@test -n "$({var})" || {{ echo "memory-check: 未找到 bootstrap-agents/scripts/memory.py，'
                        f'请先安装 bootstrap-agents 或传 {var}=<路径>" >&2; exit 2; }}'
                    )
                    joined += "\n" + guard_token
            final_lines.append(line)
        new_text = "\n".join(final_lines) + ("\n" if text.endswith("\n") else "")
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            actions.append("upgraded legacy Makefile: switched memory checker to 4-root bootstrap-agents probe")


def upgrade_legacy_artifacts(root: Path, actions: list) -> None:
    """Idempotently upgrade recognized legacy `bootstrap-claude` Makefiles and hook files."""
    makefile = root / "Makefile"
    if not makefile.is_symlink() and makefile.is_file():
        if any(
            LEGACY_MAKE_VAR_RE.match(l) or LEGACY_DIRECT_CMD_RE.search(l)
            for l in makefile.read_text(encoding="utf-8", errors="replace").splitlines()
        ):
            _upgrade_makefile(makefile, actions)

    for path in _hook_files(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        if LEGACY_SKILL_NAME not in text:
            continue
        new_text = LEGACY_MULTILINE_SOFT_HOOK_RE.sub(lambda _: HOOK_PROBE_SOFT, text)
        new_text = LEGACY_SOFT_HOOK_RE.sub(lambda _: HOOK_PROBE_SOFT, new_text)
        new_text = LEGACY_DIRECT_CMD_RE.sub(lambda _: HOOK_PROBE_STRICT, new_text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            rel = path.relative_to(root).as_posix()
            actions.append(f"upgraded legacy hook {rel}: switched to 4-root bootstrap-agents probe")


def format_legacy_summary(root: Path, findings: list) -> str:
    auto = [f for f in findings if f.upgradable]
    manual = [f for f in findings if not f.upgradable]
    locs = ", ".join(_loc(f) for f in findings[:6])
    if len(findings) > 6:
        locs += f" 等共 {len(findings)} 处"
    cmd = f"python3 {Path(__file__).resolve()} --dir {root} --upgrade-legacy"
    hint = f"；运行 `{cmd}` 升级" if auto else ""
    return (
        f"legacy: 检测到 {len(findings)} 项 bootstrap-claude 旧产物"
        f"（可自动升级 {len(auto)} 项，需手动处理 {len(manual)} 项：{locs}）{hint}"
    )


def load_template(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def ultimate(p: Path):
    """The real file `p` resolves to (following symlinks), or None if it is
    missing, dangling, or not a regular file."""
    try:
        rp = p.resolve()
    except OSError:
        return None
    return rp if rp.is_file() else None


IMPORT_RE = re.compile(r"^@(?:\./)?AGENTS\.md\s*$")
POINTER_TEXT = "@AGENTS.md\n"


def is_import_pointer(p: Path) -> bool:
    """True if `p` is a regular (non-symlink) file whose only non-blank,
    non-comment content is the single line `@AGENTS.md` — Claude Code's
    documented way to read AGENTS.md through CLAUDE.md."""
    if p.is_symlink() or not p.is_file():
        return False
    lines = [l.strip() for l in p.read_text(encoding="utf-8").splitlines()]
    lines = [l for l in lines if l and not l.startswith("<!--")]
    return len(lines) == 1 and bool(IMPORT_RE.match(lines[0]))


def resolve_pointer(p: Path, agents: Path):
    """The real content file `p` stands for: an `@AGENTS.md` import resolves to
    `agents`, a symlink is followed, a regular file is itself. None if missing,
    dangling, or not a regular file."""
    if is_import_pointer(p):
        return ultimate(agents)
    return ultimate(p)


def heading_present(text: str, canonical: str) -> bool:
    for line in text.splitlines():
        s = line.lstrip()
        if s.startswith("#") and match_section(s, canonical):
            return True
    return False


def render(template_name: str, project_name: str) -> str:
    return load_template(template_name).replace("{{PROJECT_NAME}}", project_name)


def template_sections() -> dict:
    """Ordered {title: block} for every `## ` section of AGENTS.template.md.
    The template is the single source of truth for section text."""
    blocks, title, buf = {}, None, []
    for line in load_template(TEMPLATE_FILE).splitlines():
        m = re.match(r"^##\s+(.*)$", line)
        if m:
            if title:
                blocks[title] = "\n".join(buf).rstrip("\n") + "\n"
            title, buf = m.group(1).strip(), [line]
        elif title:
            buf.append(line)
    if title:
        blocks[title] = "\n".join(buf).rstrip("\n") + "\n"
    return blocks


def section_present(text: str, title: str) -> bool:
    """The memory-writeback section is identified by its link, others by heading keyword."""
    if MEMORY_LINK in title or "项目记忆" in title:
        return MEMORY_LINK in text
    return heading_present(text, title)


def template_convention() -> str:
    """The skill-owned writeback block: heading line through the end marker."""
    for title, block in template_sections().items():
        if "项目记忆" in title or "回写约定" in title:
            return block
    raise RuntimeError(f"{TEMPLATE_FILE} has no 项目记忆 section")


def _norm_body(block: str) -> str:
    lines = block.split("\n")[1:]  # drop heading; marker lines are boundary, not content
    lines = [l.rstrip() for l in lines if not CONV_MARKER_RE.match(l)]
    return "\n".join(lines).strip("\n")


def convention_state(text: str) -> dict:
    """{state, start, end, marked}. state in
    missing   - no memory link and no heading: append the block
    unmanaged - memory link present but no writeback heading: report only
    latest    - body equals the template
    outdated  - body differs; marked=True means the block is bounded by the end
                marker (lossless auto-upgrade), else legacy (whole section)"""
    m = CONV_HEADING_RE.search(text)
    if not m:
        return {"state": "unmanaged" if MEMORY_LINK in text else "missing"}
    start = m.start()
    after = text[m.end():]
    mk = CONV_MARKER_RE.search(after)
    nh = re.search(r"^## ", after, re.M)
    if mk and (not nh or mk.start() < nh.start()):
        end, marked = m.end() + mk.end(), True
    else:
        end, marked = (m.end() + nh.start()) if nh else len(text), False
    old = text[start:end]
    tpl = template_convention()
    state = "latest" if _norm_body(old) == _norm_body(tpl) else "outdated"
    return {"state": state, "start": start, "end": end, "marked": marked, "old": old}


def ensure_convention(truth: Path, actions: list, upgrade: bool, single_file: bool):
    """Keep the writeback block current. Marked blocks are replaced and any in-block lines
    missing from the new template are printed; template-prefixed blocks get the end marker
    inserted before their trailing custom text; a legacy block that diverged is replaced only
    with --upgrade-convention, and the old text is printed. The template describes the topics
    layout, so a marked block next to a single-file memory stays."""
    text = truth.read_text(encoding="utf-8")
    st = convention_state(text)
    tpl = template_convention()
    if st["state"] == "missing":
        text = text.rstrip("\n") + "\n\n" + tpl
        truth.write_text(text, encoding="utf-8")
        actions.append(f"convention: appended to {truth.name}")
        return
    if st["state"] == "unmanaged":
        actions.append(f"convention: unmanaged — {truth.name} mentions {MEMORY_LINK} but has no "
                       "「项目记忆 (回写约定)」 heading; add the template block by hand if wanted")
        return
    if st["state"] == "latest":
        if st["marked"]:
            actions.append("convention: latest")
            return
        # same text, no marker yet: insert the marker so future upgrades are bounded
        new = text[:st["start"]] + tpl.rstrip("\n") + "\n" + text[st["end"]:]
        truth.write_text(new, encoding="utf-8")
        actions.append("convention: latest (end marker added)")
        return
    if single_file and st["marked"]:
        actions.append("convention: kept (matches the single-file memory layout)")
        return
    old_body, tpl_body = _norm_body(st["old"]), _norm_body(tpl)
    if st["marked"] or old_body.startswith(tpl_body):
        # bounded, or an old template copy with custom text appended after it
        rem = "" if st["marked"] else old_body[len(tpl_body):].strip("\n")
        custom = ("\n" + rem + "\n") if rem else ""  # one blank line, then the project's own text
        new = text[:st["start"]] + tpl.rstrip("\n") + "\n" + custom + text[st["end"]:]
        truth.write_text(new, encoding="utf-8")
        tpl_lines = set(tpl_body.splitlines())
        dropped = [l for l in old_body.splitlines() if l.strip() and l not in tpl_lines]
        if st["marked"] and dropped:
            actions.append("convention: upgraded (marked block replaced; text after the end marker kept). "
                           "These old in-block lines are not in the new template — re-add any that are "
                           "your own AFTER the end marker:\n" + "\n".join("    " + l for l in dropped))
        elif st["marked"]:
            actions.append("convention: upgraded (marked block replaced; text after the end marker kept)")
        else:
            actions.append("convention: upgraded (end marker inserted; custom text after the template kept)")
        return
    if not upgrade:
        actions.append("convention: OUTDATED (legacy block, not marked) — read the section, then "
                       "re-run with --upgrade-convention; the old text is printed on replacement")
        return
    new = text[:st["start"]] + tpl + text[st["end"]:]
    truth.write_text(new, encoding="utf-8")
    actions.append("convention: upgraded (legacy block replaced; old text below — re-add any "
                   "custom lines AFTER the end marker)\n" + st["old"].rstrip("\n"))


def ensure_claude_pointer(root: Path, actions: list):
    """CLAUDE.md is always the one-line `@AGENTS.md` import: a plain text file
    (survives Windows checkouts without core.symlinks) that Claude Code expands at
    launch. A legacy symlink is replaced; a correct pointer is left alone."""
    claude = root / "CLAUDE.md"
    if is_import_pointer(claude):
        return
    if claude.is_symlink():
        claude.unlink()
        claude.write_text(POINTER_TEXT, encoding="utf-8")
        actions.append("pointer: CLAUDE.md symlink replaced with @AGENTS.md import")
        return
    if not claude.exists():
        claude.write_text(POINTER_TEXT, encoding="utf-8")
        actions.append("pointer: CLAUDE.md -> @AGENTS.md")
        return
    # A regular CLAUDE.md with content can only reach here if main() left it (it never should).
    actions.append("WARNING: CLAUDE.md is a regular file with content and was left untouched")


def ensure_sections(truth: Path, project_name: str, actions: list):
    """Ensure the truth file has the seven required sections + memory link.
    Empty file -> full template. Non-empty -> append only what's missing."""
    text = truth.read_text(encoding="utf-8") if truth.exists() else ""
    if not text.strip():
        truth.write_text(render(TEMPLATE_FILE, project_name), encoding="utf-8")
        actions.append(f"wrote template into {truth.name} (was empty)")
        return

    appended, additions = [], []
    for title, block in template_sections().items():
        if "项目记忆" in title or "回写约定" in title:
            continue  # owned by ensure_convention
        if not section_present(text, title):
            additions.append("\n" + block)
            appended.append(title)
    if additions:
        m = CONV_HEADING_RE.search(text)
        if m:
            # keep the writeback block last: new sections go before it, not after it
            head = text[:m.start()].rstrip("\n") + "\n"
            text = head + "".join(additions) + "\n" + text[m.start():]
        else:
            if not text.endswith("\n"):
                text += "\n"
            text += "".join(additions)
        truth.write_text(text, encoding="utf-8")
        actions.append(f"appended missing sections to {truth.name}: {', '.join(appended)}")
    else:
        actions.append(f"{truth.name} already has all required sections (left untouched)")


def ensure_memory(root: Path, project_name: str, actions: list):
    memory = root / "PROJECT_MEMORY.md"
    if ultimate(memory) is None:
        if memory.is_symlink():
            memory.unlink()
        memory.write_text(render("PROJECT_MEMORY.template.md", project_name), encoding="utf-8")
        actions.append("created PROJECT_MEMORY.md")
    else:
        actions.append("PROJECT_MEMORY.md already exists (left untouched)")
    rows, _ = index_rows(memory.read_text(encoding="utf-8"))
    title = next((t for t, slug, _ in rows if slug == GENERAL), None)
    general = root / TOPIC_DIR / f"{GENERAL}.md"
    if title and not general.exists():
        general.parent.mkdir(exist_ok=True)
        general.write_text(topic_template(title), encoding="utf-8")
        actions.append(f"created {TOPIC_DIR}/{GENERAL}.md")


def section_bodies(text: str) -> dict:
    """Map each `## ` section title -> its body lines (deeper headings included)."""
    bodies, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m and len(m.group(1)) == 2:
            current = m.group(2).strip()
            bodies[current] = []
            continue
        if m and len(m.group(1)) == 1:
            current = None
            continue
        if current is not None:
            bodies[current].append(line)
    return bodies


def section_state(body: list) -> str:
    """'已填写' | '占位符' | '空'. HTML comment lines are hints, not content."""
    content = [l for l in body if l.strip() and not l.strip().startswith("<!--")]
    if not content:
        return "空"
    if all(PLACEHOLDER in l for l in content):
        return "占位符"
    return "已填写"


CLAUDE_HOOKS_REL = Path(".claude/settings.json")
CODEX_HOOKS_REL = Path(".codex/hooks.json")
DEFAULT_CLAUDE_MATCHER = "Bash"
DEFAULT_CODEX_MATCHER = "^(Bash|exec|exec_command)$"
DEFAULT_HOOK_TIMEOUT = 10
SCRIPT_CMD_RE = re.compile(r'(?:python3?|sh|bash)\s+["\']?([^"\'\s;&|]+(?:\.py|\.sh))["\']?')
CODEX_PRETOOL_ALLOW_RE = re.compile(r'"permissionDecision"\s*:\s*"allow"')


def _extract_hook_script_path(cmd: str, root: Path):
    """Return resolved Path if hook command invokes a local .py/.sh script, else None."""
    norm = cmd.replace("$CLAUDE_PROJECT_DIR", str(root)).replace("${CLAUDE_PROJECT_DIR}", str(root))
    m = SCRIPT_CMD_RE.search(norm)
    if not m:
        return None
    raw = os.path.expanduser(m.group(1))
    if "$" in raw or "`" in raw:
        return None
    p = Path(raw) if os.path.isabs(raw) else (root / raw)
    return p.resolve(strict=False)


def _repo_rel(path: Path, root: Path):
    try:
        return path.resolve(strict=False).relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _runner_for(rel: str) -> str:
    return "python3" if rel.endswith(".py") else "sh"


def _iter_config_hook_scripts(cfg_path: Path, root: Path, event_filter=None) -> list:
    """Return list of (event, rel_script_path) for in-repo scripts referenced by a hook JSON."""
    if not cfg_path.is_file():
        return []
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return []
    found = []
    for ev, groups in hooks.items():
        if event_filter and ev != event_filter:
            continue
        if not isinstance(groups, list):
            continue
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            for h in (grp.get("hooks") or []):
                if not isinstance(h, dict):
                    continue
                sp = _extract_hook_script_path(str(h.get("command", "")), root)
                if sp is not None:
                    rel = _repo_rel(sp, root)
                    if rel is not None:
                        found.append((ev, rel))
    return found


def validate_project_hooks(root: Path) -> list:
    """Read-only structural, protocol, and cross-client drift checks for project hooks (Rule Set A)."""
    checks = []
    githooks_dir = root / ".githooks"
    if githooks_dir.is_dir():
        for hf in sorted(githooks_dir.iterdir()):
            if hf.is_file() and not hf.is_symlink() and not os.access(hf, os.X_OK):
                checks.append(("WARN", f".githooks/{hf.name}: 缺少可执行权限（运行 chmod +x）"))

    claude_scripts = set()
    codex_scripts = set()

    for label, rel_cfg, bucket in (
        ("claude", CLAUDE_HOOKS_REL, claude_scripts),
        ("codex", CODEX_HOOKS_REL, codex_scripts),
    ):
        cfg = root / rel_cfg
        if not cfg.is_file():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except Exception as e:
            checks.append(("FAIL", f"{rel_cfg.as_posix()}: JSON 解析失败 ({e})"))
            continue
        if not isinstance(data, dict):
            checks.append(("FAIL", f"{rel_cfg.as_posix()}: 根节点应为 JSON 对象"))
            continue
        hooks = data.get("hooks")
        if hooks is None:
            continue
        if not isinstance(hooks, dict):
            checks.append(("FAIL", f"{rel_cfg.as_posix()}: hooks 字段应为对象"))
            continue
        for ev, groups in hooks.items():
            if not isinstance(groups, list):
                checks.append(("FAIL", f"{rel_cfg.as_posix()}: hooks.{ev} 应为数组"))
                continue
            for grp in groups:
                if not isinstance(grp, dict) or not isinstance(grp.get("hooks"), list):
                    checks.append(("FAIL", f"{rel_cfg.as_posix()}: hooks.{ev} 条目缺少 hooks 数组"))
                    continue
                for h in grp["hooks"]:
                    if not isinstance(h, dict):
                        checks.append(("FAIL", f"{rel_cfg.as_posix()}: hooks.{ev} 处理项应为对象"))
                        continue
                    cmd = str(h.get("command", "")).strip()
                    if not cmd:
                        checks.append(("FAIL", f"{rel_cfg.as_posix()}: hooks.{ev} 存在空 command"))
                        continue
                    if "timeout" not in h:
                        checks.append(("WARN", f"{rel_cfg.as_posix()}: hooks.{ev} ({cmd[:60]}) 未显式设置 timeout"))
                    sp = _extract_hook_script_path(cmd, root)
                    if sp is None:
                        continue
                    rel_sp = _repo_rel(sp, root)
                    display = rel_sp or str(sp)
                    if not sp.is_file():
                        checks.append(("FAIL", f"{rel_cfg.as_posix()}: 引用的脚本不存在 ({display})"))
                        continue
                    if rel_sp is not None:
                        bucket.add((ev, rel_sp))
                    src_txt = sp.read_text(encoding="utf-8", errors="replace")
                    if label == "codex" and ev == "PreToolUse" and CODEX_PRETOOL_ALLOW_RE.search(src_txt):
                        checks.append(("FAIL", f"{rel_cfg.as_posix()}: Codex PreToolUse 不支持返回 permissionDecision='allow' ({display})"))
                    if label == "codex" and ev == "PreToolUse" and "tool_input" in src_txt and 'get("command"' in src_txt and '"cmd"' not in src_txt:
                        checks.append(("WARN", f"{rel_cfg.as_posix()}: {display} 仅读取 tool_input.command，未兼容 Codex tool_input.cmd"))
                    if ev == "Stop" and "stop_hook_active" not in src_txt:
                        checks.append(("FAIL", f"{rel_cfg.as_posix()}: Stop hook {display} 未检查 stop_hook_active（存在死循环风险）"))

    only_claude = sorted(f"{ev}:{p}" for ev, p in (claude_scripts - codex_scripts))
    only_codex = sorted(f"{ev}:{p}" for ev, p in (codex_scripts - claude_scripts))
    if only_claude:
        checks.append((
            "WARN",
            f"跨端护栏漂移: .claude/settings.json 挂载了仓内脚本 ({', '.join(only_claude)})，但 .codex/hooks.json 未同步 — 可运行 --sync-hooks 同步",
        ))
    if only_codex:
        checks.append((
            "WARN",
            f"跨端护栏漂移: .codex/hooks.json 挂载了仓内脚本 ({', '.join(only_codex)})，但 .claude/settings.json 未同步 — 可运行 --sync-hooks 同步",
        ))
    return checks


def merge_hooks_json_lossless(existing: dict, event_name: str, matcher, hook_entry: dict, root: Path, script_rel: str) -> tuple:
    """Losslessly merge a project hook entry into Claude/Codex hook JSON without duplicating or
    overwriting existing entries. Returns (new_obj, changed)."""
    obj = copy.deepcopy(existing) if isinstance(existing, dict) else {}
    hooks = obj.setdefault("hooks", {})
    groups = hooks.setdefault(event_name, [])
    target_cmd = hook_entry["command"].strip()

    # Already registered anywhere under this event for the same script or exact command?
    for grp in groups:
        if not isinstance(grp, dict):
            continue
        for h in (grp.get("hooks") or []):
            if not isinstance(h, dict):
                continue
            cmd = str(h.get("command", "")).strip()
            if cmd == target_cmd:
                return obj, False
            sp = _extract_hook_script_path(cmd, root)
            if sp is not None and _repo_rel(sp, root) == script_rel:
                return obj, False

    for grp in groups:
        if isinstance(grp, dict) and grp.get("matcher") == matcher:
            grp.setdefault("hooks", []).append(copy.deepcopy(hook_entry))
            return obj, True

    new_grp = {"hooks": [copy.deepcopy(hook_entry)]}
    if matcher is not None:
        new_grp = {"matcher": matcher, "hooks": [copy.deepcopy(hook_entry)]}
    groups.append(new_grp)
    return obj, True


def _write_json_atomic(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sync_project_hooks(root: Path, targets: list, default_event: str, timeout: int, actions: list) -> int:
    """Idempotently sync in-repo hook script(s) across .claude/settings.json and .codex/hooks.json.
    Returns 0 on success, 2 on validation error (fail-closed)."""
    pairs = []  # list of (event_name, rel_script_path)
    if targets == ["auto"]:
        seen = set()
        for cfg_rel in (CLAUDE_HOOKS_REL, CODEX_HOOKS_REL):
            for ev, rel in _iter_config_hook_scripts(root / cfg_rel, root):
                if (ev, rel) not in seen:
                    seen.add((ev, rel))
                    pairs.append((ev, rel))
        if not pairs:
            actions.append("hooks: 未检测到已挂载的仓内脚本，保持现状（不生成空壳 hook 配置）")
            return 0
    else:
        for raw in targets:
            p = Path(raw)
            sp = (p if p.is_absolute() else (root / p)).resolve(strict=False)
            rel = _repo_rel(sp, root)
            if rel is None:
                print(f"ERROR: --sync-hooks 只接受仓库内脚本路径（拒绝仓外路径）: {raw}", file=sys.stderr)
                return 2
            if not sp.is_file():
                print(f"ERROR: --sync-hooks 脚本不存在: {rel}", file=sys.stderr)
                return 2
            pairs.append((default_event, rel))

    # Pre-validate all target scripts before touching any file
    for ev, rel in pairs:
        src_txt = (root / rel).read_text(encoding="utf-8", errors="replace")
        if ev == "PreToolUse" and CODEX_PRETOOL_ALLOW_RE.search(src_txt):
            print(
                f"ERROR: {rel} 返回 permissionDecision='allow'，Codex PreToolUse 运行时不支持 allow；"
                "共享拦截脚本只应返回 deny/ask（放行白名单请放个人 .local 或 ~/.codex/rules/default.rules）。",
                file=sys.stderr,
            )
            return 2
        if ev == "Stop" and "stop_hook_active" not in src_txt:
            print(
                f"ERROR: Stop hook {rel} 未检查 stop_hook_active，拒绝同步以防死循环。",
                file=sys.stderr,
            )
            return 2

    claude_path = root / CLAUDE_HOOKS_REL
    codex_path = root / CODEX_HOOKS_REL
    try:
        claude_obj = json.loads(claude_path.read_text(encoding="utf-8")) if claude_path.is_file() else {}
        codex_obj = json.loads(codex_path.read_text(encoding="utf-8")) if codex_path.is_file() else {}
    except Exception as e:
        print(f"ERROR: 现有 hook JSON 解析失败，拒绝覆盖: {e}", file=sys.stderr)
        return 2

    claude_changed = False
    codex_changed = False
    for ev, rel in pairs:
        runner = _runner_for(rel)
        c_matcher = DEFAULT_CLAUDE_MATCHER if ev == "PreToolUse" else None
        x_matcher = DEFAULT_CODEX_MATCHER if ev == "PreToolUse" else None
        c_entry = {"type": "command", "command": f'{runner} "$CLAUDE_PROJECT_DIR/{rel}"', "timeout": timeout}
        x_entry = {"type": "command", "command": f"{runner} {rel}", "timeout": timeout}
        claude_obj, c_chg = merge_hooks_json_lossless(claude_obj, ev, c_matcher, c_entry, root, rel)
        codex_obj, x_chg = merge_hooks_json_lossless(codex_obj, ev, x_matcher, x_entry, root, rel)
        claude_changed = claude_changed or c_chg
        codex_changed = codex_changed or x_chg

    if claude_changed:
        _write_json_atomic(claude_path, claude_obj)
        actions.append(f"hooks: 已无损更新 {CLAUDE_HOOKS_REL.as_posix()}")
    if codex_changed:
        _write_json_atomic(codex_path, codex_obj)
        actions.append(f"hooks: 已无损更新 {CODEX_HOOKS_REL.as_posix()}（Codex 首次加载将提示确认 trusted_hash）")
    if not claude_changed and not codex_changed:
        actions.append("hooks: .claude/settings.json 与 .codex/hooks.json 已同步（无变更）")
    return 0


def cmd_validate(
    root: Path,
    max_bytes: int | None,
    max_lines: int = DEFAULT_MAX_LINES,
    max_context_bytes: int = DEFAULT_MAX_CONTEXT_BYTES,
) -> int:
    """Read-only quality check. Returns the number of FAILs."""
    checks = []  # (status: "PASS" | "WARN" | "FAIL", message: str)
    claude, agents, gemini = root / "CLAUDE.md", root / "AGENTS.md", root / "GEMINI.md"
    cu, au, gu = resolve_pointer(claude, agents), ultimate(agents), ultimate(gemini)

    independent = []
    if au is not None:
        independent.append(("AGENTS.md", au))
    if cu is not None and cu != au:
        independent.append(("CLAUDE.md", cu))
    if gu is not None and gu != au and gu != cu:
        independent.append(("GEMINI.md", gu))

    if len(independent) > 1:
        names = "、".join(name for name, _ in independent)
        checks.append(("FAIL", f"{names} 指向不同内容 (CONFLICT)"))
        truth = None
    else:
        truth = au
        if truth is None:
            checks.append(("FAIL", "缺少上下文文件 AGENTS.md — 先运行 bootstrap"))
        else:
            pointer_ok = True
            if agents.is_symlink():
                checks.append(("FAIL", f"旧布局: AGENTS.md 是指向 {truth.name} 的符号链接（运行 setup_context.py 迁移到真实 AGENTS.md）"))
                pointer_ok = False
            elif claude.is_symlink():
                checks.append(("FAIL", "旧布局: CLAUDE.md 是符号链接（运行 setup_context.py 改为 @AGENTS.md 导入）"))
                pointer_ok = False
            elif not is_import_pointer(claude):
                checks.append(("FAIL", "CLAUDE.md 缺失或不是指向 AGENTS.md 的 @AGENTS.md 导入"))
                pointer_ok = False
            if gemini.exists() or gemini.is_symlink():
                checks.append(("FAIL", "根目录存在冗余 GEMINI.md（Antigravity 直接读取 AGENTS.md，先运行 bootstrap 收敛）"))
                pointer_ok = False
            if pointer_ok:
                checks.append(("PASS", "指向一致: 真实文件为 AGENTS.md，CLAUDE.md 为 @AGENTS.md 导入，无冗余 GEMINI.md"))

    if (root / "AGENTS.override.md").exists():
        checks.append(("WARN", "根目录存在 AGENTS.override.md：Codex 会优先读它并忽略同目录的 AGENTS.md"))

    if truth is not None:
        text = truth.read_text(encoding="utf-8")
        n_lines = len(text.splitlines())
        n_bytes = len(text.encode("utf-8"))
        checks.append((
            "PASS" if n_lines <= max_lines else "FAIL",
            f"{truth.name}: {n_lines} 行 (max {max_lines}；超长降低遵循度，模块专属内容移到子目录文件或 docs/ 并在「导航」注明路径)",
        ))
        checks.append((
            "PASS" if n_bytes <= max_context_bytes else "FAIL",
            f"{truth.name}: {n_bytes} B (max {max_context_bytes}；Antigravity 单文件上限 24 KB，Codex 合并上限 32 KiB)",
        ))
        bodies = section_bodies(text)
        for section in REQUIRED_SECTIONS:
            hit = next((t for t in bodies if match_section(t, section)), None)
            if hit is None:
                checks.append(("FAIL", f"{section}: 缺失"))
            else:
                state = section_state(bodies[hit])
                label = section if hit == section else f"{section} (匹配 ## {hit})"
                checks.append(("PASS" if state == "已填写" else "FAIL", f"{label}: {state}"))
        st = convention_state(text)
        label = st["state"] + ("" if st["state"] != "outdated" else (" (marked)" if st["marked"] else " (legacy)"))
        single = single_file_memory(root)
        if single and st["state"] == "outdated" and st["marked"]:
            version = re.search(r"convention (v\d+)", CONV_MARKER_RE.search(st["old"]).group(0)).group(1)
            checks.append(("PASS", f"项目记忆 (回写约定): 旧布局（{version} 约定）"))
        else:
            checks.append(("PASS" if st["state"] == "latest" else "FAIL", f"项目记忆 (回写约定): {label}"))
            if single and st["state"] == "latest":
                checks.append(("WARN", "回写约定按分主题布局写，PROJECT_MEMORY.md 还是单文件 — 迁移见 references/maintain.md「迁移到分主题布局」"))

    memory = root / "PROJECT_MEMORY.md"
    if ultimate(memory) is None:
        checks.append(("FAIL", "PROJECT_MEMORY.md: 缺失"))
    else:
        prefix = "PROJECT_MEMORY.md" if single_file_memory(root) else "项目记忆"
        for ok, msg in check_project(memory, max_bytes):
            checks.append(("PASS" if ok else "FAIL", f"{prefix}: {msg.strip()}"))
        # measured on 13 repositories: 180 of 180 deletions declared with a hook, 22 of 344 without
        if not memory_gate_wired(root):
            checks.append(("WARN", "没有提交钩子在跑记忆门禁 — 接入方法见 references/bootstrap.md「Step 4: offer a commit hook」"))

    legacy = detect_legacy_artifacts(root)
    exec_legacy = [f for f in legacy if f.kind in ("hook-command", "makefile-checker")]
    prose_legacy = [f for f in legacy if f.kind == "stale-reference"]
    if exec_legacy:
        locs = ", ".join(_loc(f) for f in exec_legacy[:5])
        checks.append(("FAIL", f"发现旧 bootstrap-claude 可执行产物 ({locs}) — 运行 setup_context.py --dir {root} --upgrade-legacy 升级"))
    if prose_legacy:
        locs = ", ".join(_loc(f) for f in prose_legacy[:5])
        checks.append(("WARN", f"发现旧 bootstrap-claude 文本引用 ({locs}) — 请手动改用 bootstrap-agents"))

    checks.extend(validate_project_hooks(root))

    fails = sum(1 for st, _ in checks if st == "FAIL")
    warns = sum(1 for st, _ in checks if st == "WARN")
    print(f"validate: {root}")
    for st, msg in checks:
        print(f"  {st} {msg}")
    if legacy:
        print(format_legacy_summary(root, legacy))
    if fails:
        tail = f" ({warns} WARN)" if warns else ""
        print(f"result: {fails} FAIL{tail}")
    elif warns:
        print(f"result: all PASS ({warns} WARN)")
    else:
        print("result: all PASS")
    return fails


def _backup_file(path: Path) -> Path:
    bak = path.with_suffix(path.suffix + ".bak")
    os.replace(path, bak)
    return bak


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default=".", help="workspace directory (default: cwd)")
    ap.add_argument("--project-name", default=None,
                    help="name used in templates (default: directory name)")
    ap.add_argument("--resolve-conflict", choices=["claude", "agents", "gemini"], default=None,
                    help="when two or more of AGENTS.md / CLAUDE.md / GEMINI.md are independent "
                         "real files, pick whose content becomes AGENTS.md; the others are backed "
                         "up to *.bak, CLAUDE.md becomes the one-line @AGENTS.md import, and "
                         "GEMINI.md is removed")
    ap.add_argument("--upgrade-convention", action="store_true",
                    help="replace a legacy (unmarked, diverged) 回写约定 block with the template "
                         "version; marked blocks upgrade automatically without this flag. "
                         "Refused while PROJECT_MEMORY.md is still single-file")
    ap.add_argument("--upgrade-legacy", action="store_true",
                    help="also upgrade recognized legacy bootstrap-claude Makefile and hook entries "
                         "to the 4-root bootstrap-agents probe (idempotent)")
    ap.add_argument("--sync-hooks", nargs="*", metavar="SCRIPT", default=None,
                    help="idempotently sync in-repo project hook script(s) across .claude/settings.json "
                         "and .codex/hooks.json; pass no script (or 'auto') to sync already-registered "
                         "in-repo scripts without creating empty configs")
    ap.add_argument("--hook-event", choices=["PreToolUse", "Stop"], default="PreToolUse",
                    help="hook event used when registering new script(s) via --sync-hooks (default PreToolUse)")
    ap.add_argument("--hook-timeout", type=int, default=DEFAULT_HOOK_TIMEOUT,
                    help=f"timeout in seconds for entries added by --sync-hooks (default {DEFAULT_HOOK_TIMEOUT})")
    ap.add_argument("--validate", action="store_true",
                    help="read-only quality check: section fill state, pointer consistency, "
                         "context file line & byte gates, PROJECT_MEMORY.md size gate; exits 1 on any FAIL")
    ap.add_argument("--max-lines", type=int, default=DEFAULT_MAX_LINES,
                    help=f"context file line limit used by --validate (default {DEFAULT_MAX_LINES})")
    ap.add_argument("--max-context-bytes", type=int, default=DEFAULT_MAX_CONTEXT_BYTES,
                    help=f"context file byte limit used by --validate (default {DEFAULT_MAX_CONTEXT_BYTES})")
    ap.add_argument("--max-bytes", type=int, default=None,
                    help="total project memory byte limit used by --validate "
                         f"(default {DEFAULT_MAX_BYTES} single-file, {DEFAULT_MAX_TOPICS_BYTES} topics)")
    args = ap.parse_args()

    root = Path(args.dir).resolve()
    if not root.is_dir():
        print(f"ERROR: not a directory: {root}", file=sys.stderr)
        sys.exit(1)
    if args.validate:
        sys.exit(1 if cmd_validate(root, args.max_bytes, args.max_lines, args.max_context_bytes) else 0)
    if args.sync_hooks is not None:
        sync_actions: list = []
        targets = args.sync_hooks if args.sync_hooks else ["auto"]
        rc = sync_project_hooks(root, targets, args.hook_event, args.hook_timeout, sync_actions)
        if rc != 0:
            sys.exit(rc)
        for a in sync_actions:
            print(f"  - {a}")
        sys.exit(0)

    single_file = single_file_memory(root)
    if args.upgrade_convention and single_file:
        print(f"ERROR: 记忆还是单文件布局，约定没有升级，文件没有改动。\n{LEGACY_LAYOUT_NOTE}", file=sys.stderr)
        sys.exit(2)

    project_name = args.project_name or root.name
    claude = root / "CLAUDE.md"
    agents = root / "AGENTS.md"
    gemini = root / "GEMINI.md"
    actions: list = []
    pre_legacy = detect_legacy_artifacts(root)

    cu = resolve_pointer(claude, agents)
    au = ultimate(agents)
    gu = ultimate(gemini)

    # Legacy symlink: AGENTS.md -> CLAUDE.md or AGENTS.md -> GEMINI.md
    if agents.is_symlink() and au is not None:
        if au == ultimate(claude) and claude.is_file() and not claude.is_symlink():
            agents.unlink()
            au = None
        elif au == ultimate(gemini) and gemini.is_file() and not gemini.is_symlink():
            agents.unlink()
            au = None

    # Deduplicated independent real content files
    sources = {}
    if au is not None:
        sources["agents"] = (agents, au)
    if cu is not None and cu != au:
        sources["claude"] = (claude, cu)
    if gu is not None and gu != au and gu != cu:
        sources["gemini"] = (gemini, gu)

    if len(sources) >= 2:
        choices = "|".join(sources.keys())
        if not args.resolve_conflict:
            listing = "\n".join(f"  {p.name} -> {rp}" for p, rp in sources.values())
            print(
                "CONFLICT: multiple independent context files exist with different content.\n"
                f"{listing}\n"
                f"Refusing to guess. Re-run with --resolve-conflict {choices} to pick whose "
                "content becomes AGENTS.md (others are backed up to *.bak; CLAUDE.md becomes "
                "the one-line @AGENTS.md import; GEMINI.md is removed).",
                file=sys.stderr,
            )
            sys.exit(2)
        if args.resolve_conflict not in sources:
            print(
                f"ERROR: --resolve-conflict {args.resolve_conflict} is not one of the conflicting "
                f"files ({choices}).",
                file=sys.stderr,
            )
            sys.exit(2)
        winner = args.resolve_conflict
        backups = []
        for key, (p, _) in list(sources.items()):
            if key != winner:
                bak = _backup_file(p)
                backups.append(f"{p.name} -> {bak.name}")
        if winner != "agents":
            if agents.is_symlink():
                agents.unlink()
            winner_path = sources[winner][0]
            os.replace(winner_path, agents)
            actions.append(
                f"CONFLICT resolved: backed up {', '.join(backups)}; "
                f"{winner_path.name} content moved to AGENTS.md"
            )
        else:
            actions.append(f"CONFLICT resolved: backed up {', '.join(backups)}")
    elif "claude" in sources:
        if agents.is_symlink():
            agents.unlink()
        if gemini.is_symlink():
            gemini.unlink()
            actions.append("cleaned: removed GEMINI.md symlink")
        os.replace(claude, agents)
        actions.append("migrated: CLAUDE.md content moved to AGENTS.md (AGENTS.md is the source of truth)")
    elif "gemini" in sources:
        if agents.is_symlink():
            agents.unlink()
        os.replace(gemini, agents)
        actions.append(
            "migrated: GEMINI.md content moved to AGENTS.md "
            "(removed GEMINI.md; Antigravity reads AGENTS.md directly)"
        )
    elif "agents" not in sources:
        # Nothing real anywhere (fresh dir, dangling symlinks, or a lone @AGENTS.md pointer).
        if agents.is_symlink():
            agents.unlink()
        agents.write_text(render(TEMPLATE_FILE, project_name), encoding="utf-8")
        actions.append("created AGENTS.md from template")

    if gemini.is_symlink():
        gemini.unlink()
        actions.append("cleaned: removed redundant GEMINI.md symlink (Antigravity reads AGENTS.md directly)")

    truth = ultimate(agents)

    ensure_claude_pointer(root, actions)
    ensure_sections(truth, project_name, actions)
    ensure_convention(truth, actions, args.upgrade_convention, single_file)
    ensure_memory(root, project_name, actions)
    if single_file:
        actions.append(LEGACY_LAYOUT_NOTE)
    if args.upgrade_legacy:
        upgrade_legacy_artifacts(root, actions)

    if (root / "AGENTS.override.md").exists():
        actions.append(
            "WARNING: AGENTS.override.md exists — Codex ignores AGENTS.md in the same directory "
            "while an override file is present"
        )
    post_legacy = detect_legacy_artifacts(root)
    if post_legacy:
        actions.append(format_legacy_summary(root, post_legacy))
        for f in post_legacy:
            tag = "可自动升级" if f.upgradable else "需手动更新"
            actions.append(f"  [{tag}] {_loc(f)}: {f.detail}")
    elif pre_legacy:
        actions.append(f"legacy: 已将全部 {len(pre_legacy)} 项 bootstrap-claude 旧产物升级为 bootstrap-agents")

    print(f"source of truth: {truth.name}")
    for a in actions:
        print(f"  - {a}")


if __name__ == "__main__":
    main()
