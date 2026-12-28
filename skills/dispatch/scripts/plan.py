#!/usr/bin/env python3
"""dispatch 选型与池调度：合并候选列举、计划定稿与 worker 池队列，免手写 CLI session.json。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4

from discover import HARNESSES, HEADLESS_HARNESSES, discover_catalog, save_atomic
from pair_config import selection_source


def is_gpt_model(model_id: str) -> bool:
    """识别 GPT / Codex 家族模型（默认走 codex 无头，不从 pi/omp 静默选取）。"""
    provider, sep, name = model_id.rpartition("/")
    lower_provider = provider.casefold() if sep else ""
    lower_name = name.casefold()
    return lower_provider == "openai-codex" or lower_name.startswith("gpt-")


def harness_explicitly_selected(harness: str, args: argparse.Namespace, source: dict) -> bool:
    if args.harness == harness:
        return True
    if args.named and len(args.named) == 2 and args.named[1] == harness:
        return True
    if "worker" in source and source["worker"].partition(":")[0] == harness:
        return True
    return False


def read_task(text: str) -> tuple[str, str]:
    lines = text.split("\n")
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
    return heading[2:].strip(), inputs[0] if inputs else "text"


def detect_mux() -> str:
    if os.environ.get("HERDR_ENV") == "1" and shutil.which("herdr"):
        return "herdr"
    if os.environ.get("HC_TERMINAL_ID") and shutil.which("hc"):
        return "herdr-app"
    if os.environ.get("TMUX") and shutil.which("tmux"):
        return "tmux"
    if os.environ.get("TERN_PANE") and os.environ.get("TERN_PANE_SOCKET") and shutil.which("tern"):
        return "tern"
    return "none"


PANE_ENTRIES = ("herdr-pane", "tern-pane")
PANE_COMMANDS = {
    "herdr": ("herdr agent start + herdr agent prompt", "herdr agent prompt --wait (idle/done)"),
    "herdr-app": ("hc run --bg + hc send --wait", "hc wait"),
    "tern": ("tern_pane.py run", "tern_pane.py wait (idle)"),
}


def pane_entry(mux: str) -> str:
    return "tern-pane" if mux == "tern" else "herdr-pane"


def default_cli_entries(mux: str) -> list[dict]:
    entries = [
        {
            "entry": "headless",
            "harness": "codex",
            "launch": "headless.sh run --harness codex",
            "completion": "headless.sh wait",
            "variant_input": "--thinking <level>",
            "local_image": {
                "method": "headless.sh run --harness codex --image <path>（转交 codex exec -i）",
                "source": "codex exec --help",
            },
        },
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
    pane_variants = {
        "codex": "-c model_reasoning_effort=<level>",
        "pi": "--thinking <level>",
        "omp": "--thinking <level>",
        "grok": None,
    }
    for harness in ("codex", "pi", "omp", "grok"):
        if mux in PANE_COMMANDS:
            pane_launch, pane_completion = PANE_COMMANDS[mux]
            row = {
                "entry": pane_entry(mux),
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
                "error": "当前会话没有可见的 Herdr 或 Tern 窗格",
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
    if entry == "native" or (entry in PANE_ENTRIES and harness == "claude"):
        return row
    cli_entries = {**dict.fromkeys(PANE_ENTRIES, ("codex", "pi", "omp", "grok")), "headless": HEADLESS_HARNESSES}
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
    variant = args.variant
    fixed_model = None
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
    allow_gpt_on_alt = harness not in ("pi", "omp") or harness_explicitly_selected(harness, args, source)
    gpt_filtered = 0
    for model in models:
        model_id = model["id"]
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("缺少完整模型 ID")
        if requested_model and requested_model != model_id:
            continue
        if args.model_name and model_id.rpartition("/")[2] != args.model_name:
            continue
        if not allow_gpt_on_alt and is_gpt_model(model_id):
            gpt_filtered += 1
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
        choice = {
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
        }
        if harness == "omp" and is_gpt_model(model_id):
            choice["seat_note"] = "OMP 公司席位（仅用于公司相关项目）"
        choices.append(choice)
    if gpt_filtered:
        hint = (
            "GPT 模型默认走 codex 无头；OMP 走公司席位额度，仅在明确指定 --harness omp 时启用"
            if harness == "omp"
            else "GPT 模型默认走 codex 无头；仅在明确指定 --harness pi 时从 pi 启用"
        )
        excluded.append({
            "entry": entry,
            "harness": harness,
            "filtered_gpt_models": gpt_filtered,
            "error": hint,
        })
    if not choices and not input_rejected:
        if gpt_filtered and not matched_model:
            return []
        if matched_model:
            raise ValueError(f"匹配的模型未公布档位 {variant}")
        raise ValueError(f"目录中没有指定的模型：{args.model or args.model_name}" if args.model or args.model_name else "模型目录为空")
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
        if c.get("seat_note"):
            tags.append("OMP公司席位")
        grouped[key]["models"].append(f"{entry_m} ({','.join(tags)})" if tags else entry_m)
    return list(grouped.values())


def requested_entry(args: argparse.Namespace, mux: str) -> str:
    if args.named:
        if args.pane and args.named[0] != pane_entry(mux):
            raise ValueError("--pane 与点名入口冲突")
        return args.named[0]
    if args.pane or args.harness in ("grok", "claude"):
        return pane_entry(mux)
    return "headless"


def host_facts(field: str) -> dict | None:
    try:
        preflight = subprocess.run(
            ["bash", str(Path(__file__).with_name("preflight.sh")), "--named"],
            capture_output=True, text=True, check=True, timeout=10)
        return json.loads(preflight.stdout)[field]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


def available_choices(args: argparse.Namespace, source: dict, input_type: str, mux: str,
                      entries: list[dict], excluded: list[dict]) -> tuple[list[dict], list[dict], str | None]:
    """先确定入口，再由 select 核对编排器提议的完整 ID。备选永不参与锁定。"""
    entry = requested_entry(args, mux)
    fixed = source.get("worker", "").partition(":")[0]
    required = {h for h in (args.harness, args.named[1] if args.named else None, fixed) if h}
    rows = []
    for row in entries:
        if not isinstance(row, dict) or not isinstance(row.get("harness"), str) or not row.get("entry"):
            excluded.append({"error": "会话入口缺少 entry 或 harness"})
        elif required and required != {row["harness"]}:
            excluded.append({"entry": row["entry"], "harness": row["harness"],
                             "error": "不符合指定的 harness 或固定映射"})
        else:
            rows.append(row)

    catalogs = {}

    def collect(batch: list[dict]) -> list[dict]:
        choices = []
        has_pane = any(r["entry"] in PANE_ENTRIES for r in batch)
        host_field = {"herdr-app": "herdrApp", "tern": "tern"}.get(mux)
        mount = host_facts(host_field) if has_pane and host_field else None
        visible = mount or (has_pane and mux == "herdr" and detect_mux() == "herdr")
        valid = []
        for row in batch:
            if row["entry"] in PANE_ENTRIES and not (visible and row["entry"] == pane_entry(mux)):
                excluded.append({"entry": row["entry"], "harness": row["harness"],
                                 "error": row.get("error") or "窗格入口与当前宿主不符，或宿主窗格不可用（运行 preflight.sh 看 warnings）"})
            else:
                valid.append(row)
        needed = {r["harness"] for r in valid if r["entry"] != "native" and not r.get("error")}
        wanted = [h for h in HARNESSES if h in needed and h not in catalogs]
        if wanted:
            bundle = discover_catalog(Path.cwd(), wanted, max_age=0 if args.refresh else args.max_age)
            catalogs.update({h: bundle["harnesses"][h] for h in wanted})
        for row in valid:
            try:
                matches = candidates_for(row, args, source, input_type, excluded, {"harnesses": catalogs})
                if mount and row["entry"] in PANE_ENTRIES:
                    for match in matches:
                        match[host_field] = mount
                choices.extend(matches)
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                excluded.append({"entry": row["entry"], "harness": row["harness"], "error": str(error)})
        return choices

    primary = [r for r in rows if r["entry"] == entry]
    if not primary:
        excluded.append({"entry": entry, "error": "会话清单缺少符合请求的入口"})
    choices = collect(primary)
    if args.model_name and len({(c["harness"], c["model"]) for c in choices}) > 1:
        return [], choices, "同名模型对应多个入口或完整 ID，请确认 harness 或供应商后重新列候选"
    if choices:
        return choices, [], None
    if entry == "headless" and not args.named:
        alternatives = collect([r for r in rows if r["entry"] != "headless"])
        return [], alternatives, "没有合格的无头入口，请核对 excluded 和 alternatives，等待用户选择"
    return [], [], f"指定入口 {entry} 不可用，请核对 excluded 和会话入口清单"


def selection_path(brief: Path) -> Path:
    return brief.with_name(brief.name.removesuffix("-brief.md") + "-selection.json")


def digest(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def request_options(args: argparse.Namespace, saved: dict | None) -> dict:
    # --model 在 candidates 表示精确约束，在 select 表示最后选中的模型。
    options = {}
    for key in ("orchestrator", "mux", "session", "named", "pane", "harness", "variant", "model_name", "max_age"):
        value = getattr(args, key)
        if isinstance(value, Path):
            value = str(value.resolve())
        if saved is not None:
            if value is not None and value != saved[key]:
                raise ValueError(f"--{key.replace('_', '-')} 与候选请求冲突，请重新运行 candidates")
            value = saved[key]
        if key == "max_age" and value is None:
            value = 3600
        options[key] = value
        setattr(args, key, value)
    if args.session:
        args.session = Path(args.session)
    if saved is not None:
        args.model = saved["model"]
    options["model"] = args.model
    if args.named is not None and (len(args.named) not in (0, 2) or not args.model):
        raise ValueError("--named 可单独使用或指定 ENTRY HARNESS，均需 --model 完整 ID")
    if args.model_name is not None and (not args.model_name.strip() or args.model or "/" in args.model_name):
        raise ValueError("--model-name 只接受模型短名，精确 ID 请用 --model")
    return options


def cmd_plan(args: argparse.Namespace, is_select: bool) -> int:
    try:
        brief = args.brief.resolve()
        if brief.parent not in (Path.cwd() / ".dispatch", Path.cwd() / ".farm") or not brief.name.endswith("-brief.md"):
            raise ValueError("请使用项目中的 .dispatch/<task>-brief.md")
        path = selection_path(brief)
        state = {}
        if is_select:
            if not path.exists():
                raise ValueError("请先运行 candidates")
            state = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                raise ValueError("选型记录损坏，请重新运行 candidates")
            state.pop("locked", None)
        # 每轮先撤销旧计划的入池资格，即使后续读 brief、探测或锁定失败。
        save_atomic(path, state)
        text = brief.read_text(encoding="utf-8")
        task, input_type = read_task(text)
        proposal = args.model
        if is_select and not state.get("options"):
            raise ValueError("上次没有可选入口，请重新运行 candidates")
        options = request_options(args, state.get("options"))
        mux = args.mux or detect_mux()
        entries = load_entries(args.session, mux)
        source = selection_source(args.orchestrator, args.named)
        context = {"options": options, "source": source, "input_type": input_type,
                   "brief": digest(text), "entries": digest(entries), "mux": mux}
        if is_select and any(state.get(k) != v for k, v in context.items()):
            raise ValueError("brief、会话入口或固定映射已变化，请重新运行 candidates")
        excluded = []
        choices, alternatives, error = available_choices(args, source, input_type, mux, entries, excluded)
        result = {"task": task, "brief": str(brief), "input_type": input_type,
                  "source": source, "excluded": excluded}
        context["choices"] = digest(choices)
        if alternatives:
            result["alternatives"] = compact_groups(alternatives)
        if not is_select:
            result["groups"] = compact_groups(choices)
            if args.full:
                result["candidates"] = choices
            if not error:
                save_atomic(path, context)
        elif not error:
            selected = [c for c in choices if [c["entry"], c["harness"]] == args.select and c["model"] == proposal]
            if state["choices"] != context["choices"]:
                error = "候选能力或窗格挂载已变化，请重新运行 candidates"
            elif len(selected) != 1 or not args.reason.strip():
                error = "请从本轮合格候选中选择唯一入口和完整模型 ID，并提供理由"
            else:
                result["plan"] = {
                    **selected[0], "selection_id": uuid4().hex, "brief": str(brief), "task": task, "source": source,
                    "request": options, "reason": args.reason, "location": str(Path.cwd()),
                }
                if args.out:
                    if args.out.exists():
                        raise ValueError("--out 路径已存在，请为本轮选择新路径")
                    args.out.parent.mkdir(parents=True, exist_ok=True)
                    with args.out.open("x", encoding="utf-8") as out:
                        json.dump(result, out, ensure_ascii=False, indent=2)
                        out.write("\n")
                save_atomic(path, {**context, "locked": digest(result["plan"])})
        if error:
            result["error"] = error
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result = {"error": f"无法生成派发计划：{exc}"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int("error" in result)


def is_git_repo(path: Path) -> bool:
    p = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True, text=True)
    return p.returncode == 0 and p.stdout.strip() == "true"


def cmd_pool(args: argparse.Namespace) -> int:
    if args.j < 1:
        print("并发上限至少为 1", file=os.sys.stderr)
        return 2
    cwd = Path.cwd().resolve()
    active = {str(path.resolve()) for path in args.active}
    passed = {str(path.resolve()) for path in args.passed}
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
            state = json.loads(selection_path(Path(plan["brief"])).read_text(encoding="utf-8"))
            if not isinstance(state, dict) or state.get("locked") != digest(plan):
                raise ValueError(f"{path} 不是本轮锁定计划，请重新列候选并选择")
            if plan["brief"] not in active | passed:
                text = Path(plan["brief"]).read_text(encoding="utf-8")
                if state["brief"] != digest(text):
                    raise ValueError(f"{path} 的 brief 已变化，请重新列候选并选择")
            briefs.add(plan["brief"])
            queue.append(plan)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"无法生成派发队列：{error}", file=os.sys.stderr)
        return 1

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
    p.add_argument("--mux", choices=["herdr", "herdr-app", "tmux", "tern", "none"])
    p.add_argument("--orchestrator", metavar="HOST:MODEL")
    p.add_argument("--named", nargs="*", metavar="ENTRY/HARNESS")
    p.add_argument("--harness", choices=list(HARNESSES) + ["claude", "opencode"])
    p.add_argument("--pane", action="store_true", default=None)
    p.add_argument("--model-name", help="按短名找合格入口，多个完整 ID 时暂停")
    p.add_argument("--model")
    p.add_argument("--variant")
    p.add_argument("--refresh", action="store_true", help="强制刷新 .dispatch/catalog.json")
    p.add_argument("--max-age", type=int, help="自动复用未过期目录的秒数（默认 3600）")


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
    p_sel.add_argument("--out", type=Path, help="将本轮计划写入新文件，不覆盖已有文件")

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
