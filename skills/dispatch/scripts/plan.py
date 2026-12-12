#!/usr/bin/env python3
"""dispatch 选型与池调度：合并候选列举、计划定稿与 worker 池队列，免手写 CLI session.json。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from discover import HARNESSES, discover_catalog
from pair_config import selection_source


def read_task(path: Path) -> tuple[Path, str, str]:
    brief = path.resolve()
    cwd = Path.cwd().resolve()
    if brief.parent not in (cwd / ".dispatch", cwd / ".farm") or not brief.name.endswith("-brief.md"):
        raise ValueError("请使用项目中的 .dispatch/<task>-brief.md")
    lines = brief.read_text(encoding="utf-8").split("\n")
    heading = lines[0]
    if not heading.startswith("# ") or not heading[2:].strip():
        raise ValueError("任务标题不能为空")
    inputs = []
    for line in lines[1:]:
        if not line.strip():
            continue
        if not line.startswith("输入类型："):
            break
        inputs.append(line.removeprefix("输入类型：").strip())
    if inputs and inputs not in (["text"], ["local-image"]):
        raise ValueError("brief 应声明一项输入类型：text 或 local-image")
    return brief, heading[2:].strip(), inputs[0] if inputs else "text"


def detect_mux() -> str:
    if os.environ.get("HERDR_ENV") == "1" and shutil.which("herdr"):
        return "herdr"
    if os.environ.get("HC_TERMINAL_ID") and shutil.which("hc"):
        return "herdr-app"
    if os.environ.get("TMUX") and shutil.which("tmux"):
        return "tmux"
    return "none"


def default_cli_entries(mux: str) -> list[dict]:
    entries = [
        {
            "entry": "headless",
            "harness": "pi",
            "launch": "headless.sh run",
            "completion": "headless.sh wait",
            "variant_input": "--thinking <level>",
        },
        {
            "entry": "headless",
            "harness": "omp",
            "launch": "headless.sh run --harness omp",
            "completion": "headless.sh wait",
            "variant_input": "--thinking <level>",
        },
    ]
    pane_launch = (
        "hc run --bg + hc send --wait" if mux == "herdr-app"
        else ("herdr agent start + herdr agent prompt" if mux == "herdr" else "")
    )
    pane_completion = (
        "hc wait" if mux == "herdr-app"
        else ("herdr agent prompt --wait (idle/done)" if mux == "herdr" else "")
    )
    pane_variants = {
        "pi": "--thinking <level>",
        "omp": "--thinking <level>",
        "codex": "-c model_reasoning_effort=<level>",
        "grok": None,
    }
    for harness in ("pi", "omp", "codex", "grok"):
        if mux in ("herdr", "herdr-app"):
            row = {
                "entry": "herdr-pane",
                "harness": harness,
                "launch": pane_launch,
                "completion": pane_completion,
            }
            if pane_variants[harness]:
                row["variant_input"] = pane_variants[harness]
            entries.append(row)
        else:
            entries.append({
                "entry": "herdr-pane",
                "harness": harness,
                "error": "当前会话没有可见 Herdr pane",
            })
    return entries


def load_entries(session_path: Path | None, mux: str) -> list[dict]:
    if session_path is None:
        return default_cli_entries(mux)
    session = json.loads(session_path.read_text(encoding="utf-8"))
    if session.get("scope") != str(Path.cwd().resolve()):
        raise ValueError("会话能力来自其他项目，请重新核对")
    if not isinstance(session.get("entries"), list):
        raise ValueError("entries 应为入口列表")
    return session["entries"]


def entry_catalog(row: dict, entry: str, harness: str, bundle: dict | None) -> dict:
    if row.get("error"):
        raise ValueError(row["error"])
    for field, label in (("launch", "启动"), ("completion", "完成信号")):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("缺少" + label)
    if entry == "native" or (entry, harness) == ("herdr-pane", "claude"):
        return row
    cli_entries = {"herdr-pane": ("pi", "omp", "codex", "grok"), "headless": ("pi", "omp")}
    if harness not in cli_entries.get(entry, ()):
        raise ValueError("不支持该运行位置")
    if not bundle or harness not in bundle.get("harnesses", {}):
        raise ValueError("缺少目录清单，请先运行 discover.py 或加 --refresh")
    catalog = bundle["harnesses"][harness]
    if catalog.get("scope") != str(Path.cwd().resolve()):
        raise ValueError("请在当前项目刷新 discover.py 清单")
    if catalog.get("error"):
        raise ValueError(catalog["error"])
    return catalog


def input_evidence(model: dict, row: dict, input_type: str, catalog: dict) -> dict:
    if input_type == "text":
        capability = {"status": "supported", "basis": "protocol", "source": "文本 worker 接口"}
        delivery = catalog.get("delivery", {}).get("text", {"method": "读取 brief", "source": "dispatch brief 协议"})
    else:
        capability = {"status": "unknown", "basis": "catalog", "source": "目录未声明图片输入"}
        delivery = row.get("local_image") or {}
    capability = model.get("inputs", {}).get(input_type, capability)
    verified = row.get("verified_inputs", {}).get(model["id"], {}).get(input_type)
    if verified and verified.get("method") == delivery.get("method") and verified.get("source"):
        capability = {"basis": "verified", "source": verified["source"], "status": verified["status"]}
    status = capability["status"]
    if status != "supported" or not str(capability.get("source") or "").strip():
        label = "不支持" if status == "unsupported" else "能力未知"
        raise ValueError(f"{input_type} {label}（{capability.get('source') or '缺少证据来源'}）")
    if not all(isinstance(delivery.get(k), str) and delivery[k].strip() for k in ("method", "source")):
        raise ValueError(f"缺少入口取得 {input_type} 材料的方法或证据来源")
    return {"type": input_type, "capability": capability, "delivery": delivery}


def candidates_for(row: dict, args: argparse.Namespace, source: dict, input_type: str,
                   excluded: list[dict], bundle: dict | None) -> list[dict]:
    entry, harness = row["entry"], row["harness"]
    if not isinstance(harness, str) or not harness.strip():
        raise ValueError("缺少 harness 名称")
    if args.harness and harness != args.harness:
        raise ValueError(f"筛选 harness={args.harness}")
    variant = args.variant
    fixed_model = None
    if args.named and [entry, harness] != args.named:
        raise ValueError("本次点名 " + " ".join(args.named))
    if "worker" in source:
        backend, sep, reference = source["worker"].partition(":")
        fixed_model, marker, level = reference.partition("#")
        if not sep or not backend or not fixed_model or (marker and not level):
            raise ValueError(f"固定映射格式错误：{source['worker']}")
        if backend != harness or (backend == "opencode" and entry != "native") or (
                backend in ("pi", "omp", "codex", "grok") and entry == "native"):
            raise ValueError(f"固定映射要求 {source['worker']} 对应的入口")
        if level and variant and variant != level:
            raise ValueError(f"固定档位 {level} 与所需档位 {variant} 冲突")
        variant = level or variant
    if args.pane and entry != "herdr-pane":
        raise ValueError("需要可见 Herdr pane")

    catalog = entry_catalog(row, entry, harness, bundle)
    models = catalog["models"]
    if fixed_model:
        ids = {m["id"] for m in models}
        if fixed_model not in ids and harness in ("pi", "omp") and "/" not in fixed_model:
            matches = [mid for mid in ids if mid.rpartition("/")[2] == fixed_model]
            if not matches:
                matches = [mid for mid in ids if fixed_model.casefold() in mid.casefold()]
            if len(matches) > 1:
                label = "Pi" if harness == "pi" else "OMP"
                raise ValueError(f"{label} 固定简称 {fixed_model} 匹配多个模型：{', '.join(sorted(matches))}")
            if matches:
                fixed_model = matches[0]
        if fixed_model not in ids:
            raise ValueError(f"目录中没有固定模型：{fixed_model}")
        if args.model and args.model != fixed_model:
            raise ValueError(f"固定模型 {fixed_model} 与所选模型 {args.model} 冲突")

    variant_input = row.get("variant_input")
    if variant and not (isinstance(variant_input, str) and variant_input.strip()):
        raise ValueError("缺少启动时指定档位的方法")

    choices = []
    requested_model = fixed_model or args.model
    matched_model = False
    input_rejected = False
    for model in models:
        model_id = model["id"]
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("缺少完整模型 ID")
        if requested_model and requested_model != model_id:
            continue
        matched_model = True
        levels = model.get("thinking_levels")
        if levels is not None and not isinstance(levels, list):
            raise ValueError("档位清单格式错误")
        if variant and variant not in (levels or []):
            continue
        try:
            evidence = input_evidence(model, row, input_type, catalog)
        except ValueError as error:
            excluded.append({"entry": entry, "harness": harness, "model": model_id, "error": str(error)})
            input_rejected = True
            continue
        choices.append({
            "input": evidence,
            "entry": entry,
            "harness": harness,
            "model": model_id,
            "cost": model.get("cost"),
            "thinking_levels": levels,
            "variant": variant,
            "variant_input": variant_input,
            "launch": row["launch"],
            "completion": row["completion"],
        })
    if not choices and not input_rejected:
        if matched_model:
            raise ValueError(f"匹配的模型未公布档位 {variant}")
        raise ValueError(f"目录中没有指定的模型：{args.model}" if args.model else "模型目录为空")
    return choices


def compact_groups(choices: list[dict]) -> list[dict]:
    """将 entry 级重复元数据提升到分组头，大幅压缩输出 token。"""
    grouped: dict[tuple[str, str], dict] = {}
    for c in choices:
        key = (c["entry"], c["harness"])
        if key not in grouped:
            grouped[key] = {
                "entry": c["entry"],
                "harness": c["harness"],
                "launch": c["launch"],
                "completion": c["completion"],
                "variant_input": c["variant_input"],
                "delivery": c["input"]["delivery"],
                "models": [],
            }
        entry_m = c["model"]
        tags = []
        cost = c.get("cost")
        if isinstance(cost, dict) and cost.get("input") is not None:
            tags.append(f"${cost['input']}/{cost['output']}")
        if c.get("variant"):
            tags.append(f"variant={c['variant']}")
        elif c.get("thinking_levels"):
            tags.append(f"th:{len(c['thinking_levels'])}")
        grouped[key]["models"].append(f"{entry_m} ({','.join(tags)})" if tags else entry_m)
    return list(grouped.values())


def load_catalog_bundle(refresh: bool, max_age: int) -> dict | None:
    cwd = Path.cwd().resolve()
    cat_file = cwd / ".dispatch/catalog.json"
    if refresh or not cat_file.exists():
        return discover_catalog(cwd, max_age=0 if refresh else max_age)
    try:
        return json.loads(cat_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cmd_plan(args: argparse.Namespace, is_select: bool) -> int:
    try:
        brief, task, input_type = read_task(args.brief)
        mux = args.mux or detect_mux()
        entries = load_entries(args.session, mux)
        if args.named is not None and len(args.named) not in (0, 2):
            raise ValueError("--named 可单独使用，或给出 ENTRY HARNESS")
        if args.named is not None and not args.model:
            raise ValueError("本次点名组合需要 --model 完整模型 ID")
        source = selection_source(args.orchestrator, args.named)
        needs_cli = any(
            isinstance(r, dict) and r.get("entry") != "native" and not (r.get("entry") == "herdr-pane" and r.get("harness") == "claude")
            for r in entries
        )
        bundle = load_catalog_bundle(args.refresh, args.max_age) if needs_cli else None

        choices, excluded = [], []
        for row in entries:
            try:
                choices.extend(candidates_for(row, args, source, input_type, excluded, bundle))
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                excluded.append({
                    "entry": row.get("entry") if isinstance(row, dict) else None,
                    "harness": row.get("harness") if isinstance(row, dict) else None,
                    "error": str(error),
                })

        if is_select:
            if not args.model or not (args.reason or "").strip():
                raise ValueError("选择计划需要完整模型 ID 和理由")
            result: dict = {"task": task, "brief": str(brief), "source": source, "excluded": excluded}
            if not choices:
                result["error"] = "当前会话没有合格入口，请核对 excluded 中的原因"
            else:
                selected = [c for c in choices if [c["entry"], c["harness"]] == args.select]
                if len(selected) != 1:
                    result["error"] = "指定组合未唯一匹配当前候选"
                else:
                    result["plan"] = {
                        **selected[0],
                        "brief": str(brief),
                        "task": task,
                        "source": source,
                        "reason": args.reason,
                        "location": str(Path.cwd().resolve()),
                    }
            out_text = json.dumps(result, ensure_ascii=False, indent=2)
            if args.out and "plan" in result:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(out_text + "\n", encoding="utf-8")
            print(out_text)
            return int("error" in result)

        # candidates 模式：默认输出紧凑分组，--full 才展开明细
        result = {
            "task": task,
            "brief": str(brief),
            "input_type": input_type,
            "source": source,
            "groups": compact_groups(choices),
            "excluded": excluded,
        }
        if args.full:
            result["candidates"] = choices
        if not choices:
            if args.named is not None or "worker" in source:
                requested = " ".join([*args.named, args.model]) if args.named is not None else source["worker"]
                detail = "请核对 excluded 中各入口的原因" if excluded else "会话清单没有入口"
                result["error"] = f"{requested} 无合格入口：{detail}，等待用户选择"
            else:
                result["error"] = "当前会话没有合格入口，请核对模型目录、启动工具和完成信号"
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int("error" in result)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"无法生成派发计划：{error}", file=os.sys.stderr)
        return 1


def is_git_repo(path: Path) -> bool:
    p = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True, text=True)
    return p.returncode == 0 and p.stdout.strip() == "true"


def cmd_pool(args: argparse.Namespace) -> int:
    if args.j < 1:
        print("并发上限至少为 1", file=os.sys.stderr)
        return 2
    cwd = Path.cwd().resolve()
    queue = []
    briefs = set()
    try:
        for path in args.selections:
            result = json.loads(path.read_text(encoding="utf-8"))
            if "error" in result or not result.get("plan"):
                raise ValueError(f"{path} 缺少已选定的计划")
            plan = result["plan"]
            if plan["location"] != str(cwd) or plan["brief"] in briefs:
                raise ValueError(f"{path} 的项目不匹配或 brief 重复")
            briefs.add(plan["brief"])
            queue.append(plan)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"无法生成派发队列：{error}", file=os.sys.stderr)
        return 1

    active = {str(path.resolve()) for path in args.active}
    passed = {str(path.resolve()) for path in args.passed}
    if (active | passed) - briefs or active & passed or len(active) > args.j:
        print("请核对池中 brief 的状态与并发上限", file=os.sys.stderr)
        return 2

    git_ok = is_git_repo(cwd)
    effective_j = args.j if (git_ok or args.shared) else 1
    isolation = "worktree" if (len(queue) >= 2 and effective_j >= 2 and git_ok and not args.shared) else "shared"
    pending = [plan for plan in queue if plan["brief"] not in active | passed]
    print(json.dumps({
        "max_active": min(effective_j, len(queue)),
        "isolation": isolation,
        "is_git_repo": git_ok,
        "queue": queue,
        "ready": pending[:max(0, effective_j - len(active))],
    }, indent=2, ensure_ascii=False))
    return 0


def add_common_plan_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("brief", type=Path)
    p.add_argument("--session", type=Path, help="可选：自定义/原生入口清单；省略时自动使用当前 CLI 入口")
    p.add_argument("--mux", choices=["herdr", "herdr-app", "tmux", "none"])
    p.add_argument("--orchestrator", metavar="HOST:MODEL")
    p.add_argument("--named", nargs="*", metavar="ENTRY/HARNESS")
    p.add_argument("--harness", choices=list(HARNESSES) + ["claude", "opencode"])
    p.add_argument("--pane", action="store_true")
    p.add_argument("--model")
    p.add_argument("--variant")
    p.add_argument("--refresh", action="store_true", help="强制刷新 .dispatch/catalog.json")
    p.add_argument("--max-age", type=int, default=3600, help="自动复用未过期目录的秒数（默认 3600）")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cand = sub.add_parser("candidates", help="列出符合约束的紧凑分组候选")
    add_common_plan_args(p_cand)
    p_cand.add_argument("--full", action="store_true")

    p_sel = sub.add_parser("select", help="锁定唯一入口、模型与理由并输出/保存 plan JSON")
    add_common_plan_args(p_sel)
    p_sel.add_argument("--select", nargs=2, required=True, metavar=("ENTRY", "HARNESS"))
    p_sel.add_argument("--reason", required=True)
    p_sel.add_argument("--out", type=Path, help="将完整选型 JSON 写入文件")

    p_pool = sub.add_parser("pool", help="生成 k≥2 的并发池队列与隔离策略")
    p_pool.add_argument("-j", type=int, required=True, metavar="N")
    p_pool.add_argument("--shared", action="store_true", help="显式关闭 worktree 隔离，回退共享工作树")
    p_pool.add_argument("--active", action="append", default=[], type=Path)
    p_pool.add_argument("--passed", action="append", default=[], type=Path)
    p_pool.add_argument("selections", nargs="+", type=Path)

    args = parser.parse_args()
    if args.cmd == "candidates":
        return cmd_plan(args, is_select=False)
    if args.cmd == "select":
        return cmd_plan(args, is_select=True)
    return cmd_pool(args)


if __name__ == "__main__":
    raise SystemExit(main())
