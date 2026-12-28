#!/usr/bin/env python3
"""replay.py 的夹具测试：直接 python3 运行，结尾打印 ok。"""

import glob
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# 判 *.conf 里写了 bad；没有 .conf 文件时退出 3
CHECK = """import pathlib, sys
root = pathlib.Path(sys.argv[1])
confs = sorted(root.glob("*.conf"))
if not confs:
    sys.exit(3)
bad = [f"{p}: 写了 {line}" for p in confs for line in p.read_text().splitlines() if line.startswith("bad")]
print("\\n".join(bad))
sys.exit(1 if bad else 0)
"""


def main():
    with tempfile.TemporaryDirectory() as root:
        repo, checks = f"{root}/repo", f"{root}/checks"
        os.makedirs(repo)
        os.makedirs(checks)
        git = lambda *a: subprocess.run(
            ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
            check=True, capture_output=True, text=True).stdout.strip()

        def commit(msg, **files):
            for name, text in files.items():
                with open(f"{repo}/{name.replace('_', '.')}", "w", encoding="utf-8") as fh:
                    fh.write(text)
            git("add", "-A")
            git("commit", "-q", "-m", msg)
            return git("rev-parse", "HEAD")

        git("init", "-q", "-b", "main")
        commit("还没有 conf", readme_md="x")
        commit("引入 bad1", a_conf="bad1\n")
        fix1 = commit("修 bad1", a_conf="good\n")
        intro2 = commit("引入 bad2", a_conf="bad2\nbad3\n")
        fix2 = commit("修 bad2，留下 bad3", a_conf="bad3\n")
        fix3 = commit("只改 readme", readme_md="y")
        fix4 = commit("顺手删掉 bad3", a_conf="good\n")
        write = lambda path, text: open(path, "w", encoding="utf-8").write(text)
        write(f"{checks}/conf.py", CHECK)
        write(f"{checks}/broken.py", "raise SystemExit(2)\n")
        write(f"{checks}/_shared.py", "raise SystemExit(1)\n")
        write(f"{root}/fixes", f"{fix1} static # 注释\n{fix2} test\n{fix3} static\n{fix4} none\n")
        write(f"{root}/coin", f"{fix4[:10]} conf.py # 修的是别的\n")

        cmd = [sys.executable, f"{HERE}/replay.py", "--repo", repo, "--checks", checks, "--fixes", f"{root}/fixes"]
        os.makedirs(f"{root}/tmp")
        env = {**os.environ, "TMPDIR": f"{root}/tmp"}

        def cleaned():
            return not glob.glob(f"{root}/tmp/reflect-replay-*") and len(git("worktree", "list").splitlines()) == 1

        def run(*extra):
            return subprocess.run(
                [*cmd, "--out", f"{root}/out.json", *extra], capture_output=True, text=True, env=env, timeout=60)

        p = run("--coincidence", f"{root}/coin")
        assert p.returncode == 1, p.stderr  # broken.py 有故障
        report = json.load(open(f"{root}/out.json", encoding="utf-8"))
        conf = report["conf.py"]
        codes = {h: (v["pre"], v["post"], v["caught"]) for h, v in conf["fixes"].items()}
        assert codes == {fix1: (1, 0, True), fix2: (1, 1, True), fix3: (1, 1, False), fix4: (1, 0, False)}, codes
        assert conf["fixes"][fix2]["gone"] == ["a.conf: 写了 bad2"], conf["fixes"][fix2]
        assert intro2[:8] in conf["new_on_normal"], conf["new_on_normal"]
        assert conf["broken"] == {} and conf["head"] == [] and not conf["no_target_on_head"]
        assert report["broken.py"]["broken"] and "_shared.py" not in report
        assert "占全部 2/4（50%），占可拦 2/3（67%）" in p.stdout, p.stdout

        assert "占全部 3/4（75%）" in run().stdout  # 不登记巧合就会多算
        os.remove(f"{checks}/broken.py")
        assert run().returncode == 0
        assert cleaned()

        # 子进程占着输出管道：超时要连它一起结束，不能一直等
        write(f"{checks}/hang.sh", "sleep 300 &\nsleep 300\n")
        p = run("--timeout", "1", "--normal", "1")
        assert p.returncode == 1 and "| hang.sh | 0 |" in p.stdout, p.stdout + p.stderr
        # 被终止时也要移除临时 worktree
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        while not glob.glob(f"{root}/tmp/reflect-replay-*/w0/a.conf"):
            time.sleep(0.1)
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=30) == 143 and cleaned()
        os.remove(f"{checks}/hang.sh")

        write(f"{root}/fixes", f"{fix1}\n")
        assert "static|test|none" in run().stderr
    print("test_replay: ok")


if __name__ == "__main__":
    main()
