# worker 池：`k ≥ 2` 并发调度与 worktree 隔离

当任务拆为 `k ≥ 2` 个互不重叠的子任务时，按本文件执行。子任务 `i` 的任务名取 `<task>-<i>`，brief 与报告分别为 `.dispatch/<task>-<i>-brief.md`、`.dispatch/<task>-<i>-report.md`。每个子 brief 的验收命令只覆盖本子任务范围；全量测试与构建留给最后的集成门禁。

## 1. 队列与隔离模式

只提交每份 brief 本轮成功写入的 `plan.py select --out` 文件。保留同目录的 `<task>-selection.json`。池会核对锁定结果和待启动的 brief，拒绝旧轮次或被修改的计划。返工沿用原计划并保持 `--active`，通过后改记 `--passed`。

```sh
python3 '<skill>/scripts/plan.py' pool -j <N> .dispatch/<task>-1-<run>-plan.json .dispatch/<task>-2-<run>-plan.json ...
```

每轮用 `--active <brief>` 登记运行中项、用 `--passed <brief>` 登记已通过项，只派发输出的 `ready`。同时运行的 worker 不超过 `max_active`。

- **`isolation == "worktree"`（Git 仓库内 `k ≥ 2` 且 `N ≥ 2` 的默认模式）**：物理隔离，根治并发互踩与无法单任务回滚。
- **`isolation == "shared"`（非 Git 仓库自动退化为 `max_active = 1` 串行，或用户显式传 `--shared`）**：在主工作树执行，须先拍基线并串行门禁。

## 2. worktree 生命周期（默认隔离模式）

对每个进入 `ready` 的子任务 `<i>`：

1. **创建隔离 worktree**（自动拍下 worktree 基线；若项目依赖 `node_modules` 加 `--link-node-modules`）：
   ```sh
   python3 '<skill>/scripts/worktree.py' create --root "$PWD" --task <task>-<i> [--link-node-modules]
   ```
   输出给出 `worktree`（`.dispatch/worktrees/<task>-<i>`）与 `baseline`。
2. **派发到 worktree**：将工作目录设为该 `worktree`，brief 与报告路径写绝对路径（例如放在主目录 `.dispatch/` 或 worktree 内 `.dispatch/`，保持与 `gate.py check` 一致）。
3. **逐个确定性门禁**：哪个 worker 先结束就先验收哪个，不等其他槽位：
   ```sh
   python3 '<skill>/scripts/gate.py' check \
     --root .dispatch/worktrees/<task>-<i> \
     --brief .dispatch/<task>-<i>-brief.md \
     --baseline .dispatch/worktrees/<task>-<i>/.dispatch/<task>-<i>.baseline.json
   ```
   - 退出码 `0`（`PASS`）→ 合入主工作树并清理该 worktree：
     ```sh
     python3 '<skill>/scripts/worktree.py' merge --root "$PWD" --task <task>-<i> --allow <可改项>...
     python3 '<skill>/scripts/worktree.py' cleanup --root "$PWD" --task <task>-<i>
     ```
     `merge` 走 `git apply --3way`，不会触碰主工作树中用户原有的未提交改动。若合入冲突（退出码 `4`），保留 worktree 现场并升级用户。
   - 退出码 `4`（`VERIFY_FAILED`）→ 在原 worktree 内发起修正（最多 3 轮，修正期间继续占用原槽位）。
   - 退出码 `3`（`OUTSIDE_BOUNDARY`）或 3 轮仍败 → 汇报现场；若决定放弃该子任务，直接 `worktree.py cleanup` 整包丢弃，零污染主工作树和其他并发 worker。

## 3. 集成门禁

全部子任务通过审计并合入主工作树、且无修正轮次在运行时：

1. 在主工作树检查 `git diff --stat`，确认总改动仅落在各子任务边界内。
2. 独立运行整体验收命令（全量测试 / 类型检查 / 构建）。
3. 集成门禁失败时：能归因到单个子任务的，发修正并重新走该子任务门禁（计入 3 轮额度）；跨边界冲突说明拆分有误，保留现场交用户决定。
