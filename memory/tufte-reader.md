# tufte-reader

> 项目记忆的主题文件，索引与回写状态见 [PROJECT_MEMORY.md](../PROJECT_MEMORY.md)。

## 已验证的事实

<!-- 追加：确认过的决策和约束，每条一行：结论 + 原因 + 来源。同主题改写既有条目，不追加第二条。 -->

- [2026-10-14] 题图的选图（以主题为入口，不限于 Atalanta）、许可范围、暗色「亮融暗裱」、IA 白名单，以及否决反相、纯墨线和 SHI 翻拍本的原因：见 plans/README.md 题图一节「Decisions recorded (2026-10-14, by the maintainer)」和 plates.md
- [2026-10-14] tufte-reader 脚本不迁 bun/TS（成本在 Checker 依赖 html.parser）：理由、实测和再议时的目标见 plans/README.md「Findings considered and rejected」
- [2026-10-19] tufte-reader 曲线图定为「A 书页」：页面衬线字、墨线、离开原点的坐标轴、至多一处朱砂（--mark）强调；用户在 A / B 铜版 / C 几何三份样张中选 A；示意图仍用无衬线和分类色，未扩及（markup.md「曲线图」）
- [2026-11-03] tufte-reader 的 Mermaid 图用 vendor 的 pele 构建期编译（用户要求，替换 10-20 引入的 ondine 0.0.1），只用于结构图，数据图走 figlib：见 markup.md「Mermaid 图」。beautiful-mermaid（外链字体、写死底色、图型少）和官方 Mermaid（要运行时 JS 或无头浏览器）已否决
- [2026-10-20] tufte-reader 配色定为暖底（亮 #fbf8f1、暗 #1c1b19）加 `--strong` 粗体色（暗色琥珀）：仓库历史里从无这套值，10-19 shelf 五页按安装副本重建，后来安装副本也回到旧值（推测是 install 覆盖，未证实）；用户选移植进仓库，值取自 shelf 已提交成品〔核对：skills/tufte-reader/assets/tufte.css 含 "--bg: #fbf8f1"〕
- [2026-10-20] 写书慢不在构建，也不缺分章派发：tufte-reader 自 64b7cbb（10-10）起就能分章派发，shelf 不用是因为它的 docs/books.md 规定一次写一章、自己写；shelf 四本书重建 0.3–1.0 s，how-llms-work 1014 个公式重编 0.8 s
- [2026-11-03] pele 在 node 里的内置字宽表比 -apple-system 窄（i 2.7px 对实测 4.4px），类图成员行会顶出框；mermaid.mjs 用按 Chrome 实测分档的自写 measurer，8 幅对比图文字离框 ≥11px。汉字它本来按 1em，不是问题；探针未保留
- [2026-11-14] tufte-reader 西文字体沿用 STIX Two Text，用户 11-14 决定先不换 EB Garamond，再提才做；实测（样张未保留）：x 高 0.400（STIX Two Text 0.473），原样排在中文旁偏小，`size-adjust: 112%` 后 400 字重与思源宋体相称，500 过重；默认数字是等高数字〔核对：skills/tufte-reader/assets/tufte.css 含 "STIX Two Text"〕
- [2026-11-14] fontsource 的 eb-garamond 子集没有 onum/lnum/smcp，拉丁分片不含 U+2070–209F 和 →≤≈；带全部特性的在 octaviopardo/EBGaramond12 的 fonts/webfonts（每个 21–24 万字节，无 tag，要钉提交号）。Garamond-Math 只有 84 万字节的 OTF、无 tag、2022 年后未更新，x 高 0.450

## 失败尝试

<!-- 追加：走不通的路径及原因，每条一行。 -->

- [2026-10-14] 给 plates.md 图录加行后要跑 plans/007-tufte-reader-plates/check_catalog.py：Commons 的文件名会标错，如 Emblem 11.jpeg 画的是第 25 幅
- [2026-10-19] 图表复古化：老式数字不可用（当前字体栈无 onum，截图两组相同）；feTurbulence 墨迹滤镜 1280 下肉眼无差且会扭糊 foreignObject 公式；B 铜版沿线文字在 390 约 8px 不可读
- [2026-10-19] 手写进 specimen.html 的 figlib SVG 被 prettier 拆开 <text> 里的 <tspan>，换行渲染成空格（「( dx )²」）；这类 SVG 前加 <!-- prettier-ignore -->〔核对：skills/tufte-reader/assets/specimen.html 含 "prettier-ignore"〕
