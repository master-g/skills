# dispatch（含旧名 farm）

> 项目记忆的主题文件，索引与回写状态见 [PROJECT_MEMORY.md](../PROJECT_MEMORY.md)。

## 已验证的事实

<!-- 追加：确认过的决策和约束，每条一行：结论 + 原因 + 来源。同主题改写既有条目，不追加第二条。 -->

- [2026-10-20] flopwire（代理间消息与转录检索）评估后不接入，当时的对象是已被 dispatch 取代的 farm；理由（子代理里的 hook 不投递、不支持 pi、herdr 已能发修正）见 plans/README.md「farm 借鉴 flopwire」
- [2026-12-12] dispatch 取代 farm 与 setup-farm（用户拍板 D1–D5）：轻量化异构外包 + 确定性门禁，按需拆文档后总文档降 61.5%、单次选型输出降 90.3%；仍兼容旧 FARM_PAIRS 与 ~/.config/farm/pairs。现行入口、隔离与门禁见 skills/dispatch/SKILL.md
- [2026-12-12] dispatch 越界统一由 gate.py 判定：旧 subagent.py 的 BASH_WRITE_RE 把 awk >= 与 DateTime<Utc> 误报 13–42 条；Herdr App 里 codex 遇新目录信任提示时 hc wait 返回 status=null，处理见 references/pane-worker.md「Herdr App（`hc`）流程」
- [2026-12-21] dispatch 路由边界（用户拍板）：GPT/Codex 默认走 codex 无头，首次启动与返工重启前逐次确认；pi/omp 下的 GPT 默认屏蔽，用户点名才解锁，omp 走公司席位：见 SKILL.md「探测、选型与确认屏」。codex -i 传图时位置参数前须加 --，否则吞掉 prompt；用量 input_tokens 已含 cached
- [2026-12-28] dispatch 支持 Tern 窗格（用户拍板，`claude`/`grok` 红线从只限 Herdr 放宽到 Tern）：先发 OSC 133;C、要求连续 idle 10 秒的原因和五个 CLI 的实测见 docs/research/2026-12-28-dispatch-tern.md

## 失败尝试

<!-- 追加：走不通的路径及原因，每条一行。 -->
