"""重放 95d8f27 的入口选择。stdout 为 TSV，所有运行文件写入临时项目。"""

import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PLANNER = Path(__file__).resolve().parents[3] / "skills/dispatch/scripts/plan.py"
BARE = "gpt-6.3-astra"
QUALIFIED = "openai-codex/" + BARE


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def planner(command, *args):
    proc = subprocess.run(
        [sys.executable, "-B", str(PLANNER), command, str(brief), *args],
        cwd=root,
        check=False,
        env=sandbox,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if proc.returncode not in (0, 1) or not proc.stdout:
        raise RuntimeError(proc.stderr)
    return proc.returncode, json.loads(proc.stdout)


def model(name, img="supported"):
    return {
        "id": name,
        "thinking_levels": ["high"],
        "inputs": {"local-image": {"status": img, "source": "fixture"}},
    }


def label(c):
    return c["entry"] + "/" + c["harness"]


def prepare(
    mux="herdr-app",
    session="auto",
    pair=None,
    image=False,
    empty=False,
    amb=False,
    unknown=False,
    delivery=False,
):
    brief.write_text("# edit\n输入类型：" + ("local-image" if image else "text") + "\n")
    (root / "pairs").write_text(("* = " + pair + "\n") if pair else "")
    db = {"scope": str(root), "harnesses": {}}
    for h in ["pi", "omp", "codex"]:
        if h == "codex":
            models = [model(BARE)]
        elif empty:
            models = []
        else:
            models = [model(QUALIFIED, "unknown" if unknown else "supported")]
        if amb and h == "omp":
            models.append(model("other/" + BARE))
        db["harnesses"][h] = {"scope": str(root), "models": models}
    save(d / "catalog.json", db)
    args = ["--mux", mux, "--orchestrator", "host:m", "--variant", "high"]
    if session != "auto":
        native = {
            "entry": "native",
            "harness": "codex",
            "launch": "spawn_agent",
            "completion": "wait_agent",
            "variant_input": "reasoning_effort",
            "models": [model(BARE)],
        }
        head = {
            "entry": "headless",
            "harness": "omp",
            "launch": "headless.sh run --harness omp",
            "completion": "headless.sh wait",
            "variant_input": "--thinking",
        }
        pane = {
            "entry": "herdr-pane",
            "harness": "omp",
            "launch": "hc run",
            "completion": "hc wait",
            "variant_input": "--thinking",
        }
        if delivery:
            head["local_image"] = {"method": "read", "source": "fixture"}
        pane["local_image"] = {"method": "read", "source": "fixture"}
        entries = {
            "mixed": [native, head, pane],
            "native": [native],
            "image": [head, pane],
        }[session]
        save(d / "session.json", {"scope": str(root), "entries": entries})
        args += ["--session", str(d / "session.json")]
    return args


def policy(candidates, mode, target, explicit, soft):
    if mode == "sort":
        return sorted(candidates, key=lambda c: c["entry"] != "headless"), "current"
    if mode == "baseline" or explicit:
        return candidates, "current"
    if mode == "late":
        candidates = [c for c in candidates if c["model"] == target]
    if soft:
        candidates = [c for c in candidates if c["model"].split("/")[-1] == soft]
    heads = [c for c in candidates if c["entry"] == "headless"]
    if not heads:
        return [], "need-choice" if candidates else "no-match"
    if soft and len({c["model"] for c in heads}) > 1:
        return [], "ambiguous-id"
    return heads, "headless-first"


def trial(
    name,
    proposal="herdr-pane/codex",
    target=None,
    hard=(),
    explicit=False,
    soft=None,
    **kw,
):
    args = prepare(**kw) + list(hard)
    if target is None:
        target = BARE if proposal.endswith("codex") else QUALIFIED
    rc, data = planner("candidates", *args, "--full")
    candidates = data.get("candidates", [])
    flags = [] if "--model" in hard else ["--model", target]
    sel, chosen = planner(
        "select", *args, *flags, "--select", *proposal.split("/"), "--reason", "fixture"
    )

    def proposed(c):
        return label(c) == proposal and c["model"] == target

    if bool(candidates) != (rc == 0) or (sel == 0) != any(map(proposed, candidates)):
        raise ValueError(f"{name}: candidates / select 结果不一致")
    if sel == 0 and not proposed(chosen["plan"]):
        raise ValueError(f"{name}: 计划入口或模型不匹配")
    row = [name, proposal + "@" + target, rc, sel]
    for mode in ("baseline", "sort", "late", "early"):
        options, reason = policy(candidates, mode, target, explicit, soft)
        action = (
            "accept"
            if any(map(proposed, options))
            else ("reselect" if options else "pause")
        )
        row.append(action)
    writer.writerow(
        [*row, reason, ",".join(label(c) + "@" + c["model"] for c in options) or "-"]
    )


def scenarios():
    for mux in ("none", "tmux", "herdr", "herdr-app"):
        trial(mux, mux=mux)
        trial(mux + "-head", "headless/omp", mux=mux)
    trial("pane-same-model", "herdr-pane/omp")
    trial("pane-pi", "herdr-pane/pi")
    trial("soft-name", soft=BARE)
    trial("ambiguous-name", soft=BARE, amb=True)
    trial("exact-bare", hard=["--named", "--model", BARE])
    trial("exact-full", "headless/pi", hard=["--named", "--model", QUALIFIED])
    trial("harness-omp", "herdr-pane/omp", hard=["--harness", "omp"])
    trial("harness-codex", hard=["--harness", "codex"], explicit=True)
    trial("want-pane", "herdr-pane/omp", hard=["--pane"], explicit=True)
    trial(
        "want-pane-none", "herdr-pane/omp", hard=["--pane"], explicit=True, mux="none"
    )
    trial(
        "named-pane",
        hard=["--named", "herdr-pane", "codex", "--model", BARE],
        explicit=True,
    )
    trial("no-head", empty=True)
    trial("no-candidates", empty=True, mux="none")
    trial("fixed-omp", "herdr-pane/omp", pair="omp:" + QUALIFIED + "#high")
    trial("fixed-codex", pair="codex:" + BARE + "#high")
    trial(
        "named-beats-pair",
        "headless/omp",
        hard=["--named", "headless", "omp", "--model", QUALIFIED],
        pair="codex:" + BARE,
    )
    trial("fixed-ambiguous", "headless/omp", amb=True, pair="omp:" + BARE)
    trial("native-mixed", "native/codex", session="mixed")
    trial("native-only", "native/codex", session="native")
    trial(
        "native-request",
        "native/codex",
        session="mixed",
        explicit=True,
        hard=["--named", "native", "codex", "--model", BARE],
    )
    trial("image-no-method", "headless/omp", image=True)
    trial("image-pane-only", "herdr-pane/omp", session="image", image=True)
    trial(
        "image-unknown",
        "headless/omp",
        session="image",
        image=True,
        unknown=True,
        delivery=True,
    )
    trial("image-head", "headless/omp", session="image", image=True, delivery=True)
    trial(
        "image-pane-both", "herdr-pane/omp", session="image", image=True, delivery=True
    )
    trial(
        "native-and-cli", "native/codex", session="mixed", hard=["--harness", "codex"]
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        d = root / ".dispatch"
        d.mkdir()
        brief = d / "edit-brief.md"
        sandbox = {
            "PATH": os.defpath,
            "HOME": str(root),
            "DISPATCH_PAIRS": str(root / "pairs"),
        }
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "case",
                "proposal",
                "candidate_rc",
                "select_rc",
                "baseline",
                "sort",
                "late",
                "early",
                "early_reason",
                "early_options",
            ]
        )
        scenarios()
