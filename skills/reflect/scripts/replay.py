#!/usr/bin/env python3
"""实跑回放：把候选检查放到每个补丁的修复前、修复后代码树上跑，再到正常提交上看新增发现。

检查约定（--checks 目录下的 *.py / *.sh，`_` 开头的是共用模块，不当检查跑）：
  argv[1]      被检查的源码根，是一棵临时 worktree，不含未入库的文件
  REPLAY_REPO  环境变量，原仓库根，借用 node_modules 之类未入库的依赖时用
  输出         每条发现一行 `路径: 说明`；不带行号、计数这类会漂移的数字，否则同一条会被当成新发现
  退出码       0 没有发现；1 有发现；3 这棵树上还没有检查对象；其他值算检查自身故障

补丁文件（--fixes）每行 `<提交哈希> <static|test|none>`，标签是静态检查可拦、测试可拦、拦不住。
巧合文件（--coincidence）每行 `<提交哈希> <检查文件名>`，看过发现后认定不是那个补丁修的，不计拦下。
两个文件里 `#` 之后都是注释。

判定：
  拦下      <fix>^ 退出 1，且至少一条发现在 <fix> 上消失
  转绿      拦下，且 <fix> 退出 0；没转绿说明 <fix> 上还有存量发现
  新增发现  正常提交上冒出、父提交没有的发现；可能是误报，也可能正是引入缺陷的那次提交，要逐条看
  存量      HEAD 上的发现，采纳前要修掉或登记

正常提交取 HEAD 往前最近 30 个不在补丁文件里的非合并提交。临时 worktree 建在系统临时目录，结束时移除。
检查会起浏览器或编译时把 --jobs 调小。
"""

import argparse
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, errors="replace")
    if check and p.returncode:
        raise SystemExit(f"git {' '.join(args)} 失败：{p.stderr.strip()}")
    return p.stdout.strip()


def read_rows(path):
    with open(path, encoding="utf-8") as fh:
        return [row for row in (line.split("#")[0].split() for line in fh) if row]


STOP = threading.Event()  # 被终止时置位，工作线程随即结束正在跑的检查


def kill_group(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # 已退出；macOS 对只剩僵尸的进程组报后者
        pass


def run_check(path, tree, repo, timeout):
    cmd = [sys.executable, path, tree] if path.endswith(".py") else ["sh", path, tree]
    start = time.time()
    # 独立进程组：检查起的浏览器会继续占着输出管道，超时只杀检查本身会一直等下去
    p = subprocess.Popen(
        cmd, cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
        env={**os.environ, "REPLAY_REPO": repo}, start_new_session=True,
    )
    late = False
    while True:
        try:
            out, err = p.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            # 反复杀到管道关闭：杀的瞬间刚 fork 出来的子进程会漏掉一次
            late = late or STOP.is_set() or time.time() - start > timeout
            if late:
                kill_group(p)
    code = p.returncode
    if late:
        code, out, err = 124, "", f"超过 {timeout}s"
    roots = (os.path.realpath(tree) + "/", tree + "/")
    found = set()
    for line in out.splitlines():
        for root in roots:
            line = line.replace(root, "")
        if line.strip():
            found.add(line.strip())
    if code == 1 and not found:
        code, err = 125, "退出 1 却没有输出发现：" + err
    return {"rc": code, "found": sorted(found), "sec": round(time.time() - start, 2),
            "err": err.strip()[-300:] if code not in (0, 1, 3) else ""}


@contextmanager
def signals_deferred():
    """增删 worktree 时先压住终止信号：git 做到一半被打断，会留下上锁的登记，之后移不掉。"""
    old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def replay(repo, checks, shas, jobs, timeout):
    pool, trees = tempfile.mkdtemp(prefix="reflect-replay-"), queue.Queue()
    try:
        with signals_deferred():
            for i in range(min(jobs, len(shas))):
                tree = os.path.join(pool, f"w{i}")
                git(repo, "worktree", "add", "--detach", tree, shas[0])
                trees.put(tree)

        def one(sha):
            tree = trees.get()
            try:
                git(tree, "checkout", "-q", "-f", "--detach", sha)
                git(tree, "clean", "-ffdxq")
                return sha, {os.path.basename(c): run_check(c, tree, repo, timeout) for c in checks}
            finally:
                trees.put(tree)

        ex = ThreadPoolExecutor(jobs)
        try:
            return dict(ex.map(one, shas))
        except BaseException:
            STOP.set()
            ex.shutdown(wait=False, cancel_futures=True)
            raise
        finally:
            ex.shutdown()
    finally:
        with signals_deferred():
            for name in os.listdir(pool):
                git(repo, "worktree", "remove", "--force", os.path.join(pool, name), check=False)
            shutil.rmtree(pool, ignore_errors=True)
            git(repo, "worktree", "prune", check=False)


def brief(found):
    return "；".join(found[:3]) + (f"（共 {len(found)} 条，其余见 --out）" if len(found) > 3 else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--checks", required=True, help="候选检查所在目录")
    ap.add_argument("--fixes", required=True, help="补丁文件")
    ap.add_argument("--coincidence", help="巧合文件")
    ap.add_argument("--normal", type=int, default=30, help="正常提交个数")
    ap.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--timeout", type=int, default=60, help="单条检查在一棵树上的秒数上限")
    ap.add_argument("--out", help="完整结果 JSON 的路径")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # 被终止时也走 finally 移除 worktree

    repo = git(a.repo, "rev-parse", "--show-toplevel")
    checks = sorted(
        os.path.join(os.path.abspath(a.checks), f) for f in os.listdir(a.checks)
        if f.endswith((".py", ".sh")) and not f.startswith("_")
    )
    if not checks:
        raise SystemExit(f"{a.checks} 下没有检查")
    sha = lambda rev: git(repo, "rev-parse", "--verify", rev + "^{commit}")
    labels = {}
    for row in read_rows(a.fixes):
        if len(row) != 2 or row[1] not in ("static", "test", "none"):
            raise SystemExit(f"{a.fixes}：每行要写成 `<提交哈希> <static|test|none>`，读到 {' '.join(row)}")
        labels[row[0]] = row[1]
    fixes = {h: (sha(h + "^"), sha(h)) for h in labels}
    coincidence = {(sha(h), c) for h, c in read_rows(a.coincidence)} if a.coincidence else set()
    fixed = {post for _, post in fixes.values()}
    log = git(repo, "log", "--no-merges", "--min-parents=1", "--format=%H", f"-{a.normal + len(fixed)}").split()
    normal = {h: (sha(h + "^"), h) for h in [h for h in log if h not in fixed][: a.normal]}
    head = sha("HEAD")

    shas = list(dict.fromkeys([head, *(s for pair in [*fixes.values(), *normal.values()] for s in pair)]))
    start = time.time()
    runs = replay(repo, checks, shas, a.jobs, a.timeout)

    report, caught_any = {}, set()
    for c in map(os.path.basename, checks):
        r = {"fixes": {}, "new_on_normal": {}, "head": runs[head][c]["found"],
             "max_sec": max(runs[s][c]["sec"] for s in shas),
             "broken": {s[:8]: runs[s][c]["err"] for s in shas if runs[s][c]["rc"] not in (0, 1, 3)},
             "no_target_on_head": runs[head][c]["rc"] == 3}
        for h, (pre, post) in fixes.items():
            before, after = runs[pre][c], runs[post][c]
            gone = [x for x in before["found"] if x not in after["found"]]
            hit = before["rc"] == 1 and after["rc"] in (0, 1) and bool(gone) and (post, c) not in coincidence
            r["fixes"][h] = {"pre": before["rc"], "post": after["rc"], "caught": hit, "gone": gone}
            if hit:
                caught_any.add(h)
        for h, (pre, post) in normal.items():
            new = [x for x in runs[post][c]["found"] if x not in runs[pre][c]["found"]]
            if new:
                r["new_on_normal"][h[:8]] = new
        report[c] = r

    print(f"{len(checks)} 条检查，{len(shas)} 棵树，{time.time() - start:.0f}s\n")
    print("| 检查 | 拦下 | 转绿 | 正常提交新增发现 | HEAD 存量 | 最慢 | 故障 | 拦下的补丁（修复前→后退出码） |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for c, r in report.items():
        hits = {h: v for h, v in r["fixes"].items() if v["caught"]}
        codes = "，".join("{} {}→{}".format(h[:8], v["pre"], v["post"]) for h, v in hits.items())
        print(
            f"| {c} | {len(hits)} | {sum(v['post'] == 0 for v in hits.values())} "
            f"| {sum(map(len, r['new_on_normal'].values()))} | {'没有对象' if r['no_target_on_head'] else len(r['head'])} | {r['max_sec']}s | {len(r['broken'])} "
            f"| {codes or '无'} |"
        )
    fixable = [h for h in fixes if labels[h] != "none"]
    rate = lambda part, whole: f"{len(part)}/{len(whole)}（{len(part) / len(whole):.0%}）" if whole else "0/0"
    print(f"\n拦下补丁提交：占全部 {rate(caught_any, fixes)}，占可拦 {rate([h for h in fixable if h in caught_any], fixable)}")
    print(f"没拦下的可拦补丁：{' '.join(h for h in fixable if h not in caught_any) or '无'}")
    print("\n修复后消失的发现（逐条确认是补丁修的缺陷，不是就记进巧合文件）：")
    for c, r in report.items():
        for h, v in r["fixes"].items():
            if v["caught"]:
                print(f"  {h[:8]} {c}: {brief(v['gone'])}")
    print("\n正常提交新增发现（逐条判误报还是真缺陷）：")
    for c, r in report.items():
        for h, new in r["new_on_normal"].items():
            print(f"  {h} {c}: {brief(new)}")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    return 1 if any(r["broken"] for r in report.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
