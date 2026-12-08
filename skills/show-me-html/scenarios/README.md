# 冻结场景集 — show-me-html 评测环

方法出处：Vercel《How our agents build on-brand pages with design.md》(2026-08-31)。
五个提示词冻结成场景，指引是轮次之间唯一变化的东西，输出的任何差异都能追溯到指引。

本目录是同一机制的最小版：**六个场景 + 一套轮次流程**。不需要模型评委、
不需要盲评工具，从「一个交付物 + 一次人工对比」起步。

## 场景清单

| 场景                 | 配方              | 覆盖的交互重量                   |
| -------------------- | ----------------- | -------------------------------- |
| `status-report/`     | status-report     | 纯只读，指标块 + 分组进展        |
| `approach-compare/`  | approach-compare  | 三卡对比 + 判据表                |
| `code-review/`       | code-review       | 结构 diff + 折叠 + 勾选框        |
| `concept-explainer/` | concept-explainer | 滑块驱动实时模型（先写模型函数） |
| `triage-board/`      | triage-board      | 拖拽 + 键盘替代 + 计数回显       |
| `slide-deck/`        | slide-deck        | 固定画布翻页 + 地址同步 + 打印   |

## 轮次流程

改 `assets/show-me.css`、`assets/shell.html`、`assets/shell.js` 或 `scripts/build.py` 之后（MAINTENANCE.md 联动规则）：

1. 记下当前 git 短 SHA：`git rev-parse --short HEAD`。
2. 让任一 agent 读本目录选中的场景文件，按其冻结材料生成页面，输出到
   `rounds/<日期>-<SHA>/<场景名>.html`（`rounds/` 不进 git，仅本地对比用）。
3. 每页跑 `python3 scripts/build.py <页面>`，ERROR 和未处置 WARN 都必须为零。
4. 跑 `node scripts/probe_round.mjs rounds/<日期>-<SHA> rounds/<上一轮>`：核对 light / dark / system、reduced motion、
   390 / 500 / 1280 横向溢出、真实键盘 Tab（可达、焦点环、遮挡）、打印页数、Markdown 导出和各场景的通过标准，
   再与上一轮对比 `probe.json` 与截图。结果在 `_probe/`，截图要逐张看，字节不同的先放大确认是不是抗锯齿噪声。
   场景判据的选择器按当前基线页面写：重新生成过页面、摘要报「未命中」时，按 SCENARIO.md 把选择器改到新页面上。
   探针每次打开页面先等网络字体到齐（至多 30 秒）再截图；取不到字体时摘要多一行「字体未就绪」、退出码 1，这一轮的截图对比不可信，联网后重跑。
5. 与上一轮同名页面对比：结构、无颜色时的几何指纹和名册自查（见 `references/anti-patterns.md`）。
6. 差异只能来自视觉系统 / 骨架 / 检查 / 指引的改动；若不是，先检查场景材料是否漂移。

## 场景文件契约

每个场景的 SCENARIO.md 冻结四样东西，**轮次之间不得改动**：

- 配方名与读者任务（意图四维中的「任务 / 读者」）
- mock 材料（全部数字、人名、事件 —— 生成时禁止编造材料之外的内容）
- 通过标准（机械关之外的人工判据）
- 版心与特殊约束（如有）

新增失败判例后可以加场景，但要新建场景而不是改旧场景 —— 旧场景是基线的一部分。
