# 项目记忆 — skills

> 跨会话的持久信息，只记代码、Git 和文档推导不出的内容。开工前读本文件，再读「索引」里与任务相关的主题文件；[memory/general.md](memory/general.md) 每次都读。回写约定见 [AGENTS.md](./AGENTS.md)。
> 门槛：本文件和每个主题文件各 ≤ 8 KB，合计 ≤ 48 KB，单行 ≤ 300 字符；改写节各只留一块。

## 索引

<!-- 每个主题文件一行：- [主题名](memory/<slug>.md) — 这个文件里有什么。条目写在主题文件里，不写在本文件。 -->

- [通用](memory/general.md) — 工具与本机环境的事实（Claude Code 压缩与界面、各 CLI 的技能目录、无头 Chrome 代理）和用户叫停的积压；每次会话都读
- [show-me-html](memory/show-me-html.md) — 目录、指标带、表格、图表风格、幻灯片、Mermaid/pele 布局与可用图型、语法高亮的决定，不集成 pr-lens，一个偶发失败的测试
- [tufte-reader](memory/tufte-reader.md) — 题图、曲线图、配色、西文字体、Mermaid/pele 字宽、不迁 bun 的决定，被否决的图表方案，shelf 写书流程为什么慢
- [disco-elysium-narrative](memory/disco-elysium-narrative.md) — 语料解析与统计口径、台词质地和抽签的实测与盲评结果、任务行位置、各输出介质的有意差异、写作前「对齐」的取舍
- [dispatch（含旧名 farm）](memory/dispatch.md) — 取代 farm 的决定、GPT 路由边界、Herdr 与 Tern 窗格的坑、codex 传参与用量口径、不接入 flopwire
- [bootstrap-agents（含旧名 bootstrap-claude）](memory/bootstrap-agents.md) — AGENTS.md 唯一真源的布局、英文模板暂缓、记忆去向检查 eval 能说明什么
- [其余技能](memory/other-skills.md) — guide-me、better-writing、delusional-prompting、reflect、storage、bench 的触发方式与范围决定、实测限度

## 上次会话

- [2026-12-28] main，bootstrap-agents 记忆管理改版：分主题布局、临时目录证据检查、核对锚点、review / split 子命令、--validate 的钩子提示，约定升到 v6；本仓库记忆已迁移并整理（69 条变 59 条）。`test_memory.py`、`test_setup_context.py`、`make check` 通过；新脚本在本机另外 31 个旧布局记忆文件上与旧版输出相同。evals 只改了定义，没有实跑。
  移出：[2026-10-12] bootstrap-claude 以 → 并入 [2026-12-07] bootstrap-agents（原
  移出：[2026-10-14] tufte-reader 题图；[2026-10-14] 题图暗色主题的反相；[2026-10-14] Commons 上 Science → 并入 [2026-10-14] 题图的选图
  移出：[2026-10-14] Commons 文件 Michael → 并入 [2026-10-14] 给 plates.md 图录加行
  移出：[2026-10-20] beautiful-mermaid → 并入 [2026-11-03] tufte-reader 的 Mermaid 图用
  移出：[2026-10-21] bench 的规划以 → 并入 [2026-10-21] bench 的规划和用户定下的约束
  移出：[2026-11-03] disco-elysium-narrative 界面层 → 并入 [2026-11-03] disco-elysium-narrative 新任务放场景中段
  移出：[2026-12-12] dispatch 实测发现 → 并入 [2026-12-12] dispatch 越界统一由
  移出：[2026-11-17] 在本仓库用子 agent 跑技能 eval → AGENTS.md「工作流与陷阱」
  移出：[2026-11-12] show-me.css 注释里 → skills/show-me-html/assets/show-me.css
  移出：[2026-12-27] 会话记录撑不满长窗口 → docs/research/2026-12-27-reflect-guardrails/README.md
  移出：[2026-11-23] farm #9 实测 → docs/research/2026-11-23-farm-vision-9/README.md
  移出：[2026-10-19] shelf 的 financial-math → 作废（shelf 的 how-llms-work/src/figs.py 已引用 figlib，迁移前提不再成立）
  移出：[2026-11-21] disco-elysium-narrative 优化 → 作废（只是改动清单，现行门槛与互斥、不写失败的占比在 draft_check.py、draw.py）

## 下次运行

- [2026-12-28] bootstrap-agents：新版 eval 1、4、5、6 实跑一轮；其他仓库按需迁移（各自确认，较大的记忆一次约 20 万 token）。
  tobi 的提交钩子仍指向已改名的 bootstrap-claude 路径，门禁静默失效，要在那个仓库跑一次本技能修掉。
  dispatch 的 Tern 窗格待核对：审批与信任提示是否报 `waiting_input`、Codex 当编排者能否访问 Tern。
  此前待办仍在：选择复盘分支实跑、codex exec resume 沙箱继承核对、better-writing 实跑与基线、Codex 新会话确认用户触发技能列表、/delusional-prompting 实跑、disco-elysium-narrative「对齐」与 Herdr App 实测、show-me-html 遗留项
