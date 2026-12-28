#!/usr/bin/env python3
"""探测当前项目可用的 worker CLI 模型目录：完整结果写 .dispatch/catalog.json，stdout 仅输出紧凑摘要。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

HARNESSES = ("codex", "pi", "omp", "grok")
HEADLESS_HARNESSES = ("codex", "pi", "omp")
PI_THINKING_LEVELS = ["off", "minimal", "low", "medium", "high", "xhigh", "max"]


def input_capability(value: bool | None, source: str, basis: str = "catalog") -> dict:
    status = {True: "supported", False: "unsupported", None: "unknown"}[value]
    return {"status": status, "source": source, "basis": basis}


def list_pi_models(binary: str) -> list[dict]:
    result = subprocess.run(
        [binary, "--list-models"], capture_output=True, text=True, timeout=30, check=True
    )
    if result.stdout.strip().startswith("No models available"):
        return []
    lines = [line.split() for line in result.stdout.splitlines() if line.strip()]
    if not lines or lines[0][:2] != ["provider", "model"]:
        raise ValueError("Pi 目录缺少 provider/model 表头")
    header = lines[0]
    models = []
    for row in lines[1:]:
        if len(row) != len(header):
            raise ValueError("Pi 目录行与表头不匹配")
        fields = dict(zip(header, row))
        thinking = {"yes": True, "no": False}.get(fields.get("thinking"))
        images = {"yes": True, "no": False}.get(fields.get("images"))
        models.append({
            "id": f"{fields['provider']}/{fields['model']}",
            "context_window": fields.get("context"),
            "thinking_supported": thinking,
            "thinking_levels": list(PI_THINKING_LEVELS) if thinking else None,
            "images": images,
            "cost": None,
        })
    return models


def list_omp_models(binary: str) -> list[dict]:
    result = subprocess.run(
        [binary, "models", "--json"], capture_output=True, text=True, timeout=30, check=True
    )
    data = json.loads(result.stdout)
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise ValueError("OMP 目录格式错误")
    models = []
    for item in data["models"]:
        if item.get("kind") not in (None, "chat"):
            continue
        model_id = item.get("selector") or f"{item['provider']}/{item['id']}"
        levels = item.get("thinking")
        modalities = item.get("input")
        reasoning = item.get("reasoning")
        thinking_supported = (
            reasoning
            if isinstance(reasoning, bool)
            else (bool(levels) if isinstance(levels, list) else None)
        )
        raw_cost = item.get("cost")
        cost = None
        if isinstance(raw_cost, dict) and raw_cost.get("input") is not None:
            cost = {
                "input": raw_cost.get("input"),
                "output": raw_cost.get("output"),
                "cache_read": raw_cost.get("cacheRead"),
            }
        models.append({
            "id": model_id,
            "context_window": item.get("contextWindow"),
            "thinking_supported": thinking_supported,
            "thinking_levels": list(levels) if isinstance(levels, list) else None,
            "text": "text" in modalities if isinstance(modalities, list) else None,
            "images": "image" in modalities if isinstance(modalities, list) else None,
            "cost": cost,
        })
    return models


def cached_models(harness: str, cache: Path) -> tuple[list[dict], str | None]:
    data = json.loads(cache.read_text(encoding="utf-8"))
    models = []
    if harness == "codex":
        for item in data["models"]:
            if item.get("visibility") != "list":
                continue
            levels = item.get("supported_reasoning_levels")
            modalities = item.get("input_modalities")
            models.append({
                "id": item["slug"],
                "context_window": item.get("context_window"),
                "thinking_levels": [row["effort"] for row in levels] if levels is not None else None,
                "text": "text" in modalities if isinstance(modalities, list) else None,
                "images": "image" in modalities if isinstance(modalities, list) else None,
                "cost": None,
            })
    else:
        for model_id, record in data["models"].items():
            info = record["info"]
            if info.get("hidden"):
                continue
            levels = info.get("reasoning_efforts")
            models.append({
                "id": model_id,
                "context_window": info.get("context_window"),
                "thinking_levels": [row["id"] for row in levels] if levels is not None else None,
                "images": None,
                "cost": None,
            })
    return models, data.get("fetched_at")


def discover_one(harness: str, root: Path) -> dict:
    binary = shutil.which(harness)
    base = os.environ.get(harness.upper() + "_HOME") or Path.home() / ("." + harness)
    cache = Path(base) / "models_cache.json"
    source = {"pi": "pi --list-models", "omp": "omp models --json"}.get(harness, str(cache))
    catalog: dict = {
        "entry": "headless" if harness in HEADLESS_HARNESSES else "herdr-pane",
        "entries": (["headless"] if harness in HEADLESS_HARNESSES else []) + ["herdr-pane", "tern-pane"],
        "harness": harness,
        "binary": binary,
        "source": source,
        "scope": str(root),
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "models": [],
    }
    try:
        if not binary:
            raise ValueError("PATH 中未找到 " + harness)
        if harness == "pi":
            catalog["models"] = list_pi_models(binary)
        elif harness == "omp":
            catalog["models"] = list_omp_models(binary)
        else:
            catalog["models"], catalog["fetched_at"] = cached_models(harness, cache)
        catalog["delivery"] = {
            "text": {"method": "读取 brief", "source": "dispatch brief 协议"},
            "local-image": {"method": None, "source": "需核对当前入口工具"},
        }
        for model in catalog["models"]:
            text_input = (
                input_capability(model.pop("text"), catalog["source"])
                if "text" in model
                else input_capability(True, "文本 worker 接口", "protocol")
            )
            model["inputs"] = {
                "text": text_input,
                "local-image": input_capability(model["images"], catalog["source"]),
            }
        if not catalog["models"]:
            raise ValueError(harness + " 目录没有可用模型")
    except (OSError, ValueError, KeyError, AttributeError, TypeError, subprocess.SubprocessError) as error:
        catalog["error"] = str(error)
    return catalog


def save_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        temp.write(text)
    Path(temp.name).replace(path)


def discover_catalog(root: Path, harnesses: list[str] | None = None, max_age: int = 0) -> dict:
    root = root.resolve()
    out_file = root / ".dispatch/catalog.json"
    # 按后端复用。刷新某一项时，不能把同文件中的旧目录一起续期。
    existing_harnesses = {}
    try:
        previous = json.loads(out_file.read_text(encoding="utf-8"))
        if previous.get("scope") == str(root) and isinstance(previous.get("harnesses"), dict):
            existing_harnesses = previous["harnesses"]
        modified = out_file.stat().st_mtime
    except (OSError, ValueError, AttributeError):
        modified = 0

    now = time.time()
    changed = False
    for h in harnesses or HARNESSES:
        item = existing_harnesses.get(h)
        if max_age > 0 and isinstance(item, dict) and item.get("scope") == str(root):
            try:
                observed = datetime.fromisoformat(item["observed_at"]).timestamp() if "observed_at" in item else modified
                if now - min(observed, modified) <= max_age:
                    continue
            except (TypeError, ValueError, OverflowError):
                pass
        existing_harnesses[h] = discover_one(h, root)
        changed = True
    if not changed:
        return previous

    bundle = {
        "scope": str(root),
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "harnesses": existing_harnesses,
    }
    save_atomic(out_file, bundle)
    return bundle


def format_compact(bundle: dict, input_type: str = "text", harnesses: list[str] | None = None) -> dict:
    groups = []
    for h in (harnesses or list(HARNESSES)):
        cat = bundle.get("harnesses", {}).get(h)
        if not cat:
            continue
        if cat.get("error"):
            groups.append({"harness": h, "error": cat["error"]})
            continue
        items = []
        for m in cat["models"]:
            if input_type == "local-image" and m.get("inputs", {}).get("local-image", {}).get("status") != "supported":
                continue
            tags = []
            c = m.get("cost")
            if isinstance(c, dict) and c.get("input") is not None:
                tags.append(f"${c['input']}/{c['output']}")
            if m.get("images") is True:
                tags.append("img")
            if m.get("thinking_levels"):
                tags.append(f"th:{len(m['thinking_levels'])}")
            items.append(f"{m['id']} ({','.join(tags)})" if tags else m["id"])
        row: dict = {
            "harness": h,
            "entries": cat.get("entries", [cat["entry"]]),
            "count": len(items),
            "models": items,
        }
        if cat.get("fetched_at"):
            row["fetched_at"] = cat["fetched_at"]
        groups.append(row)
    return {
        "scope": bundle["scope"],
        "catalog_file": str(Path(bundle["scope"]) / ".dispatch/catalog.json"),
        "input": input_type,
        "groups": groups,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--harness", choices=HARNESSES)
    parser.add_argument("--input", choices=["text", "local-image"], default="text")
    parser.add_argument("--max-age", type=int, default=0, help="若缓存未过期则直接复用（秒）")
    parser.add_argument("--full", action="store_true", help="输出完整 JSON 而非紧凑摘要")
    args = parser.parse_args()

    harnesses = [args.harness] if args.harness else None
    bundle = discover_catalog(args.root, harnesses=harnesses, max_age=args.max_age)
    output = bundle if args.full else format_compact(bundle, args.input, harnesses)
    print(json.dumps(output, ensure_ascii=False, indent=2))
    checked = harnesses or list(HARNESSES)
    any_ok = any(bundle["harnesses"].get(h, {}).get("models") for h in checked)
    return 0 if any_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
