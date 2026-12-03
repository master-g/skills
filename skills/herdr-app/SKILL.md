---
name: herdr-app
description: 在 Herdr 桌面 App 里找到、读取、驱动其他终端和 agent。用户提到旁边、左侧或右侧的窗格，或让你给另一个 agent 发消息、等它干完时使用。
license: MIT
---

# herdr-app

Herdr 桌面 App 的终端由 herdr-core（命令 `herdr-core`，也叫 `hc`）托管。它和 `herdr` 命令连的是两个不同的服务：在 App 的窗格里 `HERDR_ENV` 为空，`herdr agent list` 也看不到这些终端。

1. 确认环境：进程链里有 `herdr-core`（`ps -o ppid=,comm= -p <pid>` 逐级向上），或 `herdr-app ls` 能列出 spaces。都不成立时改用 herdr 技能。
2. 运行 `herdr-app --skill`，按它打印的说明操作。说明由已安装的 App 生成，随版本更新。
3. 定位目标：`herdr-core ls --table` 列出终端和所在标签页；用户说的“旁边”指和你同一标签页的终端。动手前用 `herdr-core get <t>` 核对它的前台程序和状态。

只向用户指定的终端发送内容。启动新的 `claude`、`codex` 等进程仍按全局指令逐次取得确认。
