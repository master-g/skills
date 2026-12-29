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

- [2026-12-29] main，修 reflect 的 `extract_choices.py`：桌面 App 会话也走 SDK 入口，原先被当成 worker 整个跳过，现在有真人消息的会话照常提取。
  `test_extract_choices.py` 通过；没有在真实会话记录上重跑，也没有 `make install`。

## 下次运行

- [2026-12-29] reflect：`make install SKILL=reflect SOURCE=.` 后在真实会话上跑一次提取。
  记忆迁移遗留：dvine-nocturne 已改好没提交，要先 `npm ci` 跑 `npm run verify`；pi-usage-hud、buildq 未迁；mushoku-tensei 不在 Git 里，旧版备份在它的 `.scratch/memory-backup-20261228/`。
  bootstrap-agents：新版 eval 1、4、5、6 实跑一轮。
  记忆模板的「索引」注释里有示例链接 `[主题名](memory/<slug>.md)`，项目自带的链接检查会当成断链（mushoku-tensei 实测），应改成不带链接的写法；模板和 `memory.py` 两处都有。
  pi-usage-hud 迁移时要把 `memory/` 加进 `.npmignore`，否则记忆会进 npm 包；技能文档可以补一句发布包的忽略规则。
  dispatch 的 Tern 窗格待核对：审批与信任提示是否报 `waiting_input`、Codex 当编排者能否访问 Tern。
  此前待办仍在：选择复盘分支实跑、codex exec resume 沙箱继承核对、better-writing 实跑与基线、Codex 新会话确认用户触发技能列表、/delusional-prompting 实跑、disco-elysium-narrative「对齐」与 Herdr App 实测、show-me-html 遗留项
