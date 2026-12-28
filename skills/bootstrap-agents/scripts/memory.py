#!/usr/bin/env python3
"""Inspect, write, split and compact a project's memory.

Two layouts, recognised from the files themselves:
  topics       PROJECT_MEMORY.md is an index (索引, 上次会话, 下次运行); entries live in
               memory/<slug>.md under 已验证的事实 / 失败尝试. Chosen when PROJECT_MEMORY.md
               has a 「索引」 (Index) section or a memory/*.md sits next to it.
  single-file  everything in PROJECT_MEMORY.md. Still fully supported.

<file> is always PROJECT_MEMORY.md. Subcommands:
  check   <file> [--max-bytes N] [--max-topic-bytes N] [--max-line N]
                 [--base REF | --base-file PATH | --base-dir DIR]
          size gate: total <= max-bytes, no line longer than max-line chars,
          replace-sections (上次会话, 下次运行) hold exactly one dated block; in the topics
          layout also index and each topic <= max-topic-bytes, and 索引 lists memory/*.md
          one to one. Every 〔核对：…〕 anchor must hold.
          Then diffs append-section entries against the baseline (git REF, default HEAD):
          every entry gone from all files and not rewritten needs a line
          "移出：<锚> → <去向>" in 上次会话, and no new entry may cite evidence in a temp
          directory. Exit 1 on any FAIL.
  add     <file> --section S --text T [--date D] [--topic SLUG [--topic-title T --topic-desc D]]
          append-sections (已验证的事实, 失败尝试): append a dated bullet at the end; the topics
          layout needs --topic, plus title and description when the topic is new
          replace-sections (上次会话, 下次运行):   overwrite the section with one dated
          block; newlines in T become indented continuation lines. Rewriting
          上次会话 keeps the 移出 lines that still account for an entry gone since HEAD.
  split   <file> --topic 'SLUG[主题名]=说明:词1|词2' ...
          convert single-file to topics; see `split --help`.
  review  <file>
          list entries worth re-checking; changes nothing.
  compact <file>
          replace-sections: keep only the newest dated block, drop the rest.
          append-sections are never auto-evicted — merge, or promote to docs/ and
          leave a one-line pointer (see references/maintain.md).

ponytail: bytes, not tokens — a byte cap can't be gamed by cramming lines the way
a line cap was; the per-line cap closes the other loophole.
"""
import argparse
import datetime
import difflib
import os
import re
import subprocess
import sys
from pathlib import Path

REPLACE_SECTIONS = ["上次会话", "下次运行", "Last Session", "Next Session"]
LEDGER_SECTIONS = ["上次会话", "Last Session"]
NEXT_SECTIONS = ["下次运行", "Next Session"]
INDEX_SECTIONS = ["索引", "Index"]
FACT_SECTIONS = ["已验证的事实", "Verified Facts"]
FAILURE_SECTIONS = ["失败尝试", "Failed Attempts"]
TOPIC_SECTIONS = FACT_SECTIONS + FAILURE_SECTIONS
TOPIC_DIR = "memory"
GENERAL = "general"
ASSETS = Path(__file__).resolve().parent.parent / "assets"
DECISION_RE = re.compile(r"(?<![等待由让请])用户(?:定(?![义夺位制])|决定)|user decision", re.I)
DECISION_NOTE_RE = re.compile(r"[（(][^（()）]*?(?:用户定|用户决定|user decision)[^（()）]*[）)]", re.I)
DECISION_KEPT = 0.4
DEFAULT_MAX_BYTES = 24000   # ~8k tokens of mixed zh/en; sisyphus was at 150k
# topics layout: a session reads index + general + one or two topics, ~16 KB; reading all 48 KB
# still avoided the trap 3/3 in the experiment (docs/research/2026-12-28-project-memory-study)
DEFAULT_MAX_TOPICS_BYTES = 48000
DEFAULT_MAX_TOPIC_BYTES = 8000
DEFAULT_MAX_LINE = 300      # chars; median line in the worst files was 350+
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
BULLET_RE = re.compile(r"^-\s+")
DATE_RE = re.compile(r"\[(\d{4}-\d{2}-\d{2})\]")
# 36 hand-labelled history pairs at similarity 0.5-0.7: 35 were the same entry rewritten
REWRITE_RATIO = 0.5
REVIEW_FILL = 0.7
# 114 labelled entries: >= 0.30 flagged 17 already in the docs, 0 wrongly
DUP_SHARED = 0.30
MAX_CORPUS_FILE = 600_000
# confirmed promotions shared 7%-42% of keywords with AGENTS.md (rules get reworded); all 304 gone entries: median 0, p95 13%
MIN_SHARED = 0.05
SHRINK_NOTE = 0.7
INSTRUCTION_NAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
RULES_DIRS = (".claude/rules", ".agents/rules")
ANCHOR_BREAK_RE = re.compile(r"[；;]|→|->")
MOVE_RE = re.compile(r"^\s*(?:-\s*)?移出[:：]\s*(.+?)\s*(?:→|->)\s*(.+?)\s*$")
DATE_PREFIX_RE = re.compile(r"^-\s+(?:\[\d{4}-\d\d-\d\d\]\s*)*")
OVER_LIMIT_HINT = ("超限时：先把每次都要照做的规则晋升到 AGENTS.md，再把长条知识搬进 docs/、合并同主题条目、"
                   "作废过期条目；每条消失的条目在「上次会话」里写一行「移出：<条目开头> → <去向>」。")
TOPIC_LIMIT_HINT = "只是某个主题文件超限时，也可以把其中一组条目搬进另一个主题文件，文件之间移动不用写「移出」。"

INDEX_LINE_RE = re.compile(r"^-\s+\[([^\]]+)\]\((?:\./)?memory/([^)/]+)\.md\)\s*(.*)$")
INDEX_DESC_PLACEHOLDER_RE = re.compile(r"_?待填写_?|待补充?|TODO|TBD|<.*>|\{\{.*\}\}|…|\.\.\.", re.I)
SLUG_RE = re.compile(r"\w[\w-]*")
SPLIT_SPEC_RE = re.compile(r"(\w[\w-]*)(?:\[([^\]]+)\])?=([^:]+)(?::(.*))?", re.S)

EPHEMERAL = r"(?:(?:/private)?/tmp|/var/folders|\$TMPDIR|\$\{TMPDIR\})/[^\s`\"'“”，。；、：（）()「」〔〕\[\]<>|]*"
# The cue has to introduce the path within the same clause: a path a program writes to is a fact, not evidence.
EVIDENCE_RE = re.compile(
    r"(?:证据|稿件|来源|样张|记录在|输出在|(?<![可常看意少罕不听偏])见(?!过)|(?<![\w./-])(?:logs?|evidence|see)(?![\w./-]))"
    r"[^。；;\n]{0,40}?(?<![A-Za-z0-9_.])(" + EPHEMERAL + ")", re.I | re.A)
# A 〔 right after a backtick is the syntax being quoted, not an anchor.
ANCHOR_OPEN_RE = re.compile(r"(?<!`)〔核对")
ANCHOR_RE = re.compile(
    r"(?<!`)〔核对[:：]\s*(?P<path>[^〔〕]+?)\s+(?:(?P<has>不含|含)\s*[\"“](?P<text>.+?)[\"”]|(?P<is>不存在|存在))\s*〕")


def read_lines(path: Path):
    return path.read_text(encoding="utf-8").split("\n")


def write_lines(path: Path, lines):
    text = "\n".join(lines)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")


def parse_sections(lines):
    """List of {title, level, hidx, body:[absolute line idx]} for each heading."""
    secs = []
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if m:
            secs.append({"title": m.group(2).strip(), "level": len(m.group(1)),
                         "hidx": i, "body": []})
        elif secs:
            secs[-1]["body"].append(i)
    return secs


DATED_BULLET_RE = re.compile(r"^-\s+\[\d{4}-\d{2}-\d{2}\]")


def section_entries(body_idxs, lines, dated_only=False):
    """Group a section body into entries (each top-level '- ' bullet + its
    continuation lines). With dated_only, only '- [YYYY-MM-DD]' bullets start an
    entry, so a block written as a date line plus sub-bullets counts as one.
    Returns list of line-index lists in file order."""
    entries, cur = [], None
    start = DATED_BULLET_RE if dated_only else BULLET_RE
    for idx in body_idxs:
        if start.match(lines[idx]):
            if cur:
                entries.append(cur)
            cur = [idx]
        elif cur is not None:
            cur.append(idx)
    if cur:
        entries.append(cur)
    return entries


def find_section(secs, title):
    for s in secs:
        if s["level"] == 2 and s["title"] == title:
            return s
    return None


def check_memory(text: str, max_bytes=DEFAULT_MAX_BYTES, max_line=DEFAULT_MAX_LINE):
    """[(ok, message)] for the gates of one file."""
    lines = text.split("\n")
    checks = []
    size = len(text.encode("utf-8"))
    checks.append((size <= max_bytes, f"总大小 {size} B (max {max_bytes})"))
    secs = parse_sections(lines)
    for s in secs:
        if s["level"] != 2:
            continue
        body = "\n".join(lines[i] for i in s["body"])
        checks.append((True, f"  {s['title']}: {len(body.encode('utf-8'))} B"))
        if s["title"] in REPLACE_SECTIONS:
            n = len(section_entries(s["body"], lines, dated_only=True))
            undated = len(section_entries(s["body"], lines)) - n
            if n == 0 and undated > 0:
                checks.append((False, f"  {s['title']}: 0 个带日期块（{undated} 条无日期 bullet），块首须为 - [YYYY-MM-DD]"))
            else:
                checks.append((n <= 1, f"  {s['title']}: {n} 条 (整节改写，须 ≤1)"))
    long = [(i + 1, len(l)) for i, l in enumerate(lines) if len(l) > max_line]
    if long:
        shown = ", ".join(f"L{i}:{n}" for i, n in long[:8]) + (" …" if len(long) > 8 else "")
        checks.append((False, f"{len(long)} 行超过 {max_line} 字符: {shown}"))
    else:
        checks.append((True, f"无超过 {max_line} 字符的行"))
    return checks


def topic_files(path: Path):
    return sorted((path.resolve().parent / TOPIC_DIR).glob("*.md"))


def has_index(text):
    return any(find_section(parse_sections(text.split("\n")), t) for t in INDEX_SECTIONS)


def is_topics_layout(path: Path):
    return has_index(path.read_text(encoding="utf-8")) or bool(topic_files(path))


def union(texts):
    """The files as one text: sections of the same title concatenate, so the entry diff
    sees one set of entries and a move between files is no change."""
    return "\n".join(texts)


def read_memory(path: Path):
    return union(p.read_text(encoding="utf-8") for p in [path, *topic_files(path)])


def index_rows(text):
    """([(title, slug, description)], [malformed line]) from the 索引 section."""
    rows, bad = [], []
    secs = section_bodies(text)
    for title in INDEX_SECTIONS:
        for line in secs.get(title, []):
            m = INDEX_LINE_RE.match(line)
            if m:
                rows.append((m.group(1).strip(), m.group(2), m.group(3).strip(" -—–:：")))
            elif BULLET_RE.match(line):
                bad.append(line)
    return rows, bad


def check_index(text, slugs):
    rows, bad = index_rows(text)
    checks = [(False, f"索引行认不出，须写成 - [主题名](memory/<slug>.md) — 说明：{l}") for l in bad]
    listed = [slug for _, slug, _ in rows]
    for slug in sorted(set(slugs) - set(listed)):
        checks.append((False, f"memory/{slug}.md 没有进「索引」"))
    for slug in sorted(set(listed)):
        if slug not in slugs:
            checks.append((False, f"「索引」指向不存在的文件 memory/{slug}.md"))
        if listed.count(slug) > 1:
            checks.append((False, f"「索引」里 memory/{slug}.md 出现 {listed.count(slug)} 次"))
    for _, slug, desc in rows:
        if not desc or INDEX_DESC_PLACEHOLDER_RE.fullmatch(desc):
            checks.append((False, f"「索引」里 memory/{slug}.md 缺说明：写一句这个文件里有什么"))
    return checks or [(True, f"索引与 {len(rows)} 个主题文件一一对应")]


def check_topics(path: Path, max_bytes, max_topic, max_line):
    index = path.read_text(encoding="utf-8")
    topics = [(p.stem, p.read_text(encoding="utf-8")) for p in topic_files(path)]
    total = sum(len(t.encode("utf-8")) for t in [index, *(t for _, t in topics)])
    checks = [(total <= max_bytes, f"合计 {total} B (max {max_bytes}，索引文件 + {len(topics)} 个主题文件)")]
    checks += [(ok, f"{path.name}: {msg.strip()}") for ok, msg in check_memory(index, max_topic, max_line)]
    checks += check_index(index, [slug for slug, _ in topics])
    allowed = INDEX_SECTIONS + REPLACE_SECTIONS
    if any(section_entries(range(len(b)), b) for t, b in section_bodies(index).items() if t not in allowed):
        checks.append((False, "索引文件里还有条目，搬进主题文件"))
    for slug, text in topics:
        name = f"{TOPIC_DIR}/{slug}.md"
        size = len(text.encode("utf-8"))
        problems = [msg for ok, msg in check_memory(text, max_topic, max_line)[1:] if not ok]
        odd = [t for t in section_bodies(text) if t not in TOPIC_SECTIONS]
        if odd:
            problems.append(f"主题文件只放「已验证的事实」「失败尝试」两节，多出：{'、'.join(odd)}")
        checks.append((size <= max_topic, f"{name}: {size} B (max {max_topic})，{len(append_entries(text))} 条"))
        checks += [(False, f"{name}: {msg.strip()}") for msg in problems]
    return checks


def check_project(path: Path, max_bytes=None, max_topic=DEFAULT_MAX_TOPIC_BYTES, max_line=DEFAULT_MAX_LINE):
    """Everything check verifies without a baseline, in either layout; shared with setup_context.py --validate."""
    if is_topics_layout(path):
        checks = check_topics(path, DEFAULT_MAX_TOPICS_BYTES if max_bytes is None else max_bytes, max_topic, max_line)
    else:
        checks = check_memory(path.read_text(encoding="utf-8"), DEFAULT_MAX_BYTES if max_bytes is None else max_bytes, max_line)
    return checks + check_anchors(read_memory(path), repo_root(path))


def section_bodies(text):
    """{title: [body lines]} of the level-2 sections; a repeated title concatenates."""
    lines = text.split("\n")
    out = {}
    for s in parse_sections(lines):
        if s["level"] == 2:
            out.setdefault(s["title"], []).extend(lines[i] for i in s["body"])
    return out


def append_entries(text):
    entries = []
    for title, body in section_bodies(text).items():
        if title in REPLACE_SECTIONS + INDEX_SECTIONS:
            continue
        for idxs in section_entries(range(len(body)), body):
            head, *rest = (body[i] for i in idxs)
            rest = [l.rstrip() for l in rest if l.strip() and not l.lstrip().startswith("<!--")]
            entries.append("\n".join([head.rstrip()] + rest))
    return entries


def tokens(s):
    s = DATE_PREFIX_RE.sub("", s)
    out = set(re.findall(r"[A-Za-z_][A-Za-z0-9_./:\-]{3,}", s))
    cjk = re.sub(r"[^一-鿿]", "", s)
    out |= {cjk[i:i + 4] for i in range(0, max(0, len(cjk) - 3), 2)}
    return out


def shared(entry, text):
    tk = tokens(entry)
    return len(tk & tokens(text)) / len(tk) if tk else 0.0


def diff_entries(old_text, new_text, ratio=REWRITE_RATIO):
    """(rewritten [(old, new, similarity)], gone [old]) between two versions."""
    old, new = append_entries(old_text), append_entries(new_text)
    new_set, old_set = set(new), set(old)
    added = [e for e in new if e not in old_set]
    rewritten, gone = [], []
    for e in old:
        if e in new_set:
            continue
        best = max(added, key=lambda a: difflib.SequenceMatcher(None, e, a).ratio(), default=None)
        r = difflib.SequenceMatcher(None, e, best).ratio() if best else 0.0
        (rewritten.append((e, best, r)) if r >= ratio else gone.append(e))
    return rewritten, gone


def parse_moves(text):
    """[(anchor, destination)] from 移出 lines in the last-session block."""
    moves = []
    secs = section_bodies(text)
    for title in LEDGER_SECTIONS:
        for line in secs.get(title, []):
            m = MOVE_RE.match(line)
            if m:
                for anchor in re.split(r"[；;]", m.group(1)):
                    if anchor.strip():
                        moves.append((anchor.strip(), m.group(2)))
    return moves


def suggest_anchor(entry, others):
    """Shortest prefix of a separator-free segment that no other entry contains."""
    head = entry.split("\n")[0][2:]
    segments = [s.strip() for s in ANCHOR_BREAK_RE.split(head) if len(s.strip()) >= 8]
    for seg in segments:
        for n in range(min(28, len(seg)), len(seg) + 1, 4):
            if not any(seg[:n] in o for o in others):
                return seg[:n]
    return segments[0] if segments else head


def keep_moves(old_ledger_text, base_text, new_text):
    """移出 lines from a ledger about to be overwritten that still account for an
    entry gone since the baseline: an earlier session removed it and did not commit."""
    _, gone = diff_entries(base_text, new_text)
    kept = []
    for line in old_ledger_text.split("\n"):
        m = MOVE_RE.match(line)
        if m and any(a.strip() and a.strip() in g for a in re.split(r"[；;]", m.group(1)) for g in gone):
            kept.append(line.strip())
    return kept


def classify(dest, entry, new_text, root):
    """(ok, kind, message) for one destination string."""
    if dest.startswith("并入"):
        target = dest[2:].strip(" ：:「」")
        hits = [e for e in append_entries(new_text) if target and target in e]
        if len(hits) != 1:
            return False, "并入", f"并入的目标「{target}」对上 {len(hits)} 条现存条目，须正好 1 条"
        return True, "并入", "并入现存条目"
    if dest.startswith("作废"):
        reason = dest[2:].strip(" ：:（）()")
        if len(reason) < 4:
            return False, "作废", "作废要写原因（至少 4 个字）"
        return True, "作废", reason
    rel = re.split(r"[\s「]", dest, maxsplit=1)[0]
    path = Path(root) / rel
    if not path.is_file():
        return False, "搬出", f"去向文件不存在：{rel}"
    if path.parent.name == TOPIC_DIR and (path.parent.parent / "PROJECT_MEMORY.md").is_file():
        return False, "搬出", f"{rel} 是主题文件，那里没有这条：并进了别的条目就写「并入 <现存条目的开头>」"
    kind = "晋升" if (path.name in INSTRUCTION_NAMES or any(d in rel for d in RULES_DIRS)) else "搬出"
    body = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"「(.+?)」", dest)
    if m and not any(h and m.group(1) in h.group(2) for h in map(HEADING_RE.match, body.split("\n"))):
        return False, kind, f"{rel} 里没有标题含「{m.group(1)}」的小节"
    got = shared(entry, body)
    if got < MIN_SHARED:
        return False, kind, f"{rel} 里找不到这条的关键词（{got:.0%}，须 ≥{MIN_SHARED:.0%}）：先把内容写进去"
    return True, kind, f"{rel}（关键词 {got:.0%}）"


def grams(s):
    """Identifiers plus every CJK trigram: alignment-free, so a clause matches wherever it sits."""
    out = set(re.findall(r"[A-Za-z_][A-Za-z0-9_./:\-]{3,}", s))
    for seg in re.findall(r"[一-鿿]+", s):
        out |= {seg[i:i + 3] for i in range(len(seg) - 2)}
    return out


def decision_core(clause):
    """The clause without its decision marker: what has to survive a rewrite."""
    return DECISION_RE.sub("", DECISION_NOTE_RE.sub("", clause)).strip(" -，,")


def decisions(text):
    """Clauses of 下次运行 that record a user decision; rewriting that section must not drop them.
    A marker standing alone after a full stop, as in 「…再推。（用户定）」, belongs to the clause before it."""
    out = []
    for t in NEXT_SECTIONS:
        for line in section_bodies(text).get(t, []):
            prev = ""
            for c in re.split(r"[。；;]", line):
                if DECISION_RE.search(c):
                    out.append((prev + "。" + c if not decision_core(c) and prev else c).strip(" -"))
                prev = c
    return out


def check_decisions(old_text, new_text, root="."):
    present = set().union(set(), *(grams(l) for l in new_text.split("\n") if not MOVE_RE.match(l)))
    moves = parse_moves(new_text)
    checks = []
    for c in decisions(old_text):
        g = grams(decision_core(c))
        if not g or len(g & present) / len(g) >= DECISION_KEPT:
            continue
        mine = [d for a, d in moves if a in c]
        if not mine:
            checks.append((False, f"用户定下的这条在新版里找不到：{c}\n      还要就写回去；已办完或作废，在「上次会话」写一行：移出：<这条原文的一段> → 作废（原因） | 并入 … | docs/…"))
            continue
        ok, kind, msg = classify(mine[0], c, new_text, root)
        checks.append((ok, f"用户定下的这条{kind}：{msg}"))
    return checks


def check_removed(old_text, new_text, root="."):
    """[(ok, message)] in the same shape check_memory returns."""
    rewritten, gone = diff_entries(old_text, new_text)
    checks = check_decisions(old_text, new_text, root)
    for old, new, r in rewritten:
        if len(new) < SHRINK_NOTE * len(old):
            checks.append((True, f"改写后缩短 {1 - len(new) / len(old):.0%}：{suggest_anchor(old, [])}"))
    if not gone:
        checks.append((True, f"追加节无条目消失（改写 {len(rewritten)} 条）"))
        return checks
    moves = parse_moves(new_text)
    tally = {}
    for e in gone:
        mine = [(a, d) for a, d in moves if a in e and sum(a in g for g in gone) == 1]
        anchor = suggest_anchor(e, [g for g in gone if g is not e])
        if not mine:
            checks.append((False, f"消失的条目没有去向，把下面这行原样复制进「上次会话」，只改箭头右边（左边须是原条目原文的一段，不能改写或加省略号）：\n      移出：{anchor} → <AGENTS.md | docs/… | 并入 <现存条目的开头> | 作废（原因）>"))
            continue
        ok, kind, msg = classify(mine[0][1], e, new_text, root)
        tally[kind] = tally.get(kind, 0) + ok
        checks.append((ok, f"{kind}：{anchor} → {msg}"))
    summary = "、".join(f"{k} {v}" for k, v in tally.items()) or "无"
    checks.append((True, f"消失 {len(gone)} 条，已交代：{summary}"))
    return checks


def check_ephemeral(old_text, new_text):
    """New or rewritten entries must not cite evidence that the next cleanup deletes."""
    old = set(append_entries(old_text))
    checks = []
    for e in append_entries(new_text):
        m = EVIDENCE_RE.search(e) if e not in old else None
        if m:
            checks.append((False, f"证据指向临时目录 {m.group(1)}：搬进仓库后改指针，或删掉指针写明证据未保留：{suggest_anchor(e, [])}"))
    return checks


def anchor_problem(root: Path, m):
    """Why this anchor no longer holds, or None. Only reads files: nothing written in memory is executed."""
    target = root / m["path"].strip("`")
    if not target.resolve().is_relative_to(root.resolve()):
        return "路径在仓库之外"
    if m["is"]:
        return None if target.exists() == (m["is"] == "存在") else ("路径不存在" if m["is"] == "存在" else "路径存在")
    if not target.is_file():
        return "文件不存在"
    found = m["text"] in target.read_text(encoding="utf-8", errors="replace")
    return None if found == (m["has"] == "含") else ("文件里找不到这段文本" if m["has"] == "含" else "文件里有这段文本")


def check_anchors(text, root):
    checks, total = [], 0
    entries = append_entries(text)
    for e in entries:
        opened, anchors = len(ANCHOR_OPEN_RE.findall(e)), list(ANCHOR_RE.finditer(e))
        total += opened
        where = suggest_anchor(e, [x for x in entries if x is not e])
        if len(anchors) < opened:
            checks.append((False, f"核对锚点认不出，须写成 〔核对：<路径> 含|不含 \"<文本>\"〕 或 〔核对：<路径> 存在|不存在〕：{where}"))
        for m in anchors:
            why = anchor_problem(Path(root), m)
            if why:
                checks.append((False, f"核对锚点不成立（{why}）{m.group(0)}\n      对照当前代码改写或作废这条，仍成立就更新锚点：{where}"))
    if total and not checks:
        checks.append((True, f"核对锚点 {total} 个，全部成立"))
    return checks


def git_out(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True)
    except OSError:
        return None
    return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else None


def read_base(path: Path, ref="HEAD"):
    """PROJECT_MEMORY.md and memory/*.md as committed at ref, or None outside Git or when ref has neither."""
    d = path.resolve().parent
    prefix = git_out(d, "rev-parse", "--show-prefix")
    if prefix is None:
        return None
    listed = git_out(d, "ls-tree", "-z", "--name-only", ref, "--", path.name, f"{TOPIC_DIR}/") or ""
    names = [n for n in listed.split("\0") if n == path.name or n.endswith(".md")]
    texts = [git_out(d, "show", f"{ref}:{prefix.rstrip()}{n}") for n in names]
    return union(texts) if texts else None


def bad_ref(path: Path, ref):
    """True inside a Git repository where ref names no commit: a typo must not skip the gate."""
    d = path.resolve().parent
    return git_out(d, "rev-parse", "--show-prefix") is not None and \
        git_out(d, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is None


def repo_root(path: Path):
    d = path.resolve().parent
    top = git_out(d, "rev-parse", "--show-toplevel")
    return Path(top.rstrip("\n")) if top else d


def print_checks(name, checks):
    fails = sum(1 for ok, _ in checks if not ok)
    print(f"check: {name}")
    for ok, msg in checks:
        print(f"  {'PASS' if ok else 'FAIL'} {msg}")
    print(f"result: {fails} FAIL" if fails else "result: all PASS")
    return fails


def print_hints(path: Path):
    print(OVER_LIMIT_HINT + (TOPIC_LIMIT_HINT if is_topics_layout(path) else ""), file=sys.stderr)


def cmd_check(args):
    path = Path(args.file)
    checks = check_project(path, args.max_bytes, args.max_topic_bytes, args.max_line)
    if args.base_file is not None:
        base = Path(args.base_file).read_text(encoding="utf-8")
    elif args.base_dir is not None:
        base = read_memory(Path(args.base_dir) / "PROJECT_MEMORY.md")
    else:
        base = read_base(path, args.base)
    if base is None and args.base != "HEAD" and bad_ref(path, args.base):
        checks.append((False, f"--base {args.base} 不是这个仓库里的提交"))
    elif base is None:
        checks.append((True, "无基线，跳过条目去向检查"))
    else:
        text = read_memory(path)
        checks += check_removed(base, text, repo_root(path)) + check_ephemeral(base, text)
    fails = print_checks(path.name, checks)
    if fails:
        print_hints(path)
    sys.exit(1 if fails else 0)


def entry_date(entry, lines):
    m = DATE_RE.search(lines[entry[0]])
    return m.group(1) if m else ""


def cmd_compact(args):
    path = Path(args.file)
    lines = read_lines(path)
    if lines and lines[-1] == "":
        lines.pop()
    removed = 0
    for title in REPLACE_SECTIONS:
        sec = find_section(parse_sections(lines), title)
        if not sec:
            continue
        ents = section_entries(sec["body"], lines, dated_only=True)
        if len(ents) <= 1:
            continue
        # newest by date; ties resolve to the later entry in file order
        keep = max(range(len(ents)), key=lambda k: (entry_date(ents[k], lines), k))
        kept_date = entry_date(ents[keep], lines)
        drop = [i for k, e in enumerate(ents) if k != keep for i in e]
        for i in sorted(drop, reverse=True):
            del lines[i]
        removed += len(ents) - 1
        print(f"{title}: kept {kept_date} block, dropped {len(ents) - 1}")
    write_lines(path, lines)
    if not removed:
        print(f"{path.name}: replace-sections already single-block, nothing to do")
    if print_checks(path.name, check_project(path)):
        print_hints(path)
        sys.exit(1)


def die(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def level2_blocks(text):
    """(lines before the first level-2 heading, [(title, [lines below it])])."""
    head, blocks = [], []
    for line in text.rstrip("\n").split("\n"):
        m = HEADING_RE.match(line)
        if m and len(m.group(1)) == 2:
            blocks.append((m.group(2).strip(), []))
        else:
            (blocks[-1][1] if blocks else head).append(line)
    return head, blocks


def topic_template(title):
    return (ASSETS / "MEMORY_TOPIC.template.md").read_text(encoding="utf-8").replace("{{TOPIC_TITLE}}", title)


def index_row(title, slug, desc):
    return f"- [{title}]({TOPIC_DIR}/{slug}.md) — {desc}"


def append_to_section(lines, sec, new):
    """Insert lines at the end of a section, before its trailing blank lines."""
    at = (sec["body"][-1] + 1) if sec["body"] else (sec["hidx"] + 1)
    while at - 1 > sec["hidx"] and lines[at - 1].strip() == "":
        at -= 1
    if not BULLET_RE.match(lines[at - 1]) and not lines[at - 1].startswith(" "):
        new = ["", *new]
    lines[at:at] = new


def topic_for_add(path: Path, args):
    """The topic file `add` writes to, created and indexed first when it is new."""
    index = path.read_text(encoding="utf-8")
    rows = {slug: (title, desc) for title, slug, desc in index_rows(index)[0]}
    known = "\n".join(f"  {slug} — {title}：{desc}" for slug, (title, desc) in rows.items()) or "  （还没有主题）"
    if not args.topic:
        die(f"分主题布局下往「{args.section}」加条目要带 --topic <slug>。现有主题：\n{known}")
    if not SLUG_RE.fullmatch(args.topic):
        die(f"--topic {args.topic} 只能用字母、数字、下划线和连字符")
    topic = path.resolve().parent / TOPIC_DIR / f"{args.topic}.md"
    if topic.is_file():
        return topic
    title = args.topic_title or rows.get(args.topic, ("", ""))[0]
    if not title or (args.topic not in rows and not args.topic_desc):
        die(f"主题 {args.topic} 还不存在，新建要同时带 --topic-title 和 --topic-desc。现有主题：\n{known}")
    if args.topic not in rows:
        lines = index.rstrip("\n").split("\n")
        sec = next((s for t in INDEX_SECTIONS if (s := find_section(parse_sections(lines), t))), None)
        if sec is None:
            die(f"{path.name} 里没有「索引」一节")
        append_to_section(lines, sec, [index_row(title, args.topic, args.topic_desc)])
        write_lines(path, lines)
    topic.parent.mkdir(exist_ok=True)
    topic.write_text(topic_template(title), encoding="utf-8")
    print(f"created {TOPIC_DIR}/{args.topic}.md")
    return topic


def parse_topic_spec(spec):
    m = SPLIT_SPEC_RE.fullmatch(spec)
    if not m or not m.group(3).strip():
        die(f"--topic 写法不对：{spec}\n  须为 'slug=说明'、'slug=说明:词1|词2' 或 'slug[主题名]=说明:词1|词2'")
    slug, title, desc, words = m.groups()
    return {"slug": slug, "title": title or slug, "desc": desc.strip(),
            "words": [w.strip().casefold() for w in (words or "").split("|") if w.strip()]}


def pick_topic(entry, topics):
    text = entry.casefold()
    for t in topics:
        # general is the fallback, so its own name in an entry says nothing about the subject
        if any(w in text for w in t["words"] + ([] if t["slug"] == GENERAL else [t["slug"].casefold()])):
            return t["slug"]
    return GENERAL


# header lines of the single-file template, replaced by those of the index template
STOCK_HEAD = ("> 跨会话的持久信息", "> 门槛：")


def cmd_split(args):
    path = Path(args.file)
    if is_topics_layout(path):
        die(f"{path.name} 已是分主题布局（有「索引」一节，或旁边有 {TOPIC_DIR}/*.md）")
    topics = [parse_topic_spec(s) for s in args.topic]
    slugs = [t["slug"] for t in topics]
    if len(set(slugs)) < len(slugs):
        die("--topic 里有重复的 slug")
    if GENERAL not in slugs:
        topics.insert(0, {"slug": GENERAL, "title": "通用", "desc": "跨主题的决定与环境事实，每次会话都读", "words": []})

    old = path.read_text(encoding="utf-8")
    head, blocks = level2_blocks(old)
    title = next((l for l in head if l.startswith("# ")), f"# 项目记忆 — {path.resolve().parent.name}")
    placed = {t["slug"]: {FACT_SECTIONS[0]: [], FAILURE_SECTIONS[0]: []} for t in topics}
    fell_through, notes = [], [l for l in head if l.strip() and l != title and not l.startswith(STOCK_HEAD)]
    for name, body in blocks:
        if name in REPLACE_SECTIONS:
            continue
        failure = any(f.lower() in name.lower() for f in FAILURE_SECTIONS)
        entries = section_entries(range(len(body)), body)
        used = set()
        for idxs in entries:
            # a sub-heading ends the entry above it
            stop = next((k for k, i in enumerate(idxs) if HEADING_RE.match(body[i])), len(idxs))
            used.update(idxs[:stop])
            raw = [body[i].rstrip() for i in idxs[:stop] if body[i].strip() and not re.fullmatch(r"\s*<!--.*-->\s*", body[i])]
            slug = pick_topic("\n".join(raw), topics)
            placed[slug][(FAILURE_SECTIONS if failure else FACT_SECTIONS)[0]] += raw
            if slug == GENERAL:
                fell_through.append(raw[0])
        if name not in TOPIC_SECTIONS:
            notes.append(f"## {name}（条目已归入「{(FAILURE_SECTIONS if failure else FACT_SECTIONS)[0]}」）")
        notes += [l for i, l in enumerate(body) if i not in used and l.strip() and not l.strip().startswith("<!--")]

    files = {}
    for t in topics:
        lines = topic_template(t["title"]).rstrip("\n").split("\n")
        for name, raw in placed[t["slug"]].items():
            if raw:
                append_to_section(lines, find_section(parse_sections(lines), name), raw)
        files[t["slug"]] = "\n".join(lines) + "\n"

    tpl_head, tpl_blocks = level2_blocks((ASSETS / "PROJECT_MEMORY.template.md").read_text(encoding="utf-8"))
    out = [title, *tpl_head[1:]]
    kept = {("上次会话" if n in LEDGER_SECTIONS else "下次运行"): (n, b) for n, b in blocks if n in REPLACE_SECTIONS}
    for name, body in tpl_blocks:
        if name in INDEX_SECTIONS:
            hints = [l for l in body if l.strip().startswith("<!--")]
            body = ["", *hints, "", *(index_row(t["title"], t["slug"], t["desc"]) for t in topics), ""]
        name, body = kept.get(name, (name, body))
        out += [f"## {name}", *body]
        if out[-1].strip():
            out.append("")
    index = "\n".join(out).rstrip("\n") + "\n"

    before, after = append_entries(old), append_entries(union([index, *files.values()]))
    if set(before) - set(after):
        die("转换会丢条目，没有写入：" + "；".join(e[:40] for e in set(before) - set(after)))
    folder = path.resolve().parent / TOPIC_DIR
    folder.mkdir(exist_ok=True)
    for slug, text in files.items():
        (folder / f"{slug}.md").write_text(text, encoding="utf-8")
    path.write_text(index, encoding="utf-8")

    print(f"split: {path.name} → 索引 + {len(files)} 个主题文件，共 {len(after)} 条")
    for slug, text in files.items():
        size = len(text.encode("utf-8"))
        over = f"，超过上限 {DEFAULT_MAX_TOPIC_BYTES} B，需要再分" if size > DEFAULT_MAX_TOPIC_BYTES else ""
        print(f"  {TOPIC_DIR}/{slug}.md: {len(append_entries(text))} 条，{size} B{over}")
    if fell_through:
        print(f"落进 {GENERAL} 的 {len(fell_through)} 条，逐条看是否属于某个主题，直接在文件之间移动即可：")
        for l in fell_through:
            print(f"  {l[:60]}")
    if notes:
        print("这些行不是条目，没有带进新文件，还需要的手工补回：")
        for l in notes:
            print(f"  {l}")


def repo_tokens(root: Path, skip):
    """{tracked file: keywords} for text files, leaving out memory files themselves."""
    out = {}
    for name in (git_out(root, "ls-files", "-z") or "").split("\0"):
        p = root / name
        if not name or "/vendor/" in f"/{name}" or p.name == "PROJECT_MEMORY.md" or p.resolve() in skip:
            continue
        if not p.is_file() or p.stat().st_size > MAX_CORPUS_FILE:
            continue
        raw = p.read_bytes()
        if b"\0" not in raw[:8000]:
            out[name] = tokens(raw.decode("utf-8", errors="replace"))
    return out


def lost_evidence(entry):
    """Temp paths cited as evidence that no longer exist."""
    lost = []
    for m in EVIDENCE_RE.finditer(entry):
        cited = os.path.expandvars(m.group(1))
        # prose may follow the path without a space: 「/tmp/run1里的样张」
        ascii_part = re.match(r"[\x21-\x7e]+", cited).group(0).rstrip(".,")
        bare = ascii_part.rstrip("/") in ("/tmp", "/private/tmp", "/var/folders")
        if not (Path(cited).exists() or (not bare and Path(ascii_part).exists())):
            lost.append(m.group(1))
    return lost


def cmd_review(args):
    path = Path(args.file)
    root = repo_root(path)
    topics = topic_files(path)
    split = is_topics_layout(path)
    limit = DEFAULT_MAX_TOPIC_BYTES if split else DEFAULT_MAX_BYTES
    print(f"review: {path.name}（只列候选，不改文件）")
    for p in [path, *topics]:
        size = len(p.read_bytes())
        name = f"{TOPIC_DIR}/{p.name}" if p in topics else p.name
        print(f"  {name}: {size} B，占上限 {size / limit:.0%}{'，该整理了' if size > REVIEW_FILL * limit else ''}")
    corpus = repo_tokens(root, {p.resolve() for p in topics})
    if not corpus:
        print("  没有可比对的已跟踪文件，跳过「文档里已有」")
    entries = append_entries(read_memory(path))
    found = 0
    for e in entries:
        reasons = [f"证据丢失：{p} 已不存在" for p in lost_evidence(e)]
        tk = tokens(e)
        score, name = max(((len(tk & t) / len(tk), f) for f, t in corpus.items()), default=(0, "")) if tk else (0, "")
        if score >= DUP_SHARED:
            reasons.append(f"文档里已有：{name} 含这条 {score:.0%} 的关键词")
        if reasons:
            found += 1
            print(f"{found}. {suggest_anchor(e, [x for x in entries if x is not e])}")
            for r in reasons:
                print(f"   - {r}")
    print(f"候选 {found}/{len(entries)} 条。其余 {len(entries) - found} 条要对照当前代码和文档逐条判断：措辞和日期测不出过期。")
    print("处理办法见 references/maintain.md「定期整理」。")


def cmd_add(args):
    path = Path(args.file)
    if args.section not in REPLACE_SECTIONS and "\n" in args.text:
        die("append-sections take one line per entry (≤2 行时用一条长句，不用换行)")
    if is_topics_layout(path):
        if args.section in TOPIC_SECTIONS:
            path = topic_for_add(path, args)
        elif args.topic:
            die(f"「{args.section}」写在 {path.name}，不带 --topic")
    elif args.topic:
        die(f"{path.name} 是单文件布局，没有主题；迁移见 references/maintain.md「迁移到分主题布局」")
    lines = read_lines(path)
    if lines and lines[-1] == "":
        lines.pop()
    secs = parse_sections(lines)
    sec = find_section(secs, args.section)
    if sec is None:
        print(f"ERROR: section '## {args.section}' not found in {path.name}", file=sys.stderr)
        sys.exit(1)
    date = args.date or datetime.date.today().isoformat()
    first, *rest = args.text.split("\n")
    block = [f"- [{date}] {first}"] + [("  " + r if r.strip() else "") for r in rest]
    if args.section in REPLACE_SECTIONS:
        kept = []
        base = read_base(path) if args.section in LEDGER_SECTIONS else None
        if base is not None:
            written = {l.strip() for l in args.text.split("\n")}
            old_ledger = "\n".join(lines[i] for i in sec["body"])
            kept = [l for l in keep_moves(old_ledger, base, read_memory(path)) if l not in written]
            block += ["  " + l for l in kept]
        # keep the HTML-comment hint, drop every previous entry
        keep = [i for i in sec["body"] if lines[i].strip().startswith("<!--")]
        for i in sorted(set(sec["body"]) - set(keep), reverse=True):
            del lines[i]
        sec = find_section(parse_sections(lines), args.section)  # indices shifted
        insert_at = (sec["body"][-1] + 1) if sec["body"] else (sec["hidx"] + 1)
        lines[insert_at:insert_at] = block
        after = insert_at + len(block)
        if after < len(lines) and lines[after].startswith("#"):
            lines.insert(after, "")
        write_lines(path, lines)
        print(f"replaced ## {args.section}: {block[0]}")
        if kept:
            print(f"kept {len(kept)} 条移出声明")
        return
    insert_at = (sec["body"][-1] + 1) if sec["body"] else (sec["hidx"] + 1)
    while insert_at - 1 > sec["hidx"] and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    lines.insert(insert_at, block[0])
    write_lines(path, lines)
    print(f"added to ## {args.section}: {block[0]}")


SPLIT_HELP = """Convert a single-file PROJECT_MEMORY.md into an index plus memory/<slug>.md.

SPEC, single-quoted so the shell leaves [ ] and | alone:
  'export=导出格式与下游约束'
  'export=导出格式与下游约束:csv|Excel|导出'
  'export[导出]=导出格式与下游约束:csv|Excel|导出'
[主题名] is the title shown in the index, the slug by default. The first ASCII colon ends the
description; use a full-width ： inside it.

Each entry goes to the first topic, in the order given, whose slug or keyword occurs in it
(ignoring case); the rest go to memory/general.md. Pass 'general=…' to word its description."""


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check")
    p_check.add_argument("file")
    p_check.add_argument("--max-bytes", type=int, default=None,
                         help=f"total bytes; default {DEFAULT_MAX_BYTES} single-file, {DEFAULT_MAX_TOPICS_BYTES} topics")
    p_check.add_argument("--max-topic-bytes", type=int, default=DEFAULT_MAX_TOPIC_BYTES,
                         help=f"topics layout: limit for the index and for each topic (default {DEFAULT_MAX_TOPIC_BYTES})")
    p_check.add_argument("--max-line", type=int, default=DEFAULT_MAX_LINE)
    baseline = p_check.add_mutually_exclusive_group()
    baseline.add_argument("--base", default="HEAD")
    baseline.add_argument("--base-file", default=None, help="baseline is this one file")
    baseline.add_argument("--base-dir", default=None, help="baseline is PROJECT_MEMORY.md and memory/*.md in this directory")
    p_check.set_defaults(func=cmd_check)

    p_compact = sub.add_parser("compact")
    p_compact.add_argument("file")
    p_compact.set_defaults(func=cmd_compact)

    p_add = sub.add_parser("add")
    p_add.add_argument("file")
    p_add.add_argument("--section", required=True)
    p_add.add_argument("--text", required=True)
    p_add.add_argument("--date", default=None)
    p_add.add_argument("--topic", default=None, help="topics layout: slug of the topic an entry goes to")
    p_add.add_argument("--topic-title", default=None, help="needed when the topic is new")
    p_add.add_argument("--topic-desc", default=None, help="needed when the topic is new: one line on what the file holds")
    p_add.set_defaults(func=cmd_add)

    p_review = sub.add_parser("review")
    p_review.add_argument("file")
    p_review.set_defaults(func=cmd_review)

    p_split = sub.add_parser("split", formatter_class=argparse.RawDescriptionHelpFormatter, description=SPLIT_HELP)
    p_split.add_argument("file")
    p_split.add_argument("--topic", action="append", required=True, metavar="SPEC")
    p_split.set_defaults(func=cmd_split)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
