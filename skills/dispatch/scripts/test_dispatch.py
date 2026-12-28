#!/usr/bin/env python3
"""dispatch 核心脚本全链路单元测试。运行：python3 skills/dispatch/scripts/test_dispatch.py"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent


def init_git(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@local"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src/a.py").write_text("def add(x, y):\n    return x + y\n", encoding="utf-8")
    (root / "src/b.py").write_text("def mul(x, y):\n    return x * y\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=root, check=True)


class DispatchSuite(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.project = Path(td.name).resolve()
        self.bin = self.project / "_bin"
        self.bin.mkdir()
        (self.bin / "python3").symlink_to(sys.executable)
        self.env = {
            **os.environ,
            "HOME": str(self.project),
            "DISPATCH_PAIRS": "",
            "FARM_PAIRS": "",
            "HERDR_ENV": "",
            "HC_TERMINAL_ID": "",
            "TMUX": "",
            "TERN_PANE": "",
            "TERN_PANE_SOCKET": "",
            "CODEX_HOME": str(self.project / "codex-home"),
            "GROK_HOME": str(self.project / "grok-home"),
            "PATH": os.pathsep.join((str(self.bin), "/usr/bin", "/bin")),
        }
        self.brief = self.project / ".dispatch/edit-brief.md"
        self.brief.parent.mkdir()
        self.brief.write_text(
            "# 更新 add\n\n输入类型：text\n\n## 目标\n更新 add\n\n"
            "## 边界\n可改: src/a.py; 不可改: README.md, src/b.py\n\n"
            "## 验收命令\npython3 -c 'import sys; sys.path.insert(0, \"src\"); import a; assert a.add(2, 3) == 5'\n\n"
            "## 报告\n写入 .dispatch/edit-report.md\n",
            encoding="utf-8",
        )

    def py(self, script: str, *args: str, env: dict | None = None, cwd: Path | None = None):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script), *args],
            cwd=cwd or self.project,
            env=env or self.env,
            text=True,
            capture_output=True,
        )

    def install_pi(self, body: str) -> None:
        p = self.bin / "pi"
        p.write_text('#!/bin/sh\n[ "$*" = "--list-models" ] || exit 64\n' + body + "\n", encoding="utf-8")
        p.chmod(0o755)

    def install_omp(self, payload: dict) -> None:
        p = self.bin / "omp"
        escaped = json.dumps(payload).replace("'", "'\\''")
        p.write_text(f"#!/bin/sh\n[ \"$*\" = \"models --json\" ] || exit 64\nprintf '%s\\n' '{escaped}'\n", encoding="utf-8")
        p.chmod(0o755)

    def test_discover_compact_and_pi_thinking_levels(self):
        self.install_pi("echo 'provider model context max-out thinking images'\necho 'demo fast 1M 32K yes no'\necho 'demo vis 1M 32K no yes'")
        self.install_omp({
            "models": [
                {"provider": "zhipu", "kind": "chat", "id": "glm-5.4", "selector": "zhipu/glm-5.4",
                 "contextWindow": 200000, "reasoning": True, "thinking": ["low", "high"],
                 "input": ["text", "image"], "cost": {"input": 0.5, "output": 2.0, "cacheRead": 0.1}},
                {"provider": "zhipu", "kind": "image", "id": "img-gen", "selector": "zhipu/img-gen", "input": ["text"]},
            ]
        })
        r = self.py("discover.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        summary = json.loads(r.stdout)
        by_h = {g["harness"]: g for g in summary["groups"]}
        self.assertEqual(by_h["pi"]["count"], 2)
        self.assertIn("th:7", by_h["pi"]["models"][0])
        self.assertIn("$0.5/2.0", by_h["omp"]["models"][0])

        # plan.py 自动使用 catalog，免手写 session.json，并允许 pi 选 --variant high
        c = self.py("plan.py", "candidates", str(self.brief), "--harness", "pi", "--variant", "high")
        self.assertEqual(c.returncode, 0, c.stderr + c.stdout)
        data = json.loads(c.stdout)
        self.assertEqual(len(data["groups"]), 1)
        self.assertIn("demo/fast", data["groups"][0]["models"][0])

        # 变更 harness 需重新列候选
        self.plan("candidates", "--harness", "omp", "--variant", "high")
        plan_file = self.project / ".dispatch/edit-plan.json"
        s = self.py("plan.py", "select", str(self.brief), "--select", "headless", "omp",
                    "--model", "zhipu/glm-5.4", "--variant", "high", "--reason", "便宜且支持高推理",
                    "--out", str(plan_file))
        self.assertEqual(s.returncode, 0, s.stderr + s.stdout)
        saved = json.loads(plan_file.read_text(encoding="utf-8"))
        self.assertEqual((saved["plan"]["harness"], saved["plan"]["variant"]), ("omp", "high"))

    def test_pairs_legacy_compatibility_and_named_override(self):
        self.install_omp({
            "models": [{"provider": "zhipu", "kind": "chat", "id": "glm-5.4", "selector": "zhipu/glm-5.4",
                        "reasoning": True, "thinking": ["high"], "input": ["text"]}]
        })
        self.assertEqual(self.py("discover.py", "--harness", "omp").returncode, 0)
        legacy = self.project / ".config/farm/pairs"
        legacy.parent.mkdir(parents=True)
        legacy.write_text("* = omp:glm-5.4#high\n", encoding="utf-8")

        r = self.py("plan.py", "candidates", str(self.brief), "--orchestrator", "claude:opus")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(d["source"]["kind"], "user-legacy")
        self.assertEqual(d["groups"][0]["harness"], "omp")

        self.assertTrue(all(g["entry"] == "headless" for g in d["groups"]))
        lock = ["--select", "headless", "omp", "--model", "zhipu/glm-5.4", "--reason", "test"]
        self.assertEqual(self.plan("select", *lock)["plan"]["variant"], "high")
        legacy.write_text("* = omp:glm-5.4\n")
        self.plan("select", *lock, ok=False)

        # --named 优先于固定映射
        r2 = self.py("plan.py", "candidates", str(self.brief), "--orchestrator", "claude:opus",
                     "--named", "headless", "omp", "--model", "zhipu/glm-5.4")
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertEqual(json.loads(r2.stdout)["source"]["kind"], "named")

    def test_preflight_herdr_app_and_builtin_pairs_hidden(self):
        hc = self.bin / "hc"
        hc.write_text('#!/bin/sh\n[ "$*" = "get t9 --json" ] && echo \'{"labels":{"herdr.space":"sp1","herdr.tab":"tb1"}}\'\n', encoding="utf-8")
        hc.chmod(0o755)
        env = {**self.env, "HC_TERMINAL_ID": "t9"}
        p = subprocess.run(["/bin/bash", str(SCRIPTS / "preflight.sh")], cwd=self.project, env=env, text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual((out["mux"], out["herdrApp"]), ("herdr-app", {"space": "sp1", "tab": "tb1"}))
        self.assertEqual(out["pairsSource"], "builtin")
        self.assertEqual(out["pairs"], [])

    def plan(self, action, *args, ok=True, env=None):
        r = self.py("plan.py", action, str(self.brief), *args, env=env)
        self.assertEqual(r.returncode, 0 if ok else 1, r.stderr + r.stdout)
        return json.loads(r.stdout)

    def app(self, labels=True):
        hc = self.bin / "hc"
        data = {"labels": {"herdr.space": "s", "herdr.tab": "b"}} if labels else {}
        hc.write_text(f"#!/bin/sh\necho '{json.dumps(data)}'\n")
        hc.chmod(0o755)
        return {**self.env, "HC_TERMINAL_ID": "mock"}

    def test_headless_before_model_and_explicit_pane(self):
        self.install_omp({"models": [{"selector": "demo/m", "input": ["text"], "thinking": ["high"]}]})
        env = self.app()
        for mux in ("none", "tmux", "herdr", "herdr-app", "tern"):
            data = self.plan("candidates", "--mux", mux, "--full", env=env)
            self.assertEqual([(c["entry"], c["model"]) for c in data["candidates"]], [("headless", "demo/m")])
        pane = ["--select", "herdr-pane", "omp", "--model", "demo/m", "--reason", "test"]
        self.plan("select", *pane, ok=False, env=env)
        self.plan("select", *pane, "--pane", ok=False, env=env)
        self.plan("candidates", "--pane", "--mux", "herdr", ok=False)
        self.plan("candidates", "--pane", "--variant", "high", env=env)
        p = self.plan("select", *pane, env=env)["plan"]
        self.assertEqual((p["entry"], p["variant"]), ("herdr-pane", "high"))
        self.assertEqual(p["herdrApp"], {"space": "s", "tab": "b"})
        self.plan("select", *pane, ok=False, env=self.app(False))
        self.plan("candidates", "--pane", ok=False, env=env)
        fallback = self.bin / "herdr-app"
        tree = {"spaces": [{"id": "s", "tabs": [{"id": "b", "terminals": [{"terminal": "mock"}]}]}]}
        fallback.write_text(f"#!/bin/sh\necho '{json.dumps(tree)}'\n")
        fallback.chmod(0o755)
        self.plan("candidates", "--pane", env=env)

    def tern_env(self, version="1.0.6", pane=7):
        fake = self.bin / "tern"
        tree = json.dumps({"sessions": [{"tabs": [{"id": 1, "blocks": [{"id": pane}]}]}]})
        fake.write_text(f"#!/bin/sh\n[ \"$1\" = --version ] && echo 'tern {version} (abc)' || echo '{tree}'\n")
        fake.chmod(0o755)
        return {**self.env, "TERN_PANE": "7", "TERN_PANE_SOCKET": "/tmp/s"}

    def test_tern_pane_selection(self):
        self.install_omp({"models": [{"selector": "demo/m", "input": ["text"], "thinking": ["high"]}]})
        self.install_grok({"m": {"info": {"context_window": 128000, "reasoning_efforts": []}}})
        env = self.tern_env()
        plain = self.plan("candidates", "--full", env=env)
        self.assertEqual({c["entry"] for c in plain["candidates"]}, {"headless"})
        self.plan("candidates", "--harness", "omp", "--pane", "--variant", "high", env=env)
        lock = ["--select", "tern-pane", "omp", "--model", "demo/m", "--reason", "test"]
        p = self.plan("select", *lock, env=env)["plan"]
        self.assertEqual((p["entry"], p["tern"]), ("tern-pane", {"version": "1.0.6", "pane": 7}))
        grok = self.plan("candidates", "--harness", "grok", "--full", env=env)
        self.assertEqual([c["entry"] for c in grok["candidates"]], ["tern-pane"])
        for broken in ({"version": "1.0.2"}, {"pane": 8}):
            self.plan("candidates", "--harness", "grok", ok=False, env=self.tern_env(**broken))
        # Herdr 跑在 Tern 里时以内层宿主为准
        nested = self.plan("candidates", "--harness", "grok", "--full", env={**self.tern_env(), **self.app()})
        self.assertEqual([c["entry"] for c in nested["candidates"]], ["herdr-pane"])

    def test_tern_pane_wait_ignores_startup_idle(self):
        sys.path.insert(0, str(SCRIPTS))
        import tern_pane
        clock = [0.0]

        def play(*replies):
            """每次 tern 调用消耗一条 (耗时, 退出码, 输出)，最后一条重复。"""
            clock[0], queue, calls = 0.0, list(replies), []

            def fake(*args):
                calls.append(args)
                took, code, out = queue.pop(0) if len(queue) > 1 else queue[0]
                clock[0] += took
                return subprocess.CompletedProcess(args, code, json.dumps(out), "gone")
            args = argparse.Namespace(block="7", timeout=100)
            with mock.patch.object(tern_pane, "tern", fake), \
                    mock.patch.object(tern_pane.time, "monotonic", lambda: clock[0]), \
                    mock.patch.object(tern_pane.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):
                return tern_pane.wait(args), clock[0], calls
        idle, working = (0, 0, {"state": "idle"}), (1, 124, None)
        self.assertEqual(play(idle)[:2], ({"state": "idle"}, 10.0))
        # 启动时短暂 idle 后开工：重新计时，不能提前返回
        result, took, _ = play(idle, idle, working, (30, 0, {"state": "idle"}), idle)
        self.assertEqual((result, took), ({"state": "idle"}, 43.0))
        self.assertEqual(play((5, 0, {"state": "waiting_input"}))[0], {"state": "waiting_input"})
        self.assertEqual(play((100, 124, None))[0], {"state": "timeout"})
        self.assertEqual(play((0, 1, None), (0, 7, {"status": 7}))[0], {"state": "exited", "status": 7})
        with self.assertRaises(RuntimeError):
            play((0, 1, None))

    def install_codex(self, models: list[dict], script: str = "#!/bin/sh\nexit 64\n") -> None:
        p = self.bin / "codex"
        p.write_text(script, encoding="utf-8")
        p.chmod(0o755)
        cache = Path(self.env["CODEX_HOME"]) / "models_cache.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"models": models}), encoding="utf-8")

    def install_grok(self, models: dict[str, dict]) -> None:
        p = self.bin / "grok"
        p.write_text("#!/bin/sh\nexit 64\n", encoding="utf-8")
        p.chmod(0o755)
        cache = Path(self.env["GROK_HOME"]) / "models_cache.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"models": models}), encoding="utf-8")

    def test_model_preference_and_exact_id(self):
        self.install_omp({"models": [{"selector": "demo/m", "input": ["text"]}]})
        env = self.app()
        self.install_grok({"m": {"info": {"context_window": 128000, "reasoning_efforts": []}}})
        preferred = self.plan("candidates", "--model-name", "m", "--full", env=env)
        self.assertEqual([c["model"] for c in preferred["candidates"]], ["demo/m"])
        self.plan("select", "--select", "headless", "omp", "--model", "demo/m", "--reason", "x", env=env)
        cli = ["--select", "herdr-pane", "grok", "--model", "m", "--reason", "test"]
        self.plan("select", *cli, env=env, ok=False)
        blocked = self.plan("candidates", "--named", "--model", "m", env=env, ok=False)
        self.assertEqual(blocked["groups"], [])
        self.assertEqual(blocked["alternatives"][0]["harness"], "grok")
        pair = self.project / "pairs"
        pair.write_text("* = grok:m\n")
        fixed = self.plan("candidates", "--orchestrator", "host:m", ok=False,
                          env={**env, "DISPATCH_PAIRS": str(pair)})
        self.assertEqual(fixed["alternatives"][0]["entry"], "herdr-pane")
        self.plan("candidates", "--harness", "grok", env=env)
        self.assertEqual(self.plan("select", *cli, env=env)["plan"]["entry"], "herdr-pane")
        self.install_pi("echo 'provider model thinking images'\necho 'other m yes yes'")
        ambiguous = self.plan("candidates", "--refresh", "--model-name", "m", ok=False, env=env)
        self.assertEqual(len(ambiguous["alternatives"]), 2)
        self.plan("select", "--select", "headless", "omp", "--model", "demo/m", "--reason", "x", ok=False, env=env)

    def test_gpt_routes_to_headless_codex_and_explicit_omp_pi_unlock(self):
        self.install_codex([
            {
                "slug": "gpt-6.3-astra",
                "visibility": "list",
                "input_modalities": ["text", "image"],
                "supported_reasoning_levels": [{"effort": "high"}, {"effort": "ultra"}],
            },
            {
                "slug": "gpt-6.2-sol",
                "visibility": "list",
                "input_modalities": ["text", "image"],
                "supported_reasoning_levels": [{"effort": "medium"}, {"effort": "high"}],
            },
        ])
        self.install_pi(
            "echo 'provider model context max-out thinking images'\n"
            "echo 'openai-codex gpt-6.3-astra 272K 128K yes yes'\n"
            "echo 'openai-codex gpt-6.2-sol 500K 128K yes yes'\n"
            "echo 'shared glm-5.4 1M 128K yes no'"
        )
        self.install_omp({
            "models": [
                {"provider": "openai-codex", "kind": "chat", "id": "gpt-6.2-sol",
                 "selector": "openai-codex/gpt-6.2-sol", "reasoning": True,
                 "thinking": ["medium", "high"], "input": ["text", "image"]},
                {"provider": "shared", "kind": "chat", "id": "glm-5.4",
                 "selector": "shared/glm-5.4", "reasoning": True,
                 "thinking": ["high"], "input": ["text"]},
            ]
        })
        env = self.app()

        # 1) 普通无参 candidates：GPT 只在 headless/codex，pi/omp 只留非 GPT，并写明过滤原因
        plain = self.plan("candidates", "--full", env=env)
        by_h = {g["harness"]: g for g in plain["groups"]}
        self.assertEqual([g["harness"] for g in plain["groups"]], ["codex", "pi", "omp"])
        self.assertTrue(all(g["entry"] == "headless" for g in plain["groups"]))
        self.assertEqual([c["model"] for c in plain["candidates"] if c["harness"] == "codex"],
                         ["gpt-6.3-astra", "gpt-6.2-sol"])
        self.assertEqual([c["model"] for c in plain["candidates"] if c["harness"] == "pi"], ["shared/glm-5.4"])
        self.assertEqual([c["model"] for c in plain["candidates"] if c["harness"] == "omp"], ["shared/glm-5.4"])
        filtered = {e["harness"]: e for e in plain["excluded"] if e.get("filtered_gpt_models")}
        self.assertEqual(filtered["pi"]["filtered_gpt_models"], 2)
        self.assertEqual(filtered["omp"]["filtered_gpt_models"], 1)
        self.assertIn("--harness omp", filtered["omp"]["error"])

        # 2) 按 GPT 模型名选型（含 codex 原生 ultra 档位）：直接唯一命中 headless/codex，不漂移到 pi 或窗格
        for mux in ("none", "herdr-app"):
            c = self.plan("candidates", "--mux", mux, "--model-name", "gpt-6.3-astra", "--variant", "ultra",
                          "--full", env=env)
            self.assertEqual([(x["entry"], x["harness"], x["model"]) for x in c["candidates"]],
                             [("headless", "codex", "gpt-6.3-astra")])
        locked = self.plan("select", "--select", "headless", "codex", "--model", "gpt-6.3-astra",
                           "--reason", "默认走 codex 无头", env=env)["plan"]
        self.assertEqual((locked["entry"], locked["harness"], locked["variant"]), ("headless", "codex", "ultra"))

        # 3) --harness codex 默认无头；显式 --pane 才切 herdr-pane
        h_codex = self.plan("candidates", "--harness", "codex", "--model-name", "gpt-6.2-sol", "--full", env=env)
        self.assertEqual(h_codex["candidates"][0]["entry"], "headless")
        p_codex = self.plan("candidates", "--harness", "codex", "--pane", "--model-name", "gpt-6.2-sol",
                            "--full", env=env)
        self.assertEqual(p_codex["candidates"][0]["entry"], "herdr-pane")

        # 4) 显式 --harness omp 解锁公司席位 GPT，并标注 seat_note
        omp_gpt = self.plan("candidates", "--harness", "omp", "--model-name", "gpt-6.2-sol", "--variant", "high",
                            "--full", env=env)
        self.assertEqual(len(omp_gpt["candidates"]), 1)
        self.assertEqual(omp_gpt["candidates"][0]["harness"], "omp")
        self.assertIn("公司席位", omp_gpt["candidates"][0]["seat_note"])
        self.assertIn("OMP公司席位", omp_gpt["groups"][0]["models"][0])

        # 5) 显式 --harness pi 解锁 pi 下的 GPT
        pi_gpt = self.plan("candidates", "--harness", "pi", "--model-name", "gpt-6.3-astra", "--full", env=env)
        self.assertEqual([(x["entry"], x["harness"], x["model"]) for x in pi_gpt["candidates"]],
                         [("headless", "pi", "openai-codex/gpt-6.3-astra")])

        # 6) 跨 harness 相同完整 ID（shared/glm-5.4）必须报歧义暂停，不静默偏到 pi
        same_id = self.plan("candidates", "--model-name", "glm-5.4", ok=False, env=env)
        self.assertEqual(same_id["groups"], [])
        self.assertEqual(len(same_id["alternatives"]), 2)

        # 7) local-image 无需手写 --session，直接命中 headless/codex 并携带 -i 交付证据
        self.brief.write_text("# 看图\n\n输入类型：local-image\n\n## 目标\n检查截图\n", encoding="utf-8")
        img_cand = self.plan("candidates", "--full", env=env)
        self.assertEqual([(x["entry"], x["harness"]) for x in img_cand["candidates"]],
                         [("headless", "codex"), ("headless", "codex")])
        self.assertIn("codex exec -i", img_cand["candidates"][0]["input"]["delivery"]["method"])

    def test_session_and_image_evidence(self):
        self.install_omp({"models": [{"selector": "demo/m", "input": ["text", "image"]}]})
        session = self.brief.parent / "session.json"
        native = {"entry": "native", "harness": "codex", "launch": "spawn", "completion": "wait",
                  "models": [{"id": "m"}]}
        def write(*entries):
            session.write_text(json.dumps({"scope": str(self.project), "entries": entries}))
        write(native)
        args = ["--session", str(session)]
        blocked = self.plan("candidates", *args, ok=False)
        self.assertEqual(blocked["alternatives"][0]["entry"], "native")
        self.plan("candidates", *args, "--harness", "codex", ok=False)
        self.plan("candidates", *args, "--named", "native", "codex", "--model", "m")
        self.plan("select", "--select", "native", "codex", "--model", "m", "--reason", "native")
        self.brief.write_text("# image\n输入类型：local-image\n")
        head = {"entry": "headless", "harness": "omp", "launch": "run", "completion": "wait"}
        write(head, native)
        self.plan("candidates", *args, ok=False)
        head["local_image"] = {"method": "read", "source": "fixture"}
        write(head, native)
        self.plan("candidates", *args)
        write(head)
        self.plan("select", "--select", "headless", "omp", "--model", "demo/m", "--reason", "x", ok=False)

    def test_selection_context_and_stale_plan(self):
        self.install_omp({"models": [{"selector": "demo/m", "input": ["text"], "thinking": ["high"]}]})
        out = self.brief.parent / "saved.json"
        args = ["--select", "headless", "omp", "--model", "demo/m", "--reason", "x", "--out", str(out)]
        self.plan("candidates", "--named", "headless", "omp", "--model", "demo/m", "--variant", "high")
        p = self.plan("select", *args)["plan"]
        self.assertEqual((p["variant"], p["source"]["kind"]), ("high", "named"))
        self.assertEqual(self.py("plan.py", "pool", "-j", "1", str(out)).returncode, 0)
        self.plan("select", *args, "--variant", "low", ok=False)
        self.assertTrue(out.exists())
        self.assertNotEqual(self.py("plan.py", "pool", "-j", "1", str(out)).returncode, 0)
        self.plan("candidates", "--named", "headless", "omp", "--model", "demo/m", "--variant", "high")
        fresh = out.with_name("fresh.json")
        self.plan("select", *args[:-1], str(fresh))
        self.assertNotEqual(self.py("plan.py", "pool", "-j", "1", str(out)).returncode, 0)
        self.assertEqual(self.py("plan.py", "pool", "-j", "1", str(fresh)).returncode, 0)
        self.brief.write_text("# changed\n")
        self.assertNotEqual(self.py("plan.py", "pool", "-j", "1", str(fresh)).returncode, 0)
        self.plan("select", *args, ok=False)

    def test_catalog_age_and_scope(self):
        self.install_omp({"models": [{"selector": "demo/old", "input": ["text"]}]})
        self.install_pi("touch pi-probed; exit 1")
        self.plan("candidates", "--harness", "omp")
        self.assertFalse((self.project / "pi-probed").exists())
        path = self.brief.parent / "catalog.json"
        os.utime(path, (1, 1))
        self.install_omp({"models": [{"selector": "demo/new", "input": ["text"]}]})
        r = self.plan("candidates", "--harness", "omp", "--max-age", "1", "--full")
        self.assertEqual(r["candidates"][0]["model"], "demo/new")
        bundle = json.loads(path.read_text())
        bundle["harnesses"]["omp"]["observed_at"] = "2000-01-01T00:00:00+00:00"
        path.write_text(json.dumps(bundle))
        self.install_omp({"models": [{"selector": "demo/latest", "input": ["text"]}]})
        changed = self.plan("select", "--select", "headless", "omp", "--model", "demo/latest",
                            "--reason", "test", ok=False)
        self.assertIn("候选能力", changed["error"])

    def test_headless_atomic_clean_session_dir_and_stall_detection(self):
        fake_pi = self.bin / "pi"
        # 1) 验证漏删旧 .exit 不会触发假阳性早退，同时验证 --stall 2s 检出假死
        fake_pi.write_text("#!/bin/sh\nsleep 15\nexit 1\n", encoding="utf-8")
        fake_pi.chmod(0o755)
        (self.project / ".dispatch/t1.exit").write_text("0\n", encoding="utf-8")

        bg = subprocess.Popen(["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "t1", "demo/m"],
                              cwd=self.project, env=self.env)
        time.sleep(0.3)
        w = subprocess.run(["/bin/sh", str(SCRIPTS / "headless.sh"), "wait", "t1", "8", "2"],
                           cwd=self.project, env=self.env, text=True, capture_output=True)
        subprocess.run(["/bin/sh", str(SCRIPTS / "headless.sh"), "stop", "t1"], cwd=self.project, env=self.env)
        bg.wait(timeout=5)
        self.assertEqual(w.returncode, 5, w.stdout + w.stderr)
        self.assertIn("stalled", w.stdout)

        # 2) 验证 task 路径穿越拒绝 + --session-dir + --json 透传
        bad = subprocess.run(["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "../evil", "demo/m"],
                             cwd=self.project, env=self.env, text=True, capture_output=True)
        self.assertEqual(bad.returncode, 64)

        fake_omp = self.bin / "omp"
        fake_omp.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
        fake_omp.chmod(0o755)
        r = subprocess.run(["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "--harness", "omp",
                            "--thinking", "high", "--json", "sub1", "zhipu/glm-5.4", "-c"],
                           cwd=self.project, env=self.env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = (self.project / ".dispatch/sub1.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(argv[:7], [
            "-p", "--session-dir", str(self.project / ".dispatch/sessions/sub1"),
            "--mode", "json", "-c", "--model",
        ])

        # 4) 验证 codex 无头启动、--image（含空格路径）、thread_id 落盘、-c 精准 resume 与用量解析
        argv_dump = self.project / "codex-argv.txt"
        fake_codex = self.bin / "codex"
        fake_codex.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$@" > "{argv_dump}"\n'
            'echo \'{"type":"thread.started","thread_id":"019d-test-sid"}\'\n'
            'echo \'{"type":"item.started","item":{"id":"i1","type":"command_execution"}}\'\n'
            'echo \'{"type":"item.completed","item":{"id":"i1","type":"command_execution"}}\'\n'
            'echo \'{"type":"item.completed","item":{"id":"i2","type":"file_change"}}\'\n'
            'echo \'{"type":"item.completed","item":{"id":"i3","type":"agent_message"}}\'\n'
            'echo \'{"type":"turn.completed","usage":{"input_tokens":12500,"cached_input_tokens":4000,"output_tokens":350}}\'\n',
            encoding="utf-8",
        )
        fake_codex.chmod(0o755)

        # pi 不接受 --image
        bad_img = subprocess.run(
            ["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "--harness", "pi", "--image", "/tmp/a.png", "badimg", "demo/m"],
            cwd=self.project, env=self.env, text=True, capture_output=True,
        )
        self.assertEqual(bad_img.returncode, 64)

        r_cx = subprocess.run(
            ["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "--harness", "codex",
             "--thinking", "high", "--json", "--image", "/tmp/shot one.png", "--image", "/tmp/shot2.png",
             "cx1", "gpt-6.3-astra"],
            cwd=self.project, env=self.env, text=True, capture_output=True,
        )
        self.assertEqual(r_cx.returncode, 0, r_cx.stderr)
        cx_argv = argv_dump.read_text(encoding="utf-8").splitlines()
        self.assertEqual(cx_argv[:-1], [
            "exec", "--approve-for-me", "--skip-git-repo-check",
            "-m", "gpt-6.3-astra", "-c", "model_reasoning_effort=high",
            "--json", "-i", "/tmp/shot one.png", "-i", "/tmp/shot2.png", "--",
        ])
        self.assertTrue(cx_argv[-1].startswith("读 "))
        self.assertEqual((self.project / ".dispatch/cx1.session").read_text(encoding="utf-8").strip(), "019d-test-sid")

        # gate.py usage 解析 codex exec --json（input 已含 cached，不重复叠加）
        u_cx = self.py("gate.py", "usage", "--log", str(self.project / ".dispatch/cx1.log"))
        self.assertEqual(u_cx.returncode, 0, u_cx.stderr)
        ud_cx = json.loads(u_cx.stdout)
        self.assertEqual(ud_cx["format"], "codex-exec-json")
        self.assertEqual(ud_cx["session_id"], "019d-test-sid")
        self.assertEqual((ud_cx["turns"], ud_cx["tool_calls"]), (1, 2))
        self.assertEqual(ud_cx["usage"], {"input": 12500, "output": 350, "cache_read": 4000, "cache_write": 0, "total": 12850})

        # -c 返工续接读取 .session 走 codex exec resume ... -- <sid> <prompt>（不用 --last，且 --image 不吞位置参数）
        r_cx_cont = subprocess.run(
            ["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "--harness", "codex",
             "--thinking", "high", "--json", "--image", "/tmp/retry.png", "cx1", "gpt-6.3-astra", "-c"],
            cwd=self.project, env=self.env, text=True, capture_output=True,
        )
        self.assertEqual(r_cx_cont.returncode, 0, r_cx_cont.stderr)
        cx_cont_argv = argv_dump.read_text(encoding="utf-8").splitlines()
        self.assertEqual(cx_cont_argv[:-1], [
            "exec", "resume", "--skip-git-repo-check",
            "-m", "gpt-6.3-astra", "-c", "model_reasoning_effort=high",
            "--json", "-i", "/tmp/retry.png", "--", "019d-test-sid",
        ])
        self.assertTrue(cx_cont_argv[-1].startswith("读 "))

        # 缺失 session id 时 -c 直接报错拒绝（不降级 --last）
        bad_resume = subprocess.run(
            ["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "--harness", "codex", "cx_missing", "gpt-6.3-astra", "-c"],
            cwd=self.project, env=self.env, text=True, capture_output=True,
        )
        self.assertEqual(bad_resume.returncode, 64)

        # 5) 验证进程组收尾：派生孙进程在 stop 时一并结束，无残留
        marker = str(self.project / "gc-marker")
        fake_pi.write_text(f'#!/bin/sh\nperl -e "sleep 300" "{marker}" &\nperl -e "sleep 300" "{marker}"\n', encoding="utf-8")
        fake_pi.chmod(0o755)
        bg2 = subprocess.Popen(["/bin/sh", str(SCRIPTS / "headless.sh"), "run", "pg1", "demo/m"],
                               cwd=self.project, env=self.env)
        time.sleep(0.5)
        st = subprocess.run(["/bin/sh", str(SCRIPTS / "headless.sh"), "stop", "pg1"],
                            cwd=self.project, env=self.env, text=True, capture_output=True)
        bg2.wait(timeout=5)
        self.assertEqual((st.returncode, st.stdout.strip()), (0, "stopped"))
        left = subprocess.run(["pgrep", "-f", marker], capture_output=True)
        self.assertNotEqual(left.returncode, 0, "进程组收尾后仍有孙进程残留")

    def test_gate_snapshot_dirty_tamper_report_verify_and_usage(self):
        init_git(self.project)
        # 用户已有未提交改动 README.md
        (self.project / "README.md").write_text("# Demo\nuser local edit\n", encoding="utf-8")
        base = self.project / ".dispatch/edit.baseline.json"
        self.assertEqual(self.py("gate.py", "snapshot", "--root", str(self.project), "--out", str(base)).returncode, 0)

        # 1) 报告缺失 -> rc=2
        g_miss = self.py("gate.py", "check", "--root", str(self.project), "--brief", str(self.brief), "--baseline", str(base))
        self.assertEqual(g_miss.returncode, 2)

        # 2) 写报告但越界二次篡改基线已脏的 README.md -> rc=3
        time.sleep(0.05)
        (self.project / "src/a.py").write_text("def add(x, y):\n    return x + y  # ok\n", encoding="utf-8")
        (self.project / "README.md").write_text("# Demo\nTAMPERED\n", encoding="utf-8")
        (self.project / ".dispatch/edit-report.md").write_text("完成了更新\n改动文件：src/a.py\n验收结果：通过\n", encoding="utf-8")
        g_out = self.py("gate.py", "check", "--root", str(self.project), "--brief", str(self.brief), "--baseline", str(base))
        self.assertEqual(g_out.returncode, 3, g_out.stdout)
        self.assertEqual(json.loads(g_out.stdout)["outside"], ["README.md"])

        # 3) 还原 README.md，但代码实际有 bug（报告自述通过） -> rc=4
        (self.project / "README.md").write_text("# Demo\nuser local edit\n", encoding="utf-8")
        (self.project / "src/a.py").write_text("def add(x, y):\n    return x - y\n", encoding="utf-8")
        g_fail = self.py("gate.py", "check", "--root", str(self.project), "--brief", str(self.brief), "--baseline", str(base))
        self.assertEqual(g_fail.returncode, 4, g_fail.stdout)

        # 4) 修复代码 -> rc=0 PASS
        (self.project / "src/a.py").write_text("def add(x, y):\n    return x + y  # fixed\n", encoding="utf-8")
        g_ok = self.py("gate.py", "check", "--root", str(self.project), "--brief", str(self.brief), "--baseline", str(base))
        self.assertEqual(g_ok.returncode, 0, g_ok.stdout)
        self.assertEqual(json.loads(g_ok.stdout)["status"], "PASS")

        # 5) usage 解析 pi/omp JSON 日志
        log = self.project / ".dispatch/run.log"
        log.write_text("\n".join([
            json.dumps({"type": "tool_execution_start", "toolName": "read"}),
            json.dumps({"type": "message_end", "message": {
                "id": "m1", "role": "assistant", "model": "zhipu/glm-5.4",
                "usage": {"input": 100, "output": 40, "cacheRead": 500, "cacheWrite": 20, "cost": {"total": 0.0012}}
            }}),
        ]) + "\n", encoding="utf-8")
        u = self.py("gate.py", "usage", "--log", str(log))
        self.assertEqual(u.returncode, 0, u.stderr)
        ud = json.loads(u.stdout)
        self.assertEqual((ud["model"], ud["tool_calls"], ud["usage"]["output"]), ("zhipu/glm-5.4", 1, 40))
        self.assertAlmostEqual(ud["cost_usd"], 0.0012)

    def test_worktree_pool_isolation_merge_and_reject_outside(self):
        init_git(self.project)
        # 用户主工作树有未提交改动
        (self.project / "README.md").write_text("# Demo\nuser uncommitted\n", encoding="utf-8")

        c_a = self.py("worktree.py", "create", "--root", str(self.project), "--task", "sub-a")
        c_b = self.py("worktree.py", "create", "--root", str(self.project), "--task", "sub-b")
        self.assertEqual((c_a.returncode, c_b.returncode), (0, 0), c_a.stderr + c_b.stderr)
        wt_a = Path(json.loads(c_a.stdout)["worktree"])
        wt_b = Path(json.loads(c_b.stdout)["worktree"])

        # Worker A 修改 src/a.py 并新增 src/a_extra.py
        (wt_a / "src/a.py").write_text("def add(x, y):\n    return x + y + 0\n", encoding="utf-8")
        (wt_a / "src/a_extra.py").write_text("X = 1\n", encoding="utf-8")
        # Worker B 越界修改 src/a.py
        (wt_b / "src/a.py").write_text("CORRUPTED\n", encoding="utf-8")

        m_b = self.py("worktree.py", "merge", "--root", str(self.project), "--task", "sub-b", "--allow", "src/b.py")
        self.assertEqual(m_b.returncode, 3, m_b.stdout)

        m_a = self.py("worktree.py", "merge", "--root", str(self.project), "--task", "sub-a", "--allow", "src/a*")
        self.assertEqual(m_a.returncode, 0, m_a.stdout + m_a.stderr)

        self.assertEqual(self.py("worktree.py", "cleanup", "--root", str(self.project), "--task", "sub-a").returncode, 0)
        self.assertEqual(self.py("worktree.py", "cleanup", "--root", str(self.project), "--task", "sub-b").returncode, 0)

        self.assertIn("return x + y + 0", (self.project / "src/a.py").read_text(encoding="utf-8"))
        self.assertTrue((self.project / "src/a_extra.py").exists())
        self.assertIn("user uncommitted", (self.project / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DispatchSuite)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    if not res.wasSuccessful():
        raise SystemExit(1)
    print("test_dispatch: ok")
