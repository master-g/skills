# 通用

> 项目记忆的主题文件，索引与回写状态见 [PROJECT_MEMORY.md](../PROJECT_MEMORY.md)。

## 已验证的事实

<!-- 追加：确认过的决策和约束，每条一行：结论 + 原因 + 来源。同主题改写既有条目，不追加第二条。 -->

- [2026-10-20] 用户清空的积压不再跟进，用户再提才做：guide-me 验收、tufte-reader 冷启动验收与 plates.md 审阅、日期前缀文件名冒烟、reelshort 页重建、show-me-html 单图导出 PNG 与导读元信息行、send-to-obsidian X 链接实测
- [2026-11-03] 本机无头 Chrome 不读 HTTP(S)_PROXY，直连 Google Fonts/jsDelivr 单次 12～69s，加 `--proxy-server` 5～7s，屏蔽字体域名 4s；不给 `--user-data-dir` 每次启动多约 4s，给空 profile 后 figprobe 整次 2.6s。cdp.mjs 已透传代理；背景见 docs/research/2026-10-22-show-me-html-build-time-handoff.md
- [2026-10-27] Claude Code 没有把文本回写到输入框的 API（`--bg`、`--resume`、`--fork-session` 都不是）；技能要把成稿交给新会话，只能写 $TMPDIR 文件并 pbcopy，或在本会话执行（已弃用的 sharpen 用的就是这两条）
- [2026-11-10] Claude Code 界面：回复正文只有粗体、斜体、行内代码淡紫和代码块高亮色，凑不出四种属性色；Bash 工具输出保留 ANSI 真彩色、粗体、斜体且整段显示，所以终端彩色版走 scripts/render_tui.py；来源：herdr 读相邻窗格的 ANSI 输出
- [2026-11-17] Claude Code 压缩后只有项目根 CLAUDE.md、无 paths 的 rules 和自动记忆从磁盘重新注入，Read 过的文件最多重读 5 个且超 5,000 token 只留路径，所以 PROJECT_MEMORY.md 压缩后不保证还在（@ 导入是否重新注入文档没明说）；规则的晋升去处见 maintain.md「怎么写（compound 六步）」
- [2026-12-08] 各 harness 的全局技能目录：Codex 0.174 读 ~/.agents/skills，只认 agents/openai.yaml 的 allow_implicit_invocation、不认 disable-model-invocation（会话技能列表实证）；pi 读 ~/.pi/agent/skills 和 ~/.agents/skills，按真实路径去重；agy 1.5.26 读 ~/.gemini/config/skills（同名优先）和 ~/.agents/skills

## 失败尝试

<!-- 追加：走不通的路径及原因，每条一行。 -->

- [2026-10-20] macOS 上复制出来的 /bin/sleep 一运行就被系统 kill，冒烟测试要找可按路径标记的子进程时改用 `perl -e "sleep 300" <标记路径>`（plans/015 的 smoke.sh）
