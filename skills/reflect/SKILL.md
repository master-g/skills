---
name: reflect
license: MIT
description: 复盘最近一周：工程仓库里找反复打补丁的地方，追架构根因，用前后对比的架构图给出结构性方案；home 或非工程目录里从我做过的选择中提炼高精准度的规则，免去重复决策。
disable-model-invocation: true
---

# reflect

复盘过去 7 天（用户给了别的时间窗口就用它），把反复出现的问题变成一次性的结构改动或规则，交给用户拍板。

## 选分支

按顺序判断，命中第一条即停：

1. 用户点名了某个项目或路径：对它做改动复盘。
2. 当前目录在 git 仓库里、不是 `$HOME`、有工程代码（`package.json`、`Cargo.toml`、`pyproject.toml`、`go.mod`、`Makefile` 这类构建清单，或源码目录），且窗口内有提交：做改动复盘。
3. 其余情况（home、非 git 目录、笔记库和文档库这类非工程目录、窗口内没有提交的仓库）：做选择复盘。

动手前用一句话告诉用户走哪支、窗口从哪天到哪天，然后读对应文件，照它一路做到出方案：

- 改动复盘：[references/code.md](references/code.md)
- 选择复盘：[references/choices.md](references/choices.md)

两支的门槛都以分支文件为准。没有方案过门槛时，如实告诉用户这一周没有值得动的地方，列出最接近门槛的一两条和它差在哪里，回合到此结束。

## 拍板

方案呈现之后，用提问工具（Claude Code 的 `AskUserQuestion`，Codex 的 `request_user_input`）让用户勾选采纳哪些：

- 用多选题，一个选项一个方案。label 写方案名；description 写它预防哪一类问题、证据有多少、代价或落点。
- 方案按证据强弱排序，你建议采纳的标「（推荐）」。
- 每题最多 4 个选项，方案多时拆成几道题，一次调用放不下就分轮问。

拿到答案后，回到分支文件的「采纳之后」。
