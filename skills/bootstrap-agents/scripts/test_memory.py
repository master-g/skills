#!/usr/bin/env python3
"""Smallest check that fails if memory.py's gate or replace logic breaks. Run: python3 test_memory.py"""
import argparse
import contextlib
import io
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import memory as m

BASE = """# 项目记忆 — t

## 已验证的事实

- [2026-01-01] 事实 A

## 失败尝试

## 上次会话

<!-- hint -->
- [2026-08-06] 旧块
- [2026-09-03] 新块（不在末尾）
- [2026-08-19] 更旧块

## 下次运行

- [2026-01-01] 下一步
"""


def fails(checks):
    return [msg for ok, msg in checks if not ok]


# check: replace-section with 3 entries fails; fixed file passes
assert any("上次会话: 3 条" in f for f in fails(m.check_memory(BASE)))
assert any("总大小" in f for f in fails(m.check_memory("x" * 30000)))
assert any("超过 300 字符" in f for f in fails(m.check_memory("## a\n" + "y" * 301)))
assert not fails(m.check_memory("## 上次会话\n- [2026-01-01] ok\n"))
assert any("0 个带日期块" in f for f in fails(m.check_memory("## 上次会话\n- undated a\n- undated b\n")))

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "PROJECT_MEMORY.md"
    f.write_text(BASE, encoding="utf-8")
    # compact keeps newest by date even when it is not last in file; append sections untouched
    m.cmd_compact(argparse.Namespace(file=str(f)))
    t = f.read_text(encoding="utf-8")
    assert "新块" in t and "旧块" not in t and "更旧块" not in t and "事实 A" in t, t
    assert not fails(m.check_memory(t))
    # add to replace-section: multi-line text becomes one block with indented continuation
    m.cmd_add(argparse.Namespace(topic=None, file=str(f), section="上次会话", text="第一行\n第二行", date="2026-09-13"))
    t = f.read_text(encoding="utf-8")
    assert "- [2026-09-13] 第一行\n  第二行\n" in t and "新块" not in t and "<!-- hint -->" in t, t
    assert not fails(m.check_memory(t))
    # add to append-section keeps existing entries, rejects multi-line
    m.cmd_add(argparse.Namespace(topic=None, file=str(f), section="失败尝试", text="试过 X，因 Y 放弃", date="2026-09-13"))
    t = f.read_text(encoding="utf-8")
    assert "事实 A" in t and "- [2026-09-13] 试过 X" in t
    try:
        m.cmd_add(argparse.Namespace(topic=None, file=str(f), section="失败尝试", text="a\nb", date=None))
        raise AssertionError("multi-line append accepted")
    except SystemExit:
        pass

OLD = """# 项目记忆 — t

## 已验证的事实

- [2026-01-01] 部署前必须先跑 `make smoke`，否则回滚脚本读不到版本号
- [2026-01-02] 换到 esbuild（webpack 在 CI runner 上 OOM，见 docs/adr/0007）
- [2026-01-03] staging 的缓存键带租户前缀 `t:<id>:`，和生产不同
- [2026-01-03] 生产 Redis 是 7.0，staging 落后一个大版本，Lua 脚本的行为有差异

## 失败尝试

- [2026-01-04] 试过把 lockfile 放进 Docker 层缓存，CI 的 runner 不保留层，放弃

## 上次会话

- [2026-01-05] main；make test 通过

## 下次运行

- [2026-01-05] 无
"""


def drop(text, needle):
    return "\n".join(l for l in text.split("\n") if needle not in l)


def ledger(text, *lines):
    return text.replace("main；make test 通过", "main；make test 通过\n" + "\n".join("  " + l for l in lines))


def git(d, *a):
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True)


def check_exit(f, base="HEAD"):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            m.cmd_check(
                argparse.Namespace(
                    file=str(f),
                    max_bytes=None,
                    max_topic_bytes=m.DEFAULT_MAX_TOPIC_BYTES,
                    max_line=m.DEFAULT_MAX_LINE,
                    base=base,
                    base_file=None,
                    base_dir=None,
                )
            )
    except SystemExit as e:
        return e.code, out.getvalue()


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    (root / "AGENTS.md").write_text("## 工作流与陷阱\n\n- 部署前先跑 `make smoke`：回滚脚本靠它写出的版本号\n", encoding="utf-8")
    (root / ".agents" / "rules").mkdir(parents=True)
    (root / ".agents" / "rules" / "deploy.md").write_text(
        "---\ntrigger: always_on\n---\n\n# Deploy\n\n- 部署前先跑 `make smoke`：回滚脚本靠它写出的版本号\n",
        encoding="utf-8",
    )
    (root / "GEMINI.md").write_text("## 工作流\n\n- 部署前先跑 `make smoke`：回滚脚本靠它写出的版本号\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "staging.md").write_text("# staging\n\n无关内容\n", encoding="utf-8")

    assert not fails(m.check_removed(OLD, OLD, root)), "unchanged file passes"

    rewritten = OLD.replace("见 docs/adr/0007）", "见 docs/adr/0007）；vite 也试过，同样 OOM")
    assert not fails(m.check_removed(OLD, rewritten, root)), "same-topic rewrite needs no ledger line"

    gone = drop(OLD, "make smoke")
    f = fails(m.check_removed(OLD, gone, root))
    assert len(f) == 1 and "移出：[2026-01-01] 部署前必须先跑" in f[0], f

    ok = ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → AGENTS.md「工作流与陷阱」")
    checks = m.check_removed(OLD, ok, root)
    assert not fails(checks) and any("晋升" in msg for _, msg in checks), checks

    # Antigravity .agents/rules/ and GEMINI.md also count as promotion destinations
    ag_ok = ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → .agents/rules/deploy.md")
    checks = m.check_removed(OLD, ag_ok, root)
    assert not fails(checks) and any("晋升" in msg for _, msg in checks), checks

    gm_ok = ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → GEMINI.md")
    checks = m.check_removed(OLD, gm_ok, root)
    assert not fails(checks) and any("晋升" in msg for _, msg in checks), checks

    assert "没有标题含" in fails(m.check_removed(OLD, ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → AGENTS.md「代码风格」"), root))[0]
    assert "不存在" in fails(m.check_removed(OLD, ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → docs/nope.md"), root))[0]
    assert "找不到这条的关键词" in fails(m.check_removed(OLD, ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → docs/staging.md"), root))[0]
    assert "作废要写原因" in fails(m.check_removed(OLD, ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → 作废"), root))[0]
    assert not fails(m.check_removed(OLD, ledger(gone, "移出：[2026-01-01] 部署前必须先跑 → 作废（部署改走平台，smoke 已并入流水线）"), root))

    merged = drop(OLD, "生产 Redis").replace("和生产不同", "和生产不同；Redis 也落后一个大版本")
    assert fails(m.check_removed(OLD, merged, root)), "a merge below the rewrite ratio must be declared"
    assert not fails(m.check_removed(OLD, ledger(merged, "移出：生产 Redis 是 7.0 → 并入 staging 的缓存键带租户前缀"), root))
    assert "须正好 1 条" in fails(m.check_removed(OLD, ledger(merged, "移出：生产 Redis 是 7.0 → 并入 [2026-01-0"), root))[0]

    ambiguous = ledger(drop(drop(OLD, "生产 Redis"), "缓存键"), "移出：[2026-01-03] → 作废（staging 环境已下线）")
    assert len(fails(m.check_removed(OLD, ambiguous, root))) == 2, "an anchor matching two gone entries accounts for neither"

    grouped = ledger(drop(drop(OLD, "生产 Redis"), "缓存键"), "移出：生产 Redis 是 7.0；staging 的缓存键 → 作废（staging 环境已下线）")
    assert not fails(m.check_removed(OLD, grouped, root)), "one line may carry several anchors"

    stale = ledger(OLD, "移出：早就不在的条目 → 作废（上一次会话留下的行）")
    assert not fails(m.check_removed(OLD, stale, root)), "a ledger line that matches nothing is ignored"

    tricky = OLD.replace("- [2026-01-04] 试过把 lockfile", "- [2026-01-04] 缓存；试过把 lockfile 放进层缓存 -> 失败；另试过把 lockfile")
    hint = fails(m.check_removed(tricky, drop(tricky, "lockfile"), root))[0]
    anchor = hint.split("移出：")[1].split(" → ")[0]
    assert not m.ANCHOR_BREAK_RE.search(anchor), anchor
    pasted = ledger(drop(tricky, "lockfile"), f"移出：{anchor} → 作废（CI 换了带层缓存的 runner）")
    assert not fails(m.check_removed(tricky, pasted, root)), "the suggested line parses back to the same entry"

    uncommitted = ledger(
        gone,
        "移出：[2026-01-01] 部署前必须先跑 → AGENTS.md「工作流与陷阱」",
        "移出：早就不在的条目 → 作废（更早的会话）",
    )
    last = "\n".join(m.section_bodies(uncommitted)["上次会话"])
    assert m.keep_moves(last, OLD, uncommitted) == [
        "移出：[2026-01-01] 部署前必须先跑 → AGENTS.md「工作流与陷阱」"
    ], "only lines for entries still gone survive a rewrite"

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "PROJECT_MEMORY.md"
    f.write_text(OLD, encoding="utf-8")
    code, out = check_exit(f)
    assert code == 0 and "无基线，跳过条目去向检查" in out, out

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "PROJECT_MEMORY.md"
    f.write_text(OLD, encoding="utf-8")
    git(d, "init", "-q")
    git(d, "add", "-A")
    git(d, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "baseline")
    f.write_text(drop(OLD, "make smoke"), encoding="utf-8")
    code, out = check_exit(f)
    assert code == 1 and "消失的条目没有去向" in out, out
    move = "移出：[2026-01-01] 部署前必须先跑 → 作废（部署改走平台，smoke 已并入流水线）"
    f.write_text(ledger(drop(OLD, "make smoke"), move), encoding="utf-8")
    assert check_exit(f)[0] == 0, "a declared removal passes against HEAD"
    m.cmd_add(argparse.Namespace(topic=None, file=str(f), section="上次会话", text="main；第二次会话", date="2026-01-06"))
    t = f.read_text(encoding="utf-8")
    assert "- [2026-01-06] main；第二次会话\n  " + move in t, "rewriting 上次会话 keeps an uncommitted 移出 line"
    assert check_exit(f)[0] == 0, "the kept line still accounts for the entry"
    m.cmd_add(argparse.Namespace(topic=None, file=str(f), section="上次会话", text="main；第三次会话\n" + move, date="2026-01-07"))
    assert f.read_text(encoding="utf-8").count(move) == 1, "a 移出 line already in the new text is not repeated"
    code, out = check_exit(f, base="no-such-ref")
    assert code == 1 and "不是这个仓库里的提交" in out, "a mistyped --base fails instead of skipping the gate"

# check: a user decision in 下次运行 survives the rewrite or is declared
DECIDED = OLD.replace(
    "## 下次运行\n\n- [2026-01-05] 无",
    "## 下次运行\n\n- [2026-01-05] 发版前先跑灰度。wakahelper 的本地提交 `4c1cabef` 等 07 推了 AB 再推（用户定）。",
)
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    assert not fails(m.check_removed(DECIDED, DECIDED, root)), "an unchanged decision passes"
    kept = DECIDED.replace("发版前先跑灰度。", "灰度已跑完。").replace(
        "等 07 推了 AB 再推（用户定）", "要等 07 推了 AB 分支再推（用户定，2026-01-05）"
    )
    assert not fails(m.check_removed(DECIDED, kept, root)), "a reworded decision passes"
    lost = DECIDED.replace("wakahelper 的本地提交 `4c1cabef` 等 07 推了 AB 再推（用户定）。", "")
    f = fails(m.check_removed(DECIDED, lost, root))
    assert len(f) == 1 and "用户定下的" in f[0] and "4c1cabef" in f[0], f
    assert not fails(
        m.check_removed(DECIDED, ledger(lost, "移出：wakahelper 的本地提交 → 作废（4c1cabef 已推送）"), root)
    ), "a declared removal passes"
    assert fails(
        m.check_removed(DECIDED, ledger(lost, "移出：wakahelper 的本地提交 → 作废"), root)
    ), "the declaration still needs a reason"
    bare = DECIDED.replace(
        "wakahelper 的本地提交 `4c1cabef` 等 07 推了 AB 再推（用户定）。",
        "CR 25 晚一秒回旧 SDK 用户定不修，不回写 CR 表。",
    )
    f = fails(m.check_removed(bare, bare.replace("CR 25 晚一秒回旧 SDK 用户定不修，不回写 CR 表。", ""), root))
    assert len(f) == 1 and "CR 25" in f[0], f
    alone = DECIDED.replace("再推（用户定）。", "再推。（用户定）")
    f = fails(m.check_removed(alone, alone.replace("wakahelper 的本地提交 `4c1cabef` 等 07 推了 AB 再推。（用户定）", ""), root))
    assert len(f) == 1 and "4c1cabef" in f[0], f
    defined = DECIDED.replace("（用户定）", "，按用户定义的格式")
    assert not fails(m.check_removed(defined, drop(defined, "4c1cabef"), root)), "用户定义 is not a decision"
    pending = DECIDED.replace("（用户定）", "，等用户定")
    assert not fails(m.check_removed(pending, drop(pending, "4c1cabef"), root)), "a decision still waiting on the user is not one"

# ---- topics layout, exercised through the command line
SCRIPT = Path(__file__).resolve().parent / "memory.py"
MOVE_SMOKE = "移出：[2026-01-01] 部署前必须先跑 → 作废（部署改走平台，smoke 已并入流水线）"


def cli(*args):
    r = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def commit(d):
    git(d, "add", "-A")
    git(d, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "c")


def edit(f, old, new):
    t = f.read_text(encoding="utf-8")
    assert old in t, (old, t)
    f.write_text(t.replace(old, new), encoding="utf-8")


def entries_in(d):
    return sorted(m.append_entries(m.read_memory(d / "PROJECT_MEMORY.md")))


@contextlib.contextmanager
def split_repo():
    """OLD committed as a single file, then split into deploy / build / general and committed again."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        f = d / "PROJECT_MEMORY.md"
        f.write_text(OLD, encoding="utf-8")
        git(d, "init", "-q")
        commit(d)
        code, out = cli("split", f, "--topic", "deploy[部署]=部署与回滚:make smoke|staging", "--topic", "build=打包与镜像:ESBUILD|Docker")
        assert code == 0, out
        yield d, f, out


# split: same entries, sections kept, first matching topic wins, the rest reported as general
with split_repo() as (d, f, out):
    assert entries_in(d) == sorted(m.append_entries(OLD))
    index = f.read_text(encoding="utf-8")
    assert index.startswith("# 项目记忆 — t\n") and "- [2026-01-05] main；make test 通过" in index, index
    assert "- [部署](memory/deploy.md) — 部署与回滚" in index and "- [build](memory/build.md) — 打包与镜像" in index, index
    build = m.section_bodies((d / "memory" / "build.md").read_text(encoding="utf-8"))
    assert any("esbuild" in l for l in build["已验证的事实"]) and any("lockfile" in l for l in build["失败尝试"]), build
    # 「生产 Redis …staging 落后」 matches deploy; nothing is left for general
    assert "memory/deploy.md: 3 条" in out and "memory/general.md: 0 条" in out and "落进" not in out, out
    assert cli("check", f)[0] == 0, "against the committed single file nothing is gone"
    (d / "old.md").write_text(OLD, encoding="utf-8")
    assert cli("check", f, "--base-file", d / "old.md")[0] == 0
    code, out = cli("split", f, "--topic", "x=y")
    assert code == 1 and "已是分主题布局" in out, out

# split: unusual single files lose nothing silently
ODD = OLD.replace("# 项目记忆 — t\n", "# 项目记忆 — t\n\n> 自己写的说明\n").replace(
    "## 失败尝试\n", "### 小标题\n\n- 小标题下的条目\n\n## 环境备忘\n\n一段散文\n- 无日期条目\n  续行\n\n## 失败尝试\n"
)
with tempfile.TemporaryDirectory() as tmp:
    f = Path(tmp) / "PROJECT_MEMORY.md"
    f.write_text(ODD, encoding="utf-8")
    code, out = cli("split", f, "--topic", "deploy=部署")
    assert code == 0 and "落进 general" in out, out
    general = (Path(tmp) / "memory" / "general.md").read_text(encoding="utf-8")
    assert "- 小标题下的条目" in general and "- 无日期条目\n  续行" in general, general
    assert all(l in out for l in ("> 自己写的说明", "### 小标题", "一段散文", "## 环境备忘")), out
    for bad in ("nodesc", "a b=说明", "x="):
        g = Path(tmp) / "one" / "PROJECT_MEMORY.md"
        g.parent.mkdir(exist_ok=True)
        g.write_text(OLD, encoding="utf-8")
        code, out = cli("split", g, "--topic", bad)
        assert code == 1 and "写法不对" in out and g.read_text(encoding="utf-8") == OLD, out

# check: moves between files are free, removals are not
with split_repo() as (d, f, _):
    commit(d)
    deploy, general = d / "memory" / "deploy.md", d / "memory" / "general.md"
    line = next(l for l in deploy.read_text(encoding="utf-8").split("\n") if "make smoke" in l)
    edit(deploy, line + "\n", "")
    code, out = cli("check", f)
    assert code == 1 and "消失的条目没有去向" in out, out
    edit(general, "## 失败尝试", line + "\n\n## 失败尝试")
    code, out = cli("check", f)
    assert code == 0 and "追加节无条目消失" in out, out
    edit(general, line + "\n", "")
    edit(f, "main；make test 通过", "main；make test 通过\n  移出：[2026-01-01] 部署前必须先跑 → memory/deploy.md")
    code, out = cli("check", f)
    assert code == 1 and "是主题文件" in out, out
    edit(f, "移出：[2026-01-01] 部署前必须先跑 → memory/deploy.md", "移出：[2026-01-01] 部署前必须先跑 → 并入 [2026-01-02] 换到 esbuild")
    assert cli("check", f)[0] == 0, "a merge target in another topic file counts"
    edit(f, "移出：[2026-01-01] 部署前必须先跑 → 并入 [2026-01-02] 换到 esbuild", MOVE_SMOKE)
    assert cli("check", f)[0] == 0
    code, out = cli("add", f, "--section", "上次会话", "--text", "main；第二次会话")
    assert code == 0 and MOVE_SMOKE in f.read_text(encoding="utf-8"), "an uncommitted 移出 line survives the rewrite"
    # a whole topic file deleted is seen too
    (d / "memory" / "build.md").unlink()
    code, out = cli("check", f)
    assert code == 1 and out.count("消失的条目没有去向") == 2 and "指向不存在的文件 memory/build.md" in out, out
    # --base-dir reads both layouts
    base = d / "base"
    (base / "memory").mkdir(parents=True)
    (base / "PROJECT_MEMORY.md").write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (base / "memory" / "x.md").write_text("## 失败尝试\n\n- [2026-01-09] 只在基线里的条目，当前没有\n", encoding="utf-8")
    code, out = cli("check", f, "--base-dir", base)
    assert code == 1 and "只在基线里的条目" in out, out

# check: gates and index consistency of the topics layout
with split_repo() as (d, f, _):
    commit(d)
    index = f.read_text(encoding="utf-8")
    general = d / "memory" / "general.md"
    clean = general.read_text(encoding="utf-8")

    def broken(expected, *flags):
        code, out = cli("check", f, *flags)
        assert code == 1 and expected in out, (expected, out)
        f.write_text(index, encoding="utf-8")
        general.write_text(clean, encoding="utf-8")

    assert cli("check", f)[0] == 0
    (d / "memory" / "extra.md").write_text(clean, encoding="utf-8")
    broken("memory/extra.md 没有进「索引」")
    (d / "memory" / "extra.md").unlink()
    f.write_text(index.replace(" — 打包与镜像", ""), encoding="utf-8")
    broken("memory/build.md 缺说明")
    f.write_text(index.replace("打包与镜像", "_待填写_"), encoding="utf-8")
    broken("memory/build.md 缺说明")
    f.write_text(index.replace("- [build](memory/build.md)", "- build memory/build.md"), encoding="utf-8")
    broken("索引行认不出")
    f.write_text(index + "\n## 已验证的事实\n\n- [2026-01-09] 写错地方的条目\n", encoding="utf-8")
    broken("索引文件里还有条目，搬进主题文件")
    general.write_text(clean + "\n## 备忘\n", encoding="utf-8")
    broken("多出：备忘")
    general.write_text(clean + "- [2026-01-09] " + "长" * 300 + "\n", encoding="utf-8")
    broken("行超过 300 字符")
    general.write_text(clean + "- [2026-01-09] 一条\n" * 400, encoding="utf-8")
    broken("FAIL memory/general.md: ")
    f.write_text(index + "  续行\n" * 900, encoding="utf-8")
    broken("FAIL PROJECT_MEMORY.md: 总大小")
    broken("FAIL 合计", "--max-bytes", "500")
    broken("FAIL memory/deploy.md", "--max-topic-bytes", "300")
    f.write_text(index.replace("- [2026-01-05] 无", "- [2026-01-05] 无\n- [2026-01-04] 旧块"), encoding="utf-8")
    broken("下次运行: 2 条")
    f.write_text(index.replace("## 索引", "## 目录"), encoding="utf-8")
    broken("没有进「索引」")  # memory/*.md alone still means the topics layout

# add: topic is required, new topics need a title and a description
with split_repo() as (d, f, _):
    fact = ("add", f, "--section", "已验证的事实", "--text", "新事实 Q", "--date", "2026-02-01")
    code, out = cli(*fact)
    assert code == 1 and "--topic" in out and "deploy — 部署：部署与回滚" in out, out
    code, out = cli(*fact, "--topic", "deploy")
    assert code == 0 and "- [2026-02-01] 新事实 Q" in m.section_bodies((d / "memory" / "deploy.md").read_text(encoding="utf-8"))["已验证的事实"], out
    code, out = cli(*fact, "--topic", "billing", "--topic-title", "计费")
    assert code == 1 and "--topic-desc" in out and not (d / "memory" / "billing.md").exists(), out
    assert cli(*fact, "--topic", "../x", "--topic-title", "a", "--topic-desc", "b")[0] == 1
    code, out = cli(*fact, "--topic", "billing", "--topic-title", "计费", "--topic-desc", "对账规则")
    assert code == 0 and "- [计费](memory/billing.md) — 对账规则" in f.read_text(encoding="utf-8"), out
    assert cli("check", f)[0] == 0
    assert cli("add", f, "--section", "下次运行", "--text", "x", "--topic", "deploy")[0] == 1

with tempfile.TemporaryDirectory() as tmp:
    f = Path(tmp) / "PROJECT_MEMORY.md"
    f.write_text(OLD, encoding="utf-8")
    code, out = cli("add", f, "--section", "失败尝试", "--text", "x", "--topic", "deploy")
    assert code == 1 and "单文件布局" in out and f.read_text(encoding="utf-8") == OLD, out

# both layouts: evidence in a temp directory is refused in new entries only
for text, refused in [
    ("结论甲。证据在 /tmp/run1/out.log", True),
    ("结论甲，稿件 `/private/tmp/a`", True),
    ("结论甲；来源：截图取样，/var/folders/x/y", True),
    ("结论甲（见/tmp/a）", True),
    ("结论甲, see $TMPDIR/a", True),
    ("程序追加写 /tmp/wingman-debug.log", False),
    ("常见做法是写 /tmp/a", False),
    ("来源：FIN-1。程序写 /tmp/a", False),
    ("证据在 docs/tmp/a", False),
]:
    found = fails(m.check_ephemeral(OLD, OLD.replace("## 失败尝试", f"- [2026-02-01] {text}\n\n## 失败尝试")))
    assert bool(found) == refused, (text, found)
TEMP = OLD.replace("和生产不同", "和生产不同，证据在 /tmp/a")
assert not m.check_ephemeral(TEMP, TEMP), "an entry already in the baseline is left alone"
assert fails(m.check_ephemeral(TEMP, TEMP.replace("带租户前缀", "带上租户前缀"))), "a rewrite that keeps the pointer is not"

# both layouts: anchors
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "repo"
    (root / "src").mkdir(parents=True)
    (Path(tmp) / "outside.txt").write_text("LIMIT = 500\n", encoding="utf-8")
    (root / "src" / "api.py").write_text('LIMIT = 500\nNAME = "x"\n', encoding="utf-8")
    for anchor, why in [
        ('〔核对：src/api.py 含 "LIMIT = 500"〕', None),
        ('〔核对：`src/api.py` 含 "NAME = "x""〕', None),
        ('〔核对：src/api.py 含 "LIMIT = 900"〕', "文件里找不到这段文本"),
        ('〔核对：src/api.py 不含 "redis"〕', None),
        ('〔核对：src/api.py 不含 "LIMIT"〕', "文件里有这段文本"),
        ('〔核对：src/gone.py 不含 "LIMIT"〕', "文件不存在"),
        ("〔核对：src 存在〕", None),
        ("〔核对：src/gone.py 存在〕", "路径不存在"),
        ("〔核对：src/gone.py 不存在〕", None),
        ("〔核对：src/api.py 不存在〕", "路径存在"),
        ('〔核对：../outside.txt 含 "LIMIT"〕', "路径在仓库之外"),
        ("〔核对：/etc/hosts 存在〕", "路径在仓库之外"),
        ("〔核对：src/api.py 包括 LIMIT〕", "认不出"),
        ('写法是 `〔核对：<路径> 含 "<文本>"〕`', None),
    ]:
        found = fails(m.check_anchors(f"## 失败尝试\n\n- [2026-02-01] 结论 {anchor}\n", root))
        assert (not found) if why is None else (len(found) == 1 and why in found[0]), (anchor, found)
    assert not m.check_anchors(OLD, root), "entries without anchors add no output"
    f = root / "PROJECT_MEMORY.md"
    f.write_text(OLD.replace("和生产不同", '和生产不同〔核对：src/api.py 含 "LIMIT = 900"〕'), encoding="utf-8")
    code, out = cli("check", f)
    assert code == 1 and "核对锚点不成立" in out, out

# review: candidates only, in both layouts
DOC = "staging 的缓存键带租户前缀 `t:<id>:`，和生产不同。\n"
for topics in (False, True):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        f = d / "PROJECT_MEMORY.md"
        f.write_text(OLD.replace("不保留层，放弃", "不保留层，放弃，证据在 /tmp/no-such-dir-memtest/x"), encoding="utf-8")
        (d / "cache.md").write_text(DOC, encoding="utf-8")
        if topics:
            assert cli("split", f, "--topic", "build=打包:docker|esbuild")[0] == 0
        git(d, "init", "-q")
        commit(d)
        before = m.read_memory(f)
        code, out = cli("review", f)
        assert code == 0 and "候选 2/5 条" in out, out
        assert "证据丢失：/tmp/no-such-dir-memtest/x" in out and "文档里已有：cache.md" in out, out
        assert ("memory/build.md: " in out) == topics and "占上限" in out and m.read_memory(f) == before, out

print("test_memory: ok")
