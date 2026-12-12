"""读取 dispatch 映射配置（兼容旧版 FARM_PAIRS 与 ~/.config/farm/pairs）。"""
from __future__ import annotations

import os
from pathlib import Path


def _builtin_pairs_path() -> Path:
    return Path(__file__).resolve().parent.parent / "pairs"


def load_pairs() -> tuple[str, str, list[dict[str, str]]]:
    if override := os.environ.get("DISPATCH_PAIRS"):
        path, kind = Path(override), "DISPATCH_PAIRS"
    elif legacy_override := os.environ.get("FARM_PAIRS"):
        path, kind = Path(legacy_override), "FARM_PAIRS"
    else:
        user_new = Path.home() / ".config/dispatch/pairs"
        user_old = Path.home() / ".config/farm/pairs"
        if user_new.exists():
            path, kind = user_new, "user"
        elif user_old.exists():
            path, kind = user_old, "user-legacy"
        else:
            path, kind = _builtin_pairs_path(), "builtin"
    pairs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = "".join(line.split())
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            pairs.append({"orchestrator": key, "worker": value})
    return kind, str(path.absolute()), pairs


def selection_source(orchestrator: str | None, named: list[str] | None) -> dict:
    if named is not None:
        return {"kind": "named"}
    kind, path, pairs = load_pairs()
    if kind != "builtin" and pairs:
        if not orchestrator or ":" not in orchestrator or not all(orchestrator.split(":", 1)):
            raise ValueError(f"请提供 --orchestrator host:model 以匹配 {path}")
        host = orchestrator.partition(":")[0]
        for key in (orchestrator, host + ":*", "*"):
            for pair in pairs:
                if pair["orchestrator"] == key:
                    return {"kind": kind, "file": path, "key": key, "worker": pair["worker"]}
    return {"kind": "task", "file": path}
