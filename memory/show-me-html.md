# show-me-html

> 项目记忆的主题文件，索引与回写状态见 [PROJECT_MEMORY.md](../PROJECT_MEMORY.md)。

## 已验证的事实

<!-- 追加：确认过的决策和约束，每条一行：结论 + 原因 + 来源。同主题改写既有条目，不追加第二条。 -->

- [2026-10-15] show-me-html 指标带 `.metric-band` 对所有配方通用，字号过小报 ERROR 不是 WARN（维护者确认），阈值 .stat-num < 1.75rem、正文 < 10px：见 plans/README.md show-me-html 节、plans/011
- [2026-10-16] show-me-html 目录放不下就隐藏、显示进度线，不挤正文也不加第三档（用户确认；72rem 页面在 1280 下即如此）；两档宽度的算法见 show-me.css 里 body.toc-compact 上方的注释
- [2026-10-16] show-me-html 目录指示条逐帧对准要在页面之后注册的 ResizeObserver 里量；rAF 里读会早于页面的贴回一帧，收起动画中看似偏 50px；场景探针的页高差 ~30px 多为 Google Fonts 加载时机，先同页多次加载确认
- [2026-10-27] show-me-html / tufte-reader 语法高亮维持 vendor 的 @speed-highlight/core（最快：32 KB 1.5 ms，Kirari 4.0、Prism 2.2）；Kotlin 由自写 `kt.js` 补（用户 10-27 选不挪出 vendor）。常出现 JSX/TSX 或 C#/Swift/Ruby 时再换 Kirari；Shiki 要构建期 Node 或每页 72 KB+，排除〔核对：skills/show-me-html/assets/vendor/shj/languages/kt.js 存在〕
- [2026-11-12] show-me-html 的节点连线图默认写 Mermaid 源码、构建期由 pele 编译，手写 SVG 只留给没有对应图型的图（用户看过两张真实手绘图的重做对比后定）：见 plans/README.md「show-me-html 连线图改用 Mermaid」
- [2026-11-12] pele 默认排得松（200px 折行、层距约 50px），直链图比手绘高近一倍，所以注入 LAYOUT 三个参数：见 mermaid.mjs 注释；init 不能放在 frontmatter 前（报 No diagram type），见 plans/030
- [2026-12-08] show-me-html 图表风格按 lieflat-charts 实测收敛（用户定）：决定见 docs/research/2026-12-08-chart-style-spec.md「已定决策」；借鉴只走「测量→规格→没读过上游的执行者实现→独立性比对」，见 MAINTENANCE.md「Vendor 升级」
- [2026-12-08] show-me-html slide-deck 用 1600×900 固定画布等比缩放加命名 `@page slide`（三种原型里只有它在任意窗口保持 16:9、PDF 页数等于幻灯片数）；PDF 只在用户要时出（用户定）
- [2026-12-08] show-me-html 交互图的连线抖动写 `stroke-opacity`，不改 `opacity`：聚焦态 CSS 靠覆盖 `opacity` 做高亮，`.net-link.hot` 另用 `stroke-opacity: 1` 盖掉抖动
- [2026-12-08] show-me-html 的 `test_cdp_signal_closes_chrome_and_removes_profile` 偶发失败（HEAD 同样，3 次约 1 次）：失败时有 Chrome 渲染子进程成孤儿留在 TMPDIR 的 profile 上；只在负载 80–160 下观察过，成因未证实，未修
- [2026-12-25] show-me-html 不集成 pr-lens（用户拍板），只给评审配方加影响表和「说碰不到要有代码依据」两条；只说「分析 PR」不自动出 HTML：依据与四项决定见 docs/research/2026-12-25-pr-lens-show-me-html/README.md

## 失败尝试

<!-- 追加：走不通的路径及原因，每条一行。 -->

- [2026-10-15] show-me-html 表格密度方案 A（窄屏中文格 min-inline-size 6em）与 B（字号行距更紧）：390px 样张四页都不横滚，A 只让首列代码少折、说明列更窄，差别不值全页面观感变化，维护者选不改
- [2026-11-12] pele 在 show-me-html 样式下不能用的图型：timeline（色块文字对比度 2.0–3.7，构建报 ERROR）、quadrantChart（轴名竖排、点用回退蓝）、mindmap（不接受 accTitle）；可用图型见 references/diagrams.md「可用图型」
