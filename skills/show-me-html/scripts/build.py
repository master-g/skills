#!/usr/bin/env python3
"""show-me-html 的合成与自检工具。

用法：
    python3 build.py page.html                # 内联资产 + 自检
    python3 build.py page.html --check-only   # 只跑自检，不改文件
    python3 build.py page.html --open         # 自检通过后用系统默认浏览器打开
    python3 build.py page.html --pdf          # 自检通过后出一份 A4 PDF

按下面的顺序做这几件事，然后自检：
  1. 把 LaTeX 公式编译成 MathML、Mermaid 源码编译成 SVG（需要 node，各自改写页面文件）。
  2. 把 show-me-html 自有 CSS 内联到 <!--SHOW-ME:CSS--> 处。
  3. 把用到的 lucide 图标从 sprite 里抽出来，替换 data-lucide="name"。
  4. 把作者 <img src> 指向的本地图片读进来写成 data URI，只留文件名（data-img-name）。
  5. 把代码引用（<pre><code data-src="路径" data-lines="N-M">）按运行构建命令的目录读进代码块，
     写上来源标注和起始行号；每次构建都按文件当前内容刷新。
  6. 重算运行时脚本，整块放到 <!--SHOW-ME:JS--> 处，依次是：
     页面用到需要 JS 的组件时的 basecoat JS；页面有 data-chart 时的图表运行时；
     按页面实际出现的 language-* 内联的语法高亮（只带上用到的语言）；
     <body> 带 data-reply 时的回复运行时 assets/reply.js（决定块作答、按节评论、汇总回复）；
     最后是骨架行为脚本 assets/shell.js（主题切换、目录、Markdown 导出等）。
     每次构建重算：加了就补，删了就去，旧页面重建也拿到最新骨架。

对已合成的文件重复运行是安全的：占位符已消失时只跑自检。
"""

import argparse
import base64
import re
import sys
from collections import namedtuple
from pathlib import Path
from html import escape
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

ASSETS = Path(__file__).resolve().parent.parent / "assets"
VENDOR = ASSETS / "vendor"
CSS_PATH = ASSETS / "show-me.css"
RECIPES = (
    "approach-compare", "visual-directions", "code-review", "pr-writeup",
    "code-understanding", "design-system-ref", "component-variants",
    "animation-proto", "interaction-proto", "status-report", "incident-report",
    "implementation-plan", "slide-deck", "flowchart", "svg-illustrations",
    "feature-explainer", "concept-explainer", "triage-board", "config-editor",
    "text-tuner", "share-card",
)

CSS_SLOT = "<!--SHOW-ME:CSS-->"
JS_SLOT = "<!--SHOW-ME:JS-->"
JS_BEGIN = "<!--SHOW-ME:JS:BEGIN-->"
JS_END = "<!--SHOW-ME:JS:END-->"
JS_BLOCK_RE = re.compile(re.escape(JS_BEGIN) + r".*?" + re.escape(JS_END), re.S)
CSS_MARK = 'data-show-me="css"'
JS_MARK = 'data-show-me="js"'
HL_MARK = 'data-show-me="hl"'
CHART_MARK = 'data-show-me="charts"'
CHART_JS = ASSETS / "charts.js"
MATH_MARK = 'data-show-me="math"'
SHELL_MARK = 'data-show-me="shell"'
SHELL_JS = ASSETS / "shell.js"
# 骨架脚本改为构建注入之前，页面带着从 shell.html 复制来的普通 <script>；按各版本骨架块的段首注释认出来，重建时删掉
LEGACY_SHELL_RE = re.compile(r"[ \t]*<script>\s*/\* ── (?:定尺卡|滑块填充|代码工具条|主题三态切换).*?</script>[ \t]*\n?", re.S)
REPLY_MARK = 'data-show-me="reply"'
REPLY_JS = ASSETS / "reply.js"
# 回复能力的开关：<body> 开标签上的 data-reply。后面不能紧跟 -，免得 data-reply-xxx 一类属性误开
REPLY_FLAG_RE = re.compile(r"<body\b[^>]*\sdata-reply(?![\w-])", re.I)
# 页面带的初始状态（components.md「读者状态与初始状态」）：不执行的读者原文，自检不把它当页面的标记、脚本或样式。
# 与运行时的选择器一致，要同时有 data-reply-state 和 type="application/json"
REPLY_STATE_RE = re.compile(r"<script\b(?=[^>]*\sdata-reply-state(?![\w-]))(?=[^>]*\stype=[\"']application/json[\"'])"
                            r"[^>]*>.*?</script>", re.S | re.I)
MATH_SCRIPT = Path(__file__).resolve().parent / "math.mjs"
MERMAID_SCRIPT = Path(__file__).resolve().parent / "mermaid.mjs"
# Mermaid 源码留在页面里，每次构建都从它重新编译（见 mermaid.mjs）。开标签写法不对的源码 mermaid.mjs 认不出，
# 检查用宽松的写法把这些也数进来
MERMAID_ANY_RE = re.compile(r'<pre\b[^>]*\bclass="[^"]*\bmermaid\b')
MERMAID_DONE = '<div class="mermaid-figure">'
# 作者写 LaTeX：行内 \( … \) 或 $ … $（pandoc 规则），块级 \[ … \] 或 $$ … $$。
MATH_DELIM_RE = re.compile(r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?:^|[^\\$])\$(?=\S)[^$\n]*?\S\$(?!\d)")
CODE_ISLAND_RE = re.compile(r"<(pre|code|script|style)\b[\s\S]*?</\1\s*>", re.I)

# 需要 basecoat JS 才能工作的组件。命中任一即内联 JS。
JS_COMPONENTS = (
    "dropdown-menu", "popover", "select", "combobox", "command",
    "sidebar", "drawer", "tabs", "toaster", "chart",
)

# 页面自己写死的颜色。show-me-html 自有 CSS 不算。
SYSTEM_STYLE_RE = re.compile(r'<style data-show-me="(?:css|palette|math)"[^>]*>.*?</style>', re.S)
SYSTEM_CSS_RE = re.compile(r'<style data-show-me="css"[^>]*>.*?</style>', re.S)
SYSTEM_SCRIPT_RE = re.compile(r'<script data-show-me="(?:js|hl|charts|reply|shell)"[^>]*>.*?</script>', re.S)
# 剥初始状态时系统脚本整段跳过：回复运行时的注释里写着初始状态的开标签，单用 REPLY_STATE_RE 会从那里吃进运行时源码
REPLY_STATE_OR_SYSTEM_RE = re.compile(f"({SYSTEM_SCRIPT_RE.pattern})|{REPLY_STATE_RE.pattern}", re.S | re.I)


def without_system(html):
    """去掉系统脚本和系统样式，只留作者写的标记。等长换成空格：在结果上解析出的偏移在原文上照样可用。"""
    blank = lambda m: " " * len(m.group(0))
    return SYSTEM_STYLE_RE.sub(blank, SYSTEM_SCRIPT_RE.sub(blank, html))


HARDCODED_COLOR_RE = re.compile(
    r'(?::|=")\s*(#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|oklch\()'
)

ICON_RE = re.compile(
    r'<(?P<tag>i|span)(?P<pre>[^>]*?)\sdata-lucide="(?P<name>[a-z0-9-]+)"(?P<post>[^>]*?)>\s*</(?P=tag)>'
)
SYMBOL_RE = re.compile(r'<symbol id="([a-z0-9-]+)"[^>]*>(.*?)</symbol>', re.S)

# ── 语法高亮（@speed-highlight/core，CC0）──────────────────────────────────
# 只发 class（shj-syn-*），颜色由骨架的 --syn-* token 给，两套主题各一组。
HL_DIR = VENDOR / "shj"
CODE_LANG_RE = re.compile(r'<code[^>]*\bclass="[^"]*\blanguage-([\w+-]+)')
# 页面里写的语言名 -> vendor/shj/languages 里的文件名
HL_ALIASES = {
    "rust": "rs", "golang": "go", "python": "py", "javascript": "js", "typescript": "ts",
    "jsx": "js", "tsx": "ts", "shell": "bash", "sh": "bash", "zsh": "bash", "console": "bash",
    "yml": "yaml", "markdown": "md", "dockerfile": "docker", "htm": "html", "jsonc": "json",
    "kotlin": "kt", "kts": "kt",
}
# diff 由页面自己的 .d-add / .d-del 着色，text/plain 是结构视图（调用树、文件树）—— 都不碰
HL_SKIP = {"diff", "text", "plain", "plaintext", "txt"}


# ── 原生控件 ────────────────────────────────────────────────────────────
# 和 <section> 那条闸是同一种失败模式：没命中选择器，不报错，只是难看。
# show-me.css 同时覆盖裸 range、`.field` 和 `.input` 包裹。这道闸防止有人误删或改窄
# 裸控件规则，导致自定义壳里的滑块退回系统外观。
NATIVE_CONTROLS = {
    "range": (r'<input[^>]+type="range"', r"input\[type=.range.\]::-webkit-slider-runnable-track"),
}


def check_native_controls(html, warns):
    for name, (uses, styled) in NATIVE_CONTROLS.items():
        if re.search(uses, html, re.I) and not re.search(styled, html):
            warns.append(
                f"页面用了原生 {name} 控件，但 show-me.css 没有裸 `input[type={name}]` 样式："
                "自定义壳里的控件会落回系统外观；恢复 owned CSS 的裸控件规则。")


def check_accessible_authored_controls(html, errors):
    """拦截两种窄而可证的鼠标专用控件；复杂委托交互仍由人工门禁负责。"""
    markup = re.sub(r"<(?:script|style)\b[^>]*>.*?</(?:script|style)>", "", html, flags=re.I | re.S)
    for tag in re.findall(r"<input\b[^>]*>", markup, flags=re.I):
        input_type = re.search(r'\btype=["\']([^"\']+)', tag, flags=re.I)
        if input_type and input_type.group(1).lower() == "hidden":
            continue
        hidden = re.search(r"\shidden(?:\s|=|/?>)", tag, flags=re.I) or re.search(
            r'\bstyle=["\'][^"\']*(?:display\s*:\s*none|visibility\s*:\s*hidden)',
            tag,
            flags=re.I,
        )
        if hidden and "data-accessible-replacement" not in tag:
            errors.append(
                "隐藏原生控件没有可访问替代：保留原生控件可聚焦，或在完成等价键盘/ARIA 控件后"
                "加 data-accessible-replacement 记录该契约"
            )
            break

    for match in re.finditer(
        r"<(div|span|li|section|article|svg|g|path)\b([^>]*)>", markup, flags=re.I
    ):
        attrs = match.group(2)
        if not re.search(r"\bonclick\s*=", attrs, flags=re.I):
            continue
        role = re.search(r'\brole=["\'](button|link)["\']', attrs, flags=re.I)
        focusable = re.search(r'\btabindex=["\']?0["\']?', attrs, flags=re.I)
        keyboard = re.search(r"\bonkey(?:down|up|press)\s*=", attrs, flags=re.I)
        if not (role and focusable and keyboard):
            errors.append(
                f"非语义元素 <{match.group(1)}> 只有点击路径：改用 button/a，或同时提供"
                " role、tabindex=0 与键盘处理"
            )
            break


# ── 在默认浏览器里打开（--open）────────────────────────────────────
def open_page(path):
    """用系统默认浏览器打开生成好的页面。返回 True 表示已发起。"""
    import shutil
    import subprocess

    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
        return True
    import os

    if os.name == "nt":
        # os.startfile 是 Windows 的 ShellExecute，走的就是「默认浏览器/默认关联程序」
        startfile = getattr(os, "startfile", None)
        if startfile:
            startfile(str(path))
            return True
        return False
    # Linux / BSD / WSL：xdg-open 是桌面标准；WSL 下优先 wslview（wslu），
    # 它会把路径翻译成 Windows 侧 UNC 路径再用宿主默认浏览器打开
    for cmd in ("wslview", "xdg-open"):
        exe = shutil.which(cmd)
        if exe:
            subprocess.run([exe, str(path)], check=False)
            return True
    return False


# ── 字体栈 ──────────────────────────────────────────────────────────────
# 字体是这样一类东西：写错的表现不是崩，是变丑，而变丑没有退出码。家族名少一个词
# （"Source Han Serif SC" 少了 " VF"）浏览器不报错，安静地落到栈里下一个系统字体，
# 中文从此一直是 Songti SC —— 直到有人觉得「怎么这么细」。所以把「栈里每个家族名
# 都必须有出处」变成一道闸。
#
# 出处有两种：在下面这张已知名单里，或者页面自己有对应的 @font-face。
# 名单只收真实存在的家族名；拿不准的新字体请连 @font-face 一起加。
KNOWN_FAMILIES = {
    # 拉丁 / 系统
    "Segoe UI", "Helvetica Neue", "Times New Roman", "Iowan Old Style",
    "SF Mono", "SFMono-Regular", "Liberation Mono", "JetBrains Mono",
    "JetBrains Maple Mono", "Cascadia Code", "Fira Code", "IBM Plex Mono",
    "IBM Plex Sans", "Newsreader",
    # 数学（本机装了哪支用哪支；一支都没有时落到 math 通用族再到衬线）
    "Latin Modern Math", "STIX Two Math", "Cambria Math", "Noto Sans Math",
    # 中文
    "PingFang SC", "PingFang TC", "Hiragino Sans GB", "Microsoft YaHei",
    "Songti SC", "STSong", "STHeiti", "SimSun", "SimHei",
    "Source Han Serif SC VF", "Source Han Serif SC",
    "Source Han Sans SC VF", "Source Han Sans SC",
    "Noto Serif CJK SC", "Noto Serif SC", "Noto Sans CJK SC", "Noto Sans SC",
    "LXGW WenKai", "Sarasa Gothic SC", "Sarasa Mono SC",
    # 日文 / 韩文
    "Hiragino Mincho ProN", "Yu Mincho", "Noto Serif JP", "Apple SD Gothic Neo",
}
FONT_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com"}
# 通用族。字体栈必须以其中之一收尾，否则最后一步匹配失败时落到浏览器默认字体
GENERIC_FAMILIES = {"serif", "sans-serif", "monospace", "cursive", "fantasy",
                    "system-ui", "ui-serif", "ui-sans-serif", "ui-monospace",
                    "ui-rounded", "math", "emoji", "fangsong"}
GF_FAMILY_RE = re.compile(r"family=([^:&]+)")
FONT_TOKEN_RE = re.compile(r"--font-[a-z-]+\s*:([^;]+);")
FACE_FAMILY_RE = re.compile(r"@font-face\s*\{[^}]*?font-family:\s*[\"\']([^\"\']+)", re.S)


def check_font_stacks(html, warns, errors):
    declared = set(FACE_FAMILY_RE.findall(html))

    # 网络字体：取不到时必须还有得可落。这是「自包含」这条规矩为字体开的口子的代价。
    webfonts = set()
    for href in re.findall(r'href="https?://fonts\.googleapis\.com/[^"]+"', html):
        for fam in GF_FAMILY_RE.findall(href.replace("&amp;", "&")):
            webfonts.add(fam.replace("+", " "))

    stacks = {}
    for m in re.finditer(r"(--font-[a-z-]+)\s*:([^;]+);", html):
        raw = re.sub(r"/\*.*?\*/", " ", m.group(2), flags=re.S)
        stacks[m.group(1)] = [x.strip().strip("\"'") for x in raw.split(",") if x.strip()]

    for token, families in stacks.items():
        if families[-1] not in GENERIC_FAMILIES:
            errors.append(
                f"{token} 没有以通用族收尾（现在是 `{families[-1]}`）："
                "栈里每一个都没匹配上时会落到浏览器默认字体，中文尤其难看。"
                "结尾补 serif / sans-serif / monospace")
        for i, fam in enumerate(families):
            if fam in webfonts and not any(f not in webfonts for f in families[i + 1:]):
                errors.append(
                    f"{token} 里的网络字体 `{fam}` 后面没有任何本地兜底："
                    "Google Fonts 取不到时（离线、被墙、请求失败）这个位置就空了。"
                    "网络字体后面必须跟系统字体，再以通用族收尾")

    seen = set()
    for m in FONT_TOKEN_RE.finditer(html):
        for family in re.findall(r"[\"\']([^\"\']+)[\"\']", m.group(1)):
            if family in KNOWN_FAMILIES or family in declared or family in seen:
                continue
            seen.add(family)
            warns.append(
                f"字体栈里的 \"{family}\" 既不在已知家族名单里，页面也没有对应的 "
                "@font-face：写错一个字母的表现是静默回退到下一个字体，不会报错。"
                "确认名字无误就把它加进 build.py 的 KNOWN_FAMILIES")
    # local() 引用的家族名同样是「写错就静默失效」，一并核一遍
    for family in re.findall(r"local\(\s*[\"\']([^\"\']+)[\"\']\s*\)", html):
        if family not in KNOWN_FAMILIES and family not in seen:
            seen.add(family)
            warns.append(
                f"@font-face 的 local(\"{family}\") 不在已知家族名单里："
                "这个名字要是错的，这条 src 就是死的，而页面看起来一切正常")


# ── SVG 图 ─────────────────────────────────────────────────────────────
# references/diagrams.md 里能机械判定的两条：斜线直连（规则 1）与无障碍契约。
# lucide 图标不查：那是 24×24 的装饰性 path，斜线、无 <title> 都是它的正常形态。
# 几何级规则（遮罩重叠、6–10px 间隙）要解析坐标，留在眼睛关，脚本不查。
SVG_BLOCK_RE = re.compile(r"<svg\b([^>]*)>(.*?)</svg>", re.S | re.I)
LINE_TAG_RE = re.compile(r"<line\b[^>]*?/?>", re.I)
LINE_ATTR_RE = re.compile(r'\b(x[12]|y[12])="(-?[\d.]+)"')
SVG_ID_RE = re.compile(r'\sid="([^"]+)"')


def check_svgs(html, warns, errors):
    for m in SVG_BLOCK_RE.finditer(html):
        attrs, body = m.group(1), m.group(2)
        if "lucide" in attrs or 'aria-hidden="true"' in attrs:
            continue
        missing = []
        if 'role="img"' not in attrs:
            missing.append('role="img"')
        if "aria-labelledby" not in attrs:
            missing.append("aria-labelledby")
        if not re.search(r"<title[\s>]", body):
            missing.append("<title>")
        if not re.search(r"<desc[\s>]", body):
            missing.append("<desc>")
        compiled = bool(re.search(r'\bclass="[^"]*\bpele\b', attrs))  # Mermaid 图，mermaid.mjs 的产物
        if missing and compiled:
            warns.append("有一幅 Mermaid 图没写 accTitle / accDescr：读屏器和「复制为 Markdown」拿不到这幅图的内容。"
                         "在源码里图型声明的下一行加 accTitle: 一句话标题 和 accDescr: 节点与流向的文字版"
                         "（references/diagrams.md「Mermaid 图」）")
        elif missing:
            snippet = re.sub(r"\s+", " ", m.group(0)[:80]).strip()
            warns.append(f"SVG 图缺少 {'、'.join(missing)}（{snippet}…）：读屏器拿不到这张图的内容。"
                         "契约见 references/diagrams.md「无障碍 SVG 契约」；"
                         "纯装饰图写 aria-hidden=\"true\"")
        if compiled:
            continue  # 连线由 pele 排，不按手绘图的连线规则查
        diagonals = []
        for line in LINE_TAG_RE.findall(body):
            nums = dict(LINE_ATTR_RE.findall(line))
            if len(nums) < 4:
                continue
            try:
                x1, y1, x2, y2 = (float(nums[k]) for k in ("x1", "y1", "x2", "y2"))
            except ValueError:
                continue
            if x1 != x2 and y1 != y2:
                diagonals.append(f"({x1:g},{y1:g})→({x2:g},{y2:g})")
        if diagonals:
            shown = "、".join(diagonals[:3]) + (f" 等 {len(diagonals)} 处" if len(diagonals) > 3 else "")
            errors.append(f"SVG 里有斜线直连：{shown}。不共轴的节点之间必须走圆角直角肘形线"
                          "（references/diagrams.md 规则 1 有 path 公式），斜线没有例外")

    # 同一张图画宽窄两版时最容易撞 id：url(#arrow) 会指向排在前面、可能正被隐藏的那一版
    ids = [i for m in SVG_BLOCK_RE.finditer(html) for i in SVG_ID_RE.findall(m.group(0))]
    dup = list(dict.fromkeys(i for i in ids if ids.count(i) > 1))
    if dup:
        errors.append(f"SVG 里有重复 id：{'、'.join(dup[:5])}。marker 引用会指错图、读屏会读错标题；"
                      "每张图（含宽窄两版）的 id 用各自的前缀（references/diagrams.md「窄屏另画一版」）")


# ── <main> 直接子元素 ────────────────────────────────────────────────────
# 骨架的间距节奏全部挂在 `main > section > * + *` 上（56/40/20/12 四级）。
# 内容不包 section 时这四条规则一条都不命中，整页间距塌成零 —— 而且只有人眼看得出来。
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img",
             "input", "link", "meta", "param", "source", "track", "wbr"}


class MainChildren(HTMLParser):
    """收集 <main> 的直接子元素标签名（按出现顺序，可重复）。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth: int | None = None  # None 还没进 main，0 表示已经出来了
        self.children: list[str] = []

    def _inside(self):
        return self.depth is not None and self.depth > 0

    def handle_starttag(self, tag, attrs):
        if self.depth is None:
            if tag == "main":
                self.depth = 1
            return
        if not self._inside():
            return
        if self.depth == 1:
            self.children.append(tag)
        if tag not in VOID_TAGS:
            self.depth += 1

    def handle_startendtag(self, tag, attrs):
        if self._inside() and self.depth == 1:
            self.children.append(tag)

    def handle_endtag(self, tag):
        if self.depth is None or self.depth <= 0 or tag in VOID_TAGS:
            return
        self.depth -= 1


def main_children(html):
    p = MainChildren()
    p.feed(html)
    return p.children


# ── 决定块（components.md「决定块」）────────────────────────────────────
class DecisionBlocks(HTMLParser):
    """收集 <fieldset class="decision"> 的标识、问题文字和选项（单选框 / 复选框，是否建议项，选项名）。
    选项名的取法同 reply.js：所在 <label> 的文字去掉 <small> 说明，空白折叠；不在 label 里的取 value。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.depth = 0  # 当前决定块内 fieldset 的嵌套层数，0 表示不在块里
        self.in_legend = False
        self.label = None  # 当前 <label>：{"text": 文字, "inputs": 里面的选项}
        self.in_small = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "fieldset":
            classed = "decision" in (a.get("class") or "").split()
            if self.depth:
                self.depth += 1
            elif classed or "data-decision" in a:
                self.depth = 1
                self.blocks.append({"id": (a.get("data-decision") or "").strip(), "question": "", "inputs": [],
                                    "classed": classed})
            return
        if not self.depth:
            return
        kind = (a.get("type") or "").lower()
        if tag == "legend":
            self.in_legend = True
        elif tag == "label":
            self.label = {"text": "", "inputs": []}
        elif tag == "small":
            self.in_small += 1
        elif tag == "input" and kind in ("radio", "checkbox"):
            option = {"kind": kind, "suggested": "data-suggested" in a, "title": a.get("value") or ""}
            self.blocks[-1]["inputs"].append(option)
            if self.label:
                self.label["inputs"].append(option)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "fieldset" and self.depth:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "legend":
            self.in_legend = False
        elif tag == "small" and self.in_small:
            self.in_small -= 1
        elif tag == "label" and self.label:
            for option in self.label["inputs"]:
                option["title"] = self.label["text"]
            self.label = None
        elif tag == "fieldset" and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            return
        if self.in_legend:
            self.blocks[-1]["question"] += data
        if self.label and not self.in_small:
            self.label["text"] += data


def check_decisions(authored, errors):
    """决定块的标记契约。authored 是去掉注释和系统脚本后作者写的标记（回复运行时的源码里也写着开关，不能算页面的）。
    markup 里写死的选中状态是作者的事（应当都不选中），这里不查。"""
    parser = DecisionBlocks()
    parser.feed(authored)
    blocks = parser.blocks
    if not blocks:
        return
    if not reply_enabled(authored):
        errors.append(f"页面有 {len(blocks)} 个决定块，但 <body> 没有 data-reply：决定块要靠回复运行时作答和汇总，"
                      "在 <body> 上加 data-reply 开启回复能力，或删掉决定块（components.md「决定块」）")
    for i, b in enumerate(blocks, 1):
        b["question"] = re.sub(r"\s+", " ", b["question"]).strip()
        b["shown"] = f"「{b['question']}」" if b["question"] else f"第 {i} 个"
    seen = {}
    for b in blocks:
        if not b["id"]:
            errors.append(f"决定块{b['shown']}缺少 data-decision 标识：每个决定块写一个页内唯一的标识，"
                          "回复和读者保存的作答都按它对应")
            continue
        seen.setdefault(b["id"], []).append(b)
    for ident, same in seen.items():
        if len(same) > 1:
            errors.append(f"决定块标识 {ident} 重复：{''.join(b['shown'] for b in same)}。每个决定块的 data-decision 页内唯一")
    for b in blocks:
        name = b["id"] or b["shown"]
        if not b["classed"]:
            errors.append(f"决定块 {name} 的 <fieldset> 缺少 class=\"decision\"：运行时、样式和导出都按这个 class 认决定块，"
                          "漏写时这个决定不会进回复")
        n = len(b["inputs"])
        if not 2 <= n <= 6:
            errors.append(f"决定块 {name} 有 {n} 个选项：要 2 到 6 个，每个选项是 <label> 里的一个单选框或复选框")
        kinds = {o["kind"] for o in b["inputs"]}
        if len(kinds) > 1:
            errors.append(f"决定块 {name} 混用了单选框和复选框：单选全用 type=\"radio\"，多选全用 type=\"checkbox\"")
        elif kinds == {"radio"}:
            picked = sum(1 for o in b["inputs"] if o["suggested"])
            if picked != 1:
                errors.append(f"单选决定块 {name} 的建议项有 {picked} 个：要恰好 1 个，在建议的那个选项的 <input> 上写 data-suggested")
        titles = [re.sub(r"\s+", " ", o["title"]).strip() for o in b["inputs"]]
        for title in dict.fromkeys(t for t in titles if titles.count(t) > 1):
            errors.append(f"决定块 {name} 的选项名「{title}」重复：回复和读者保存的作答按选项名对应选项，"
                          "同一个决定块里每个选项的名字（<label> 里去掉 <small> 说明后的文字）要不同")


# ── 自造 grid 容器 ──────────────────────────────────────────────────
# 隐式轨道溢出（anti-patterns.md #3）：`display: grid` 不写
# `grid-template-columns` 时，隐式 auto 轨道按内容 max-content 计宽，
# 窄屏时文档宽超出视口（实测 500px 视口被撑到 596px）。
# 渲染关只能抓到溢出症状，这条指根因。
# 选择器只从文本开头或 { } 之后起算：不锚定时，每个起点都会把一长段无花括号的文本
# （内联 base64 图片、长正文）扫到底再失败，耗时随长度平方增长，1.6 MB 的页面会卡死。
RULE_BLOCK_RE = re.compile(r"(?:^|(?<=[{}]))([^{}]+)\{([^{}]*)\}")
AUTHORED_STYLE_RE = re.compile(r"<style\b[^>]*>(.*?)</style>", re.S | re.I)


def check_grid_tracks(html, warns):
    seen = set()
    for css in AUTHORED_STYLE_RE.findall(SYSTEM_STYLE_RE.sub("", html)):
        for m in RULE_BLOCK_RE.finditer(css):
            # 先剥 CSS 注释再判断：注释里提到 grid-template-columns 字样不能算写了模板
            body = re.sub(r"/\*.*?\*/", " ", m.group(2))
            if not re.search(r"display\s*:\s*grid", body):
                continue
            if re.search(r"grid-template-columns|grid-template-areas", body):
                continue
            sel = re.sub(r"\s+", " ", m.group(1)).strip()[:60]
            if sel in seen:
                continue
            seen.add(sel)
            warns.append(
                f"`{sel}` 是 grid 但没写 grid-template-columns：隐式 auto 轨道按内容"
                " max-content 计宽，窄屏会横向溢出。单列写 1fr，多列抄 layouts.md 里"
                "带 minmax(min(100%,…),…) 的写法（anti-patterns.md #3）")


# ── 本地图片（components.md「图片」）──────────────────────────────────────
# 作者写 <img src="路径" alt="…">，构建时读进文件写成 data URI，成品仍是一个文件。
# 成品里只留文件名（data-img-name），不留目录：转发时不泄露本机路径。
IMAGE_MAX_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml"}


# 图片内联和代码引用都不读进页面的东西，免得写错的路径把私密内容带进要转发的页面。
# 存放密钥和登录信息的目录：绝对路径（解析符号链接前后任一）的任何一层是它们时不读，见 in_secret_dir
SECRET_DIRS = (".git", ".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".password-store")
# 常用来放凭据的文件名（代码引用用；图片只认图片扩展名，碰不到这些）：.env 与 .env.*（模板 .env.example、.env.sample、
# .env.template、.env.dist 除外）、几种包管理器和 netrc 的登录配置、ssh-keygen 默认名的私钥（.pub 是公钥，不算）、证书与密钥库
SECRET_FILE_RE = re.compile(r"\.env(?:\.(?!(?:example|sample|template|dist)$).*)?|\.netrc|\.npmrc|\.pypirc"
                            r"|id_(?:rsa|dsa|ecdsa|ed25519|xmss)(?:_sk)?|.*\.(?:pem|key|p12|pfx)", re.I)
# SVG 是文本，另扫一遍：私钥头、常见令牌前缀（含 JWT）、带密码的 URL。不扫 password = "…" 这类字面量：
# 表单示意图里的字段标签会误中。区分大小写：不分大小写时 SVG 里内嵌的 base64 更容易偶然命中（AKIA、AIza 这两类仍有极小的概率）
SECRET_TEXT_RE = re.compile(
    r"://[^\s:@/\"'`$<>{}]*:[^\s@/\"'`$<>{}]+@|sk-ant-|sk-[A-Za-z0-9]{32,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|xox[abeprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,}"
    r"|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.")
# SVG 开头允许 BOM、空白、XML 声明、注释和 DOCTYPE，再是 <svg 根元素。占有量词：不回溯，注释多的非 SVG 文件也不卡
SVG_START_RE = re.compile(r"\ufeff?(?:\s|<\?xml.*?\?>|<!--.*?-->|<!DOCTYPE[^\[>]*(?:\[.*?\]\s*)?>)*+<svg(?=[\s>/])", re.S | re.I)


def in_secret_dir(*paths):
    """任一路径的任何一层是 SECRET_DIRS 里的目录。调用方把解析符号链接前后的绝对路径都传进来；
    比较时不分大小写：不区分大小写的卷上 .SSH 打开的就是 .ssh。"""
    return any(part.lower() in SECRET_DIRS for p in paths for part in p.parts)


def read_file_bytes(path, what):
    """读文件的全部字节；读不了时抛 ValueError，消息以 what（「图片 x」「代码引用 x」）开头。"""
    try:
        return path.read_bytes()
    except OSError as e:
        raise ValueError(f"{what} 读不了（{e.strerror}）：检查文件权限") from None


def is_avif(b):
    """开头是 ftyp 盒，主品牌或兼容品牌里有 avif / avis（主品牌常是 mif1、msf1，avif 只出现在兼容品牌里）。"""
    if b[4:8] != b"ftyp":
        return False
    end = min(int.from_bytes(b[:4], "big"), len(b))
    brands = [b[8:12]] + [b[i:i + 4] for i in range(16, end - 3, 4)]
    return b"avif" in brands or b"avis" in brands


IMAGE_MAGIC = {
    "image/png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda b: b[:6] in (b"GIF87a", b"GIF89a"),
    "image/webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
    "image/avif": is_avif,
    "image/svg+xml": lambda b: bool(SVG_START_RE.match(b[:65536].decode("utf-8", "replace"))),
}


# http(s): 后面的斜杠可多可少、可以是反斜杠，浏览器都按远程地址解析；没有协议时两个斜杠起头是协议相对地址
REMOTE_REF_RE = re.compile(r"(?:https?:|(?=[/\\]{2}))[/\\]*([^/\\?#\s]*)", re.I)


def ref_place(ref):
    """地址指向哪里：("local", None) 是本机文件（file: 也算）；("remote", 主机名) 会联网；
    (None, None) 是空串、页内片段、data: 这类不加载别处内容的地址。"""
    ref = ref.strip()
    if not ref or ref.startswith("#"):
        return None, None
    if m := REMOTE_REF_RE.match(ref):
        return "remote", m.group(1).lower()
    scheme = re.match(r"([a-z][a-z0-9+.-]+):", ref, re.I)  # 两个字母起：Windows 盘符不算协议
    return ("local", None) if not scheme or scheme.group(1).lower() == "file" else (None, None)


def is_local_ref(ref):
    return ref_place(ref)[0] == "local"


StartTag = namedtuple("StartTag", "start text name attrs")  # 起始偏移、开标签原文、标签名、属性字典


class TagsAndStyles(HTMLParser):
    """作者标记里每个开标签（tags，StartTag 列表），以及每个 <style> 的内容（styles）。
    注释和 <script> 里的不算。"""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.lines = [0] + [m.end() for m in re.finditer("\n", html)]
        self.tags, self.styles = [], []
        self.in_style = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        line, col = self.getpos()
        self.tags.append(StartTag(self.lines[line - 1] + col, self.get_starttag_text(), tag, dict(attrs)))
        self.in_style = tag == "style"

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.in_style = False

    def handle_endtag(self, tag):
        self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.styles.append(data)


# 开标签里的一个属性；从标签名后逐个匹配，引号里的内容整体跳过
TAG_ATTR_RE = re.compile(r"""(\s+)([^\s"'>/=]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?""")


def rewrite_attrs(tag, edit, extra=""):
    """逐个改写开标签的属性：edit(小写属性名, 匹配) 返回写回的文本（原样写回是 m.group(0)，删掉是空串），
    extra 接在最后一个属性后面。"""
    pos = re.match(r"<[^\s>/]+", tag).end()
    parts = [tag[:pos]]
    while m := TAG_ATTR_RE.match(tag, pos):
        parts.append(edit(m.group(2).lower(), m))
        pos = m.end()
    return "".join(parts) + extra + tag[pos:]


def splice(html, edits):
    """按 (起, 止, 新文本) 依次替换 html 的片段；edits 按位置排好、互不重叠。"""
    out, last = [], 0
    for start, end, text in edits:
        out += [html[last:start], text]
        last = end
    out.append(html[last:])
    return "".join(out)


def with_inlined_src(tag, name, uri):
    """把 <img> 开标签的 src 换成 data URI，前面写 data-img-name；其余属性原样保留。"""
    def edit(key, m):
        if key == "src":
            return f'{m.group(1)}data-img-name="{escape(name)}" src="{uri}"'
        return "" if key == "data-img-name" else m.group(0)
    return rewrite_attrs(tag, edit)


def resolve_image(ref, base_dir):
    """把 <img src> 的本地引用读成 data URI；有问题时抛 ValueError，消息说明原因。
    ? 和 # 之后的查询串、片段不是文件名的一部分（和浏览器一样）；文件名里真有这两个字符时写成 %3F、%23。"""
    relative = False
    if ref.lower().startswith("file:"):
        path = Path(unquote(urlsplit(ref).path))
    else:
        local = unquote(re.split(r"[?#]", ref, maxsplit=1)[0])
        if local.startswith("~/"):
            path = Path.home() / local[2:]
        else:
            relative = not local.startswith("/")
            path = base_dir / local
    mime = IMAGE_TYPES.get(path.suffix.lower())
    if not mime:
        raise ValueError(f"图片 {ref} 的扩展名不是受支持的图片格式：支持 {' '.join(IMAGE_TYPES)}")
    try:
        real = path.resolve(strict=True)
    except OSError:
        where = f"（相对路径按页面所在目录 {base_dir} 解析）" if relative else f"（解析为 {path}）"
        raise ValueError(f"找不到图片 {ref}{where}：确认文件存在，或改写成绝对路径") from None
    if in_secret_dir(path, real):
        raise ValueError(f"图片 {ref} 位于存放密钥或登录信息的目录（{' '.join(SECRET_DIRS)}），不内联：先把图片复制到别处")
    if not real.is_file():
        raise ValueError(f"图片 {ref} 不是文件")
    size = real.stat().st_size
    if size > IMAGE_MAX_BYTES:
        raise ValueError(f"图片 {ref} 有 {size / 1048576:.1f} MB，单张上限 {IMAGE_MAX_BYTES // 1048576} MB：先裁剪或压缩再放")
    data = read_file_bytes(real, f"图片 {ref}")
    if not IMAGE_MAGIC[mime](data):
        kind = "SVG" if mime == "image/svg+xml" else mime.split("/")[1].upper()
        raise ValueError(f"图片 {ref} 的扩展名是 {path.suffix}，内容不是 {kind}：改名的其他文件不会被内联，换成真正的图片文件")
    if mime == "image/svg+xml" and SECRET_TEXT_RE.search(data.decode("utf-8", "replace")):
        raise ValueError(f"图片 {ref} 看起来含有密钥、令牌或密码，不内联：删掉这段文本再放")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}", path.name


def inline_images(html, base_dir, errors):
    """把作者标记里 <img src> 指向的本地图片内联。已是 data: 的原样保留（重复构建不变）。返回 (新页面, 内联张数)。"""
    edits = []
    for tag in TagsAndStyles(without_system(html)).tags:
        ref = tag.attrs.get("src")
        if tag.name != "img" or ref is None or not is_local_ref(ref):
            continue
        try:
            uri, name = resolve_image(ref.strip(), base_dir)
        except ValueError as e:
            errors.append(str(e))
            continue
        edits.append((tag.start, tag.start + len(tag.text), with_inlined_src(tag.text, name, uri)))
    return splice(html, edits), len(edits)


# ── 代码引用（components.md「代码引用」）────────────────────────────────────
# 作者写 <pre><code data-src="路径" data-lines="18-30"></code></pre>，构建时把文件的这几行读进 <code>。
# 构建器写的东西都带自己的标记，重建时认得出来、整块换掉：<code> 上的 data-src-start（起始行号，也是「已填充」的标记）
# 与 data-src-lang（推断出的语言，作者没写 language-* 时才有），<pre> 里 <code> 之前的来源标注 <span data-src-label>。
CODE_REF_WARN_LINES = 40
CODE_REF_MAX_LINES = 200
# 扩展名 -> vendor/shj/languages 里的语法名；不在表里的按纯文本（language-text）
CODE_REF_LANGS = {
    ".ts": "ts", ".tsx": "ts", ".mts": "ts", ".cts": "ts", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".py": "py", ".rs": "rs", ".go": "go", ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".hpp": "c",
    ".java": "java", ".kt": "kt", ".kts": "kt", ".lua": "lua", ".pl": "pl", ".sql": "sql",
    ".css": "css", ".html": "html", ".htm": "html", ".xml": "xml", ".svg": "xml", ".json": "json",
    ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".ini": "ini", ".md": "md", ".csv": "csv",
    ".sh": "bash", ".bash": "bash", ".zsh": "bash", ".mk": "make", ".log": "log",
}
CODE_REF_NAMES = {"makefile": "make", "gnumakefile": "make", "dockerfile": "docker"}
CODE_LABEL_RE = re.compile(r"<span\b[^>]*\sdata-src-label(?![\w-])[^>]*>[^<]*</span>", re.I)
CODE_END_RE = re.compile(r"</code\s*>", re.I)
CodeRef = namedtuple("CodeRef", "tag pre_end content_start content_end")  # <code> 开标签、<pre> 开标签末尾、内容起止偏移


def code_refs(html):
    """作者标记里带 data-src 或 data-lines 的 <code>。用标签解析器找，注释、脚本和转义过的示例写法都不算。"""
    tags = TagsAndStyles(without_system(html)).tags
    found = []
    for i, tag in enumerate(tags):
        if tag.name != "code" or not {"data-src", "data-lines"} & tag.attrs.keys():
            continue
        # 所在的 <pre>：往前跳过构建器写的来源标注，紧挨着的那个开标签
        j = i - 1
        if j >= 0 and tags[j].name == "span" and "data-src-label" in tags[j].attrs:
            j -= 1
        pre = tags[j] if j >= 0 and tags[j].name == "pre" else None
        pre_end = pre.start + len(pre.text) if pre else None
        if pre and not re.fullmatch(r"\s*(?:" + CODE_LABEL_RE.pattern + r")?\s*", html[pre_end:tag.start], re.I):
            pre_end = None
        start = tag.start + len(tag.text)
        end = CODE_END_RE.search(html, start)
        found.append(CodeRef(tag, pre_end, start, end.start() if end else start))
    return found


def without_code_refs(html):
    """已填充的代码引用的内容等长换成空格。那是文件里的原文，不是作者写的：自检和运行时判断不看它，
    源码里的 TODO:、{{ … }}、写死的颜色不报，组件 class 也不触发内联脚本。手写的代码块照旧检查。"""
    return splice(html, [(ref.content_start, ref.content_end, " " * (ref.content_end - ref.content_start))
                         for ref in code_refs(html) if "data-src-start" in ref.tag.attrs])


def ref_name(attrs):
    """报错里点名一个代码引用：写的 data-src 和 data-lines 原文。"""
    name = f'data-src="{attrs["data-src"] or ""}"' if "data-src" in attrs else "（没写 data-src）"
    return name + (f' data-lines="{attrs["data-lines"] or ""}"' if "data-lines" in attrs else "")


def read_code_ref(src, lines, base_dir, name):
    """按 data-src / data-lines 读出引用的行：返回 (行列表, 起始行号)。name 是 ref_name 给的点名，每条消息都以
    「代码引用 name」开头、说明原因和改法。有问题时抛 ValueError；文件找不到时抛 FileNotFoundError（重建时只给 WARN）。"""
    what = f"代码引用 {name}"
    if lines is not None:
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", lines)
        first, last = (int(m.group(1)), int(m.group(2) or m.group(1))) if m else (0, 0)
        if not m or first < 1 or last < first:
            raise ValueError(f"{what} 的 data-lines 写法不对：写成 N 或 N-M，从 1 起算，起始行不大于结束行，"
                             "例如 data-lines=\"18-30\"")
    if not src:
        raise ValueError(f"{what} 的路径是空的：在 data-src 里写要引用的文件，相对运行构建命令的目录 {base_dir}，"
                         "例如 data-src=\"src/app.ts\"")
    rel = Path(src)
    if src.startswith("~") or src.lower().startswith("file:") or rel.is_absolute() or re.match(r"[A-Za-z]:[\\/]", src):
        raise ValueError(f"{what} 的路径要写成相对路径，按运行构建命令的目录 {base_dir} 解析：去掉开头的 /、~ 或 file:")
    path = base_dir / rel
    real = path.resolve()
    if not real.is_relative_to(base_dir.resolve()):
        raise ValueError(f"{what} 的路径越出了运行构建命令的目录 {base_dir}：只能引用这个目录以内的文件，"
                         "到包含这个文件的仓库根目录运行构建，或改写路径")
    if in_secret_dir(path, real) or any(SECRET_FILE_RE.fullmatch(p.name) for p in (path, real)):
        raise ValueError(f"{what} 指向存放密钥或登录信息的目录或文件（{' '.join(SECRET_DIRS)}、.env、.netrc、私钥一类），"
                         "不读进页面：引用别的文件，或把要展示的代码挪到普通文件里")
    if not real.exists():
        raise FileNotFoundError(f"{what} 找不到文件（相对路径按运行构建命令的目录 {base_dir} 解析）：确认路径，"
                                "或到写路径时所在的目录运行构建")
    if not real.is_file():
        raise ValueError(f"{what} 指向的不是文件：data-src 写一个文件的路径，不要写目录")
    data = read_file_bytes(real, what)
    try:
        text = None if b"\0" in data else data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None:
        raise ValueError(f"{what} 看起来是二进制文件（含 NUL 字节或不是 UTF-8 文本），不读进页面：只引用文本源文件")
    text = text.replace("\r\n", "\n")
    if text.endswith("\n"):
        text = text[:-1]
    all_lines = text.split("\n") if text else []
    if lines is None:
        first, last = 1, len(all_lines)
    elif last > len(all_lines):
        raise ValueError(f"{what} 的行号超出了文件末尾：文件只有 {len(all_lines)} 行，把 data-lines 改到这个范围以内")
    got = all_lines[first - 1:last]
    if len(got) > CODE_REF_MAX_LINES:
        raise ValueError(f"{what} 引用了 {len(got)} 行，超过上限 {CODE_REF_MAX_LINES} 行："
                         "用 data-lines 只引用和论点有关的那一段")
    if SECRET_TEXT_RE.search("\n".join(got)):
        raise ValueError(f"{what} 引用的行看起来含有密钥、令牌或带密码的地址，不读进页面："
                         "缩小 data-lines 避开这几行，或换一个文件")
    return got, first


def with_code_ref_attrs(tag, classes, start, lang):
    """改写 <code> 的开标签（StartTag）：class 原位换成 classes（没有就加在末尾），去掉旧的构建器属性，
    末尾写 data-src-start 和（推断时）data-src-lang。"""
    def edit(key, m):
        if key == "class":
            return f'{m.group(1)}class="{escape(classes)}"'
        return "" if key in ("data-src-start", "data-src-lang") else m.group(0)

    extra = ("" if "class" in tag.attrs else f' class="{escape(classes)}"') + f' data-src-start="{start}"'
    return rewrite_attrs(tag.text, edit, extra + (f' data-src-lang="{lang}"' if lang else ""))


def fill_code_refs(html, base_dir, errors, warns):
    """把作者标记里的代码引用按文件当前内容填进去（每次构建都刷新）。
    返回 (新页面, 代码引用个数)：带 data-src 的 <code> 都算，报错的和保留旧内容的也算。"""
    refs = code_refs(html)
    edits = []
    for ref in refs:
        attrs = ref.tag.attrs
        # 只写属性名不写值时解析器给 None，按空串处理
        src = attrs.get("data-src") or ""
        lines = None if "data-lines" not in attrs else attrs["data-lines"] or ""
        filled = "data-src-start" in attrs
        name = ref_name(attrs)
        if "data-src" not in attrs:
            errors.append(f"代码块写了 data-lines=\"{lines}\" 却没写 data-src：代码引用要用 data-src 写明文件路径；"
                          "手写的示意代码去掉 data-lines")
            continue
        if ref.pre_end is None:
            errors.append(f"代码引用 {name} 要写成 <pre><code data-src=…></code></pre>：<code> 直接放在 <pre> 里")
            continue
        if "language-diff" in (attrs.get("class") or "").split():
            errors.append(f"代码引用 {name} 写在 language-diff 上：diff 由页面自己的增删行结构负责，不从文件读；"
                          "去掉 data-src 手写 diff，或换成 language-* 引用文件原样的几行")
            continue
        if not filled and html[ref.content_start:ref.content_end].strip():
            errors.append(f"代码引用 {name} 里手写了内容：代码引用的内容由构建器从文件读进来，"
                          "清空 <code> 里的内容；要手写示意代码就去掉 data-src 和 data-lines")
            continue
        try:
            got, start = read_code_ref(src.strip(), lines, base_dir, name)
        except FileNotFoundError as e:
            if filled:
                warns.append(f"{e}。保留页面里上次填进去的代码")
            else:
                errors.append(str(e))
            continue
        except ValueError as e:
            errors.append(str(e))
            continue
        if len(got) > CODE_REF_WARN_LINES:
            warns.append(f"代码引用 {name} 有 {len(got)} 行，超过 {CODE_REF_WARN_LINES} 行：读者要滚很久，"
                         "考虑用 data-lines 缩小到和论点有关的那一段")
        # 语言：作者写的 language-* 优先；上次推断出来的那个不算作者写的
        inferred = attrs.get("data-src-lang")
        classes = [c for c in (attrs.get("class") or "").split() if c != f"language-{inferred}"]
        lang = None
        if not any(c.startswith("language-") for c in classes):
            file_name = Path(src.strip()).name
            lang = CODE_REF_NAMES.get(file_name.lower()) or CODE_REF_LANGS.get(Path(file_name).suffix.lower(), "text")
            classes.append(f"language-{lang}")
        shown = src.strip() + ("" if lines is None else f":{start}" if len(got) == 1 else f":{start}-{start + len(got) - 1}")
        label = f'<span data-src-label>{escape(shown)}</span>'
        tag = with_code_ref_attrs(ref.tag, " ".join(classes), start, lang)
        edits.append((ref.pre_end, ref.content_end, label + tag + escape("\n".join(got))))
    return splice(html, edits), sum("data-src" in ref.tag.attrs for ref in refs)


def image_label(attrs):
    name = attrs.get("data-img-name")
    src = (attrs.get("src") or "").strip()
    return name or (src[:60] + "…" if len(src) > 60 else src) or "<img>"


# 会加载资源的属性。本地地址里只有 <img src> 会被内联，其余写法指向本地文件或远程地址时，成品转发后失效或会去联网。
# 每项是 (属性, 类别)，类别的含义见 REF_KINDS。<a href> 是链接不是资源，不在其中
RESOURCE_ATTRS = {
    "img": (("src", "inlined"), ("srcset", "image")),
    "source": (("srcset", "image"), ("src", "other")),
    "video": (("poster", "image"), ("src", "other")),
    "image": (("href", "image"), ("xlink:href", "image")),
    "feimage": (("href", "image"), ("xlink:href", "image")),
    "use": (("href", "image"), ("xlink:href", "image")),
    "audio": (("src", "other"),),
    "track": (("src", "other"),),
    "iframe": (("src", "other"),),
    "embed": (("src", "other"),),
    "object": (("data", "other"),),
    "script": (("src", "other"), ("href", "other"), ("xlink:href", "other")),
}
# <link> 只有这些 rel 会让 href 联网或加载（canonical、alternate 之类只是指向）；<input> 只有 type=image 才加载 src
NETWORK_RELS = {"stylesheet", "icon", "apple-touch-icon", "apple-touch-icon-precomposed", "mask-icon", "manifest",
                "preload", "modulepreload", "prefetch", "preconnect", "dns-prefetch", "prerender"}
# 写得进 url() 的属性：内联样式和 SVG 的绘制属性。alt、title 这类文字属性里提到 url() 不算
URL_ATTRS = {"style", "fill", "stroke", "clip-path", "mask", "filter", "marker-start", "marker-mid", "marker-end",
             "cursor"}
CSS_URL_RE = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]*))""", re.I)
# image-set() 的候选可以直接写成字符串（"a.png" 1x），不经过 url()；括号里允许一层 url(…)
IMAGE_SET_RE = re.compile(r"image-set\(((?:[^()]|\([^()]*\))*)\)", re.I)
CSS_STRING_RE = re.compile(r""""([^"]*)"|'([^']*)'""")
# 资源引用的类别：指向本地文件时给哪句提示（None 表示构建时内联、不报），指向远程时放行哪些主机。
# 只有骨架的 Google Fonts <link> 放行：取不到时静默回退到系统字体栈，页面照常可读（骨架把它写成异步加载，首屏不会被卡住）
RefKind = namedtuple("RefKind", "local_hint remote_ok")
_SELF_CONTAINED = "页面必须自包含，视频、音频、字幕、框架页、外部样式和脚本都不支持本地文件，把内容写进页面或删掉这个引用"
REF_KINDS = {
    "inlined": RefKind(None, ()),
    "image": RefKind("图片改用 <img src=\"路径\" alt=\"说明\">", ()),
    "background": RefKind("图片改用 <img src=\"路径\" alt=\"说明\">；样式背景图不支持本地文件", ()),
    "font": RefKind("字体不支持本地文件：用骨架自带的 Google Fonts，或在字体栈里写 local() 和系统字体兜底", ()),
    "other": RefKind(_SELF_CONTAINED, ()),
    "link": RefKind(_SELF_CONTAINED, FONT_HOSTS),
}
FONT_FACE_RE = re.compile(r"@font-face\s*\{[^}]*\}", re.I)
# 样式里的 @import，字符串和 url() 两种写法，@import 后可以不留空格；先单独取出，免得 url() 写法再按背景图报一遍
CSS_IMPORT_RE = re.compile(r"""@import\s*(?:url\(\s*(["']?)([^"')\s]*)\1\s*\)|(["'])(.*?)\3)""", re.I | re.S)


def srcset_urls(value):
    """srcset 里每个候选的地址。data: 地址自身带逗号，按「逗号后的空白」切而不是按逗号切。"""
    return [m.group(1) for m in re.finditer(r"(?:^|,)\s*([^\s,]\S*)", value.strip())]


def css_urls(text):
    """样式文本里的图片地址：(写法, 地址)，写法是 url() 或 image-set()。"""
    low = text.lower()
    refs = [("url()", next(g for g in m.groups() if g is not None)) for m in CSS_URL_RE.finditer(text)] if "url(" in low else []
    if "image-set(" in low:
        for m in IMAGE_SET_RE.finditer(text):
            bare = re.sub(r"url\([^)]*\)", "", m.group(1), flags=re.I)  # url() 候选上面已经取过
            refs += [("image-set()", a or b) for a, b in CSS_STRING_RE.findall(bare)]
    return refs


def tag_refs(tag):
    """一个开标签里会加载资源的地址：逐个给出 (位置说明, 地址, 类别)。
    类别是 REF_KINDS 的键。"""
    attrs = tag.attrs
    keys = list(RESOURCE_ATTRS.get(tag.name, ()))
    if tag.name == "input" and (attrs.get("type") or "").strip().lower() == "image":
        keys.append(("src", "image"))
    if tag.name == "link":
        keys.append(("imagesrcset", "image"))
        if NETWORK_RELS & set((attrs.get("rel") or "").lower().split()):
            keys.append(("href", "link"))
    for key, kind in keys:
        value = attrs.get(key) or ""
        for ref in srcset_urls(value) if key.endswith("srcset") else [value]:
            yield f"<{tag.name} {key}> 的 {ref}", ref, kind
    for key in URL_ATTRS & attrs.keys():
        for form, ref in css_urls(attrs[key] or ""):
            yield f"<{tag.name} {key}> 里 {form} 的 {ref}", ref, "background"


def style_refs(css):
    """一段 <style> 内容里的 @import（非图片）、@font-face 的 src（字体），其余 url()、image-set() 按背景图算。"""
    for m in CSS_IMPORT_RE.finditer(css):
        ref = m.group(2) if m.group(2) is not None else m.group(4)
        yield f"<style> 里 @import 的 {ref}", ref, "other"
    rest = CSS_IMPORT_RE.sub("", css)
    for face in FONT_FACE_RE.findall(rest):
        for _form, ref in css_urls(face):
            yield f"<style> 里 @font-face 的 {ref}", ref, "font"
    for form, ref in css_urls(FONT_FACE_RE.sub("", rest)):
        yield f"<style> 里 {form} 的 {ref}", ref, "background"


def check_resources(authored, errors, just_built):
    """图片的 alt，以及作者标记里每个资源引用：本地的只有 <img src> 能内联，远程的只放行骨架的 Google Fonts <link>。
    authored 是去掉注释、系统脚本和系统样式后作者写的标记。
    just_built：刚跑过合成，没能内联的本地图片已在合成阶段逐张报过原因。"""
    parsed = TagsAndStyles(authored)
    for tag in parsed.tags:
        if tag.name == "img":
            src = tag.attrs.get("src")
            if not just_built and src is not None and is_local_ref(src):
                errors.append(f"图片 {src.strip()} 没有内联：跑一遍不带 --check-only 的 build，把本地图片写进页面")
            if "alt" not in tag.attrs:
                errors.append(f"图片 {image_label(tag.attrs)} 缺少 alt：写一句说明图上是什么，导出和读屏都用它；纯装饰图写 alt=\"\"")
    refs = [r for tag in parsed.tags for r in tag_refs(tag)] + [r for css in parsed.styles for r in style_refs(css)]
    for where, ref, kind in dict.fromkeys(refs):
        place, host = ref_place(ref)
        rule, shown = REF_KINDS[kind], where[:120]
        if place == "local" and rule.local_hint:
            errors.append(f"本地资源引用 {shown} 不会内联，转发后失效：只有 <img src> 的本地图片会在构建时写进页面，{rule.local_hint}")
        elif place == "remote" and host not in rule.remote_ok:
            errors.append(f"外部资源引用 {shown}：页面必须离线可开，把内容写进页面或删掉这个引用")


def fail(msg):
    print(f"ERROR  {msg}")
    return 1


# ── 合成 ────────────────────────────────────────────────────────────────

def read_css():
    if not CSS_PATH.exists():
        sys.exit(f"ERROR  找不到自有样式：{CSS_PATH}")
    return CSS_PATH.read_text(encoding="utf-8")


def inline_icons(html, errors):
    sprite = (VENDOR / "lucide-sprite.svg").read_text(encoding="utf-8")
    symbols = dict(SYMBOL_RE.findall(sprite))
    used = set()

    def sub(m):
        name = m.group("name")
        used.add(name)
        body = symbols.get(name)
        if body is None:
            errors.append(f"未知的 lucide 图标名 `{name}`（sprite 里没有这个 symbol）")
            return m.group(0)
        attrs = (m.group("pre") + " " + m.group("post")).strip()
        cls = re.search(r'class="([^"]*)"', attrs)
        classes = f"lucide lucide-{name}" + (f" {cls.group(1)}" if cls else "")
        keep = re.sub(r'\sclass="[^"]*"', "", " " + attrs).strip()
        labelled = "aria-label=" in keep
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" class="{classes}" width="1em" height="1em"'
            f' viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"'
            f' stroke-linecap="round" stroke-linejoin="round"'
            f'{"" if labelled else " aria-hidden=\"true\""}'
            f'{" " + keep if keep else ""}>{body.strip()}</svg>'
        )

    return ICON_RE.sub(sub, html), used


def inline_highlight(html, warns):
    """按页面实际用到的 language-* 拼出高亮脚本。返回 (js, 语言名集合)。

    每种语言是一份独立的规则表（几百字节到 3 KB），带上谁由页面决定；
    core.js 是共用的分词器（1.7 KB）。全部语言加起来也才 30 KB，但没必要。
    """
    if not HL_DIR.exists():
        return "", set()

    wanted = {}  # 文件名 -> 页面上写的语言名（可能多个别名指向同一个文件）
    for name in sorted(set(CODE_LANG_RE.findall(html))):
        if name in HL_SKIP:
            continue
        stem = HL_ALIASES.get(name, name)
        if not (HL_DIR / "languages" / f"{stem}.js").exists():
            warns.append(f"language-{name} 没有对应的语法规则，该代码块不着色"
                         f"（可用语言见 assets/vendor/shj/languages/）")
            continue
        wanted.setdefault(stem, set()).add(name)
    if not wanted:
        return "", set()

    # 语言之间会互相引用（go 的注释里嵌 todo，md 里嵌 bash/html/js），跟着 sub 递归带上
    stems, queue = set(wanted), list(wanted)
    while queue:
        src = (HL_DIR / "languages" / f"{queue.pop()}.js").read_text(encoding="utf-8")
        for dep in re.findall(r'sub:"(\w+)"', src):
            if dep not in stems and (HL_DIR / "languages" / f"{dep}.js").exists():
                stems.add(dep)
                queue.append(dep)

    parts = ["window.__SHJ_LANGS={};"]
    for stem in sorted(stems):
        src = (HL_DIR / "languages" / f"{stem}.js").read_text(encoding="utf-8").strip()
        m = re.search(r"export\s*\{\s*(\w+)\s+as\s+default\s*\}\s*;?\s*$", src)
        if not m:
            warns.append(f"语法规则 {stem}.js 的格式不认识，跳过")
            continue
        # 包一层 IIFE：语言文件内部的临时变量不外泄到全局
        parts.append(f'window.__SHJ_LANGS["{stem}"]=(function(){{{src[:m.start()]}'
                     f"return {m.group(1)};}})();")
        for alias in sorted(wanted.get(stem, set()) - {stem}):
            parts.append(f'window.__SHJ_LANGS["{alias}"]=window.__SHJ_LANGS["{stem}"];')
    parts.append((HL_DIR / "core.js").read_text(encoding="utf-8"))
    return "".join(parts), {n for names in wanted.values() for n in names}


CJK_RE = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
BLOCK_MATH_RE = re.compile(r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)")


def single_dollar_spans(text):
    """与 math.mjs 同一套扫描：pandoc 规则，另加「内容含中文（\\text{} 之外）不算公式」。
    被拒的候选只跳过它的开 $，这样「$8 不是公式；$E = mc^2$」里后一段仍能命中。"""
    i, n = 0, len(text)
    while i < n:
        i = text.find("$", i)
        if i < 0:
            return
        if (i and text[i - 1] in "\\$") or i + 1 >= n or text[i + 1].isspace() or text[i + 1] == "$":
            i += 1
            continue
        j = text.find("$", i + 1)
        while j > 0 and (text[j - 1].isspace() or text[j - 1] == "\\"):
            j = text.find("$", j + 1)
        if j < 0:
            return
        inner = text[i + 1 : j]
        ok = "\n" not in inner and not (j + 1 < n and text[j + 1].isdigit()) \
            and not CJK_RE.search(re.sub(r"\\text\{[^}]*\}", "", inner))
        if ok:
            yield i, j + 1
            i = j + 1
        else:
            i += 1


def has_math_source(html):
    """页面正文里还有没编译的 LaTeX 定界符（代码、脚本、样式内部不算）。"""
    text = CODE_ISLAND_RE.sub("", html)
    return bool(BLOCK_MATH_RE.search(text)) or any(True for _ in single_dollar_spans(text))


def compile_math(page, errors, warns):
    """作者写 LaTeX，这里用 vendor 的 Temml 编译成 MathML 内联。返回是否改写了文件。

    需要 node：Temml 是 JS 库，没有 Python 等价物。找不到 node 时这是 ERROR ——
    留着 $…$ 的页面公式不会显示，不能算合成完成。
    """
    import shutil, subprocess
    html = page.read_text(encoding="utf-8")
    if not has_math_source(html):
        return False
    node = shutil.which("node")
    if not node:
        errors.append("页面里有 LaTeX 公式（$…$ / \\(…\\)），但找不到 node 来编译成 MathML；"
                      "装 Node.js 后重跑，或手写 <math> 标签")
        return False
    out = subprocess.run([node, str(MATH_SCRIPT), str(page)], capture_output=True, text=True)
    if out.returncode != 0:
        errors.append("公式编译失败：" + (out.stderr.strip().splitlines() or ["未知错误"])[-1])
        return False
    for line in out.stdout.splitlines():
        if line.startswith("WARN"):
            warns.append(line[4:].strip())
    return True


def compile_mermaid(page, errors, warns):
    """作者写 Mermaid 源码（<pre class="mermaid">），这里用 vendor 的 pele 编译成内联 SVG。返回是否改写了文件。

    需要 node，理由同 compile_math。源码留在页面里，每次构建重新编译。
    """
    import shutil, subprocess
    html = page.read_text(encoding="utf-8")
    if not MERMAID_ANY_RE.search(html):
        return False
    node = shutil.which("node")
    if not node:
        errors.append("页面里有 Mermaid 图（<pre class=\"mermaid\">），但找不到 node 来编译成 SVG；装 Node.js 后重跑")
        return False
    out = subprocess.run([node, str(MERMAID_SCRIPT), str(page)], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        errors.append("Mermaid 图编译失败：" + (out.stderr.strip().splitlines() or ["未知错误"])[-1])
        return False
    for line in out.stdout.splitlines():
        if line.startswith("ERROR"):
            errors.append(line[5:].strip())
        elif line.startswith("WARN"):
            warns.append(line[4:].strip())
    return page.read_text(encoding="utf-8") != html


def runtime_scripts(html, warns):
    """按页面当前内容算出应当内联的运行时脚本。每次构建都重算：加了就补，删了就去。
    返回 (拼好的 <script> 串, 语言名集合)。判断时先剥掉已内联的系统脚本，免得脚本自身的文本误命中。"""
    authored = SYSTEM_SCRIPT_RE.sub("", html)
    slot = ""
    if needs_basecoat(authored):
        slot += f'<script {JS_MARK}>{(VENDOR / "basecoat.min.js").read_text(encoding="utf-8")}</script>'
    if re.search(r'\bdata-chart=', authored):
        # 图表运行时：页面用 data-chart 标记图型时内联，图型代码本身由页面自带
        slot += f'<script {CHART_MARK}>{CHART_JS.read_text(encoding="utf-8")}</script>'
    hl, langs = inline_highlight(authored, warns)
    if hl:
        # 同步执行，位置在代码块之后 —— 首绘时已着色，不会闪一下再变色
        slot += f'<script {HL_MARK}>{hl}</script>'
    if reply_enabled(re.sub(r"<!--.*?-->", "", authored, flags=re.S)):
        slot += f'<script {REPLY_MARK}>{REPLY_JS.read_text(encoding="utf-8")}</script>'
    # 骨架放最后：原先它就紧跟在这些运行时脚本之后，页面脚本与它的相对顺序因此不变
    slot += f'<script {SHELL_MARK}>{SHELL_JS.read_text(encoding="utf-8")}</script>'
    return slot, langs


def reply_enabled(markup):
    """markup 要先去掉注释：注释掉的开关不算。"""
    return bool(REPLY_FLAG_RE.search(markup))


def needs_basecoat(html):
    return any(re.search(rf'class="[^"]*\b{c}\b', html) for c in JS_COMPONENTS)


def build(html, errors, base_dir, code_dir):
    """合成页面。本地图片的相对路径按 base_dir（页面所在目录）解析，
    代码引用的相对路径按 code_dir（运行构建命令的目录）解析。"""
    changed = False

    css_tag = f'<style {CSS_MARK}>{read_css()}</style>'
    if CSS_SLOT in html:
        html = html.replace(CSS_SLOT, css_tag, 1)
        changed = True
    elif CSS_MARK in html:
        refreshed, count = re.subn(
            r'<style\b(?=[^>]*\bdata-show-me=["\']css["\'])[^>]*>.*?</style>',
            lambda _match: css_tag,
            html,
            count=1,
            flags=re.I | re.S,
        )
        if count != 1:
            errors.append("已内联的 show-me-html CSS 标记无法定位")
        elif refreshed != html:
            html = refreshed
            changed = True
    else:
        errors.append(f"缺少 {CSS_SLOT} 占位符，也没有已内联的 show-me-html CSS")

    html, used = inline_icons(html, errors)
    if used:
        changed = True
    html, images = inline_images(html, base_dir, errors)
    if images:
        changed = True
    warns = []
    with_code, code_ref_count = fill_code_refs(html, code_dir, errors, warns)
    if with_code != html:
        html, changed = with_code, True

    legacy = LEGACY_SHELL_RE.search(html)
    slot, langs = runtime_scripts(without_code_refs(html), warns)
    block = f"{JS_BEGIN}{slot}{JS_END}"
    if JS_SLOT in html:
        new = html.replace(JS_SLOT, block, 1)
    elif JS_BEGIN in html:
        new = JS_BLOCK_RE.sub(lambda _m: block, html, count=1)
    else:
        # 本改动之前合成的旧页面：没有哨兵。拿掉散落的系统脚本，在原位置（没有就在 </main> 后第一个 <script> 前）放回哨兵块
        first = SYSTEM_SCRIPT_RE.search(html) or legacy
        if first:
            anchor = first.start()
        else:
            main_end = html.find("</main>")
            nxt = html.find("<script", main_end) if main_end >= 0 else -1
            anchor = nxt if nxt >= 0 else html.rfind("</body>")
        if anchor < 0:
            errors.append("找不到内联运行时脚本的位置（没有 <!--SHOW-ME:JS--> 占位符，也没有 </body>）")
            return html, changed, used, images, code_ref_count, langs, warns
        head = html[:anchor]
        tail = SYSTEM_SCRIPT_RE.sub("", html[anchor:])
        new = head + block + tail
    new = LEGACY_SHELL_RE.sub("", new)
    if new != html:
        html = new
        changed = True

    return html, changed, used, images, code_ref_count, langs, warns


# ── 自检 ────────────────────────────────────────────────────────────────

def writes_dynamic_html(script):
    """innerHTML / outerHTML 赋值（含 +=，不含 == 比较）或 insertAdjacentHTML 的 HTML 参数，
    只要不是一整个字符串字面量就算动态写入：拼接、模板字符串、变量都可能带进未转义的内容。"""
    literal = re.compile(r"""\s*(["'])[^"'\\]*\1\s*""")
    for m in re.finditer(r"\.(?:innerHTML|outerHTML)\s*\+?=(?!=)([^;\n]*)", script):
        if not literal.fullmatch(m.group(1)):
            return True
    for m in re.finditer(r"\.insertAdjacentHTML\(\s*[^,()]+,([^;\n]*)\)", script):
        if not literal.fullmatch(m.group(1)):
            return True
    return False


# 属性值或 url() 里一个 data: 地址的开头（到逗号为止）
DATA_URI_START_RE = re.compile(r"""(?:=|url\()\s*(["']?)\s*(data:[^,"'\s)>]*,)""", re.I)


def without_data(html):
    """data: 地址的数据换成一个占位字符，前缀（MIME 类型）保留。自检不读图片数据：
    几 MB 的 base64 不拖慢逐条正则，未编码的 SVG 里写到的颜色、脚本也不算页面自己的。
    数据到收尾的引号为止（没有引号时到空白或括号）；base64 数据不含空白，遇到空白也停，srcset 后面的候选照常检查。"""
    out, pos = [], 0
    while m := DATA_URI_START_RE.search(html, pos):
        quote, base64_data = m.group(1), m.group(2).lower().endswith(";base64,")
        stop = f"[{quote}\\s]" if quote and base64_data else quote or r"[\s\"'>)]"
        end = re.compile(stop).search(html, m.end())
        end = end.start() if end else len(html)
        out += [html[pos:m.end()], "…"]
        pos = end
    out.append(html[pos:])
    return "".join(out)


def check(html, path, allow_legacy_recipe=False, just_built=False):
    errors, warns = [], []
    size = len(html.encode("utf-8"))
    html = without_code_refs(without_data(html))
    without_state = REPLY_STATE_OR_SYSTEM_RE.sub(lambda m: m.group(1) or "", html)
    stripped = re.sub(r"<!--.*?-->", "", without_state, flags=re.S)

    for slot in (CSS_SLOT, JS_SLOT):
        if slot in html:
            errors.append(f"占位符 {slot} 未被替换")
    own_html = SYSTEM_STYLE_RE.sub("", SYSTEM_SCRIPT_RE.sub("", stripped))
    raw_mermaid = len(MERMAID_ANY_RE.findall(own_html)) - own_html.count(MERMAID_DONE)
    if raw_mermaid > 0:
        errors.append(f"有 {raw_mermaid} 幅 Mermaid 图没有编译成 SVG：开标签只写 <pre class=\"mermaid\">，"
                      "不要加别的属性或 class；同时修掉上面关于 Mermaid 图的 ERROR")
    if CSS_MARK not in html:
        errors.append("页面里没有内联的 show-me-html CSS")

    body = re.search(r"<body\b([^>]*)>", stripped, re.I)
    recipe = re.search(r'\bdata-recipe="([a-z0-9-]+)"', body.group(1)) if body else None
    if not recipe:
        message = "<body> 缺少 data-recipe，无法选择版式指纹"
        if allow_legacy_recipe:
            warns.append(f"历史页面：{message}；仅复检现有契约，不要求回填")
        else:
            errors.append(message)
    elif recipe.group(1) not in RECIPES:
        errors.append(
            f"不支持的 data-recipe=\"{recipe.group(1)}\"；"
            f"可选值：{', '.join(RECIPES)}"
        )

    for m in re.finditer(r'data-lucide="([a-z0-9-]+)"', html):
        errors.append(f"data-lucide=\"{m.group(1)}\" 未被替换成内联 SVG")

    authored_markup = SYSTEM_SCRIPT_RE.sub("", stripped)
    if re.search(r'\bdata-chart=', authored_markup) and CHART_MARK not in html:
        errors.append("页面有 data-chart 但没有内联图表运行时：跑一遍不带 --check-only 的 build")
    if reply_enabled(authored_markup) and REPLY_MARK not in html:
        errors.append("页面开启了回复能力（data-reply）但没有内联回复运行时：跑一遍不带 --check-only 的 build")
    if not just_built:
        for ref in code_refs(html):
            if "data-src" in ref.tag.attrs and "data-src-start" not in ref.tag.attrs:
                errors.append(f"代码引用 {ref_name(ref.tag.attrs)} 没有填充：跑一遍不带 --check-only 的 build，把文件内容读进页面")
    check_decisions(authored_markup, errors)
    check_resources(without_system(stripped), errors, just_built)
    if needs_basecoat(authored_markup) and JS_MARK not in html:
        errors.append("页面用了需要 JS 的组件（tabs / dropdown-menu 等）但没有内联 basecoat JS：跑一遍不带 --check-only 的 build")
    if "data-copy-md" not in html:
        errors.append("缺少「复制为 Markdown」按钮（data-copy-md）")
    if "data-theme-set" not in html:
        errors.append("缺少 light/dark/system 主题切换（data-theme-set）")
    if 'id="doc"' not in html and "data-md-root" not in html:
        errors.append("找不到 Markdown 导出根节点（#doc 或 [data-md-root]）")

    if not re.search(r'<meta[^>]+charset', html, re.I):
        errors.append("缺少 <meta charset>")
    if not re.search(r'<meta[^>]+name="viewport"', html, re.I):
        errors.append("缺少 viewport meta")
    if not re.search(r"<html[^>]+lang=", html, re.I):
        errors.append("<html> 缺少 lang 属性")
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    if not title or not title.group(1).strip():
        errors.append("缺少 <title>")
    elif title.group(1).strip().upper() in ("PAGE TITLE", "UNTITLED", "DOCUMENT"):
        errors.append(f"<title> 还是骨架里的占位文本：{title.group(1).strip()}")

    for pat, label in ((r"\{\{[^}]{1,60}\}\}", "{{…}} 模板占位符"),
                       (r"Lorem ipsum", "Lorem ipsum 填充文本"),
                       (r"TODO:", "TODO 标记")):
        hits = re.findall(pat, stripped)
        if hits:
            errors.append(f"残留{label}：{hits[0][:60]}")
    gaps = re.findall(r"\[DATA NEEDED[^\]]*\]", stripped)
    for g in gaps:
        warns.append(f"缺口标记仍在页面上（须向用户点名）：{g}")

    if re.search(r"<main[^>]*>\s*(<!--.*?-->)?\s*</main>", html, re.S):
        errors.append("<main> 是空的")
    else:
        stray = [t for t in main_children(html) if t != "section"]
        if stray:
            shown = "、".join(dict.fromkeys(stray))[:60]
            errors.append(
                f"<main> 里有 {len(stray)} 个不是 <section> 的直接子元素（{shown}）："
                "骨架的间距节奏写在 `main > section > * + *` 上，不包 section 的内容"
                "拿不到任何块间距，整页会挤成一团。每个大节包一个 <section id=\"…\">。")

    authored = SYSTEM_SCRIPT_RE.sub("", stripped)
    for script in re.findall(r"<script\b[^>]*>(.*?)</script>", authored, re.S | re.I):
        if writes_dynamic_html(script):
            errors.append(
                "页面脚本把动态值写进 innerHTML/outerHTML/insertAdjacentHTML："
                "改用 textContent、DOM 构造或经过严格转义的可信片段"
            )
            break
    check_accessible_authored_controls(stripped, errors)

    # 一级标题只能有一个：多 h1 会同时搞坏目录语义与 Markdown 导出的 title 拼接规则
    h1s = re.findall(r"<h1\b", stripped)
    if len(h1s) > 1:
        errors.append(f"页面有 {len(h1s)} 个 <h1>：一级标题只能有一个，小节用 h2/h3。")

    # 眉标口吃：眉标文字与紧随其后的标题重复。数量本身不是问题——报告节律里每节一个编号眉标是正当用法
    stutters = []
    for m in re.finditer(r'<[a-z][^>]*\bclass=["\'][^"\']*\beyebrow\b[^"\']*["\'][^>]*>(.*?)</[a-z0-9]+>', stripped, flags=re.I | re.S):
        eyebrow = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        nxt = re.search(r"<h[1-3]\b[^>]*>(.*?)</h[1-3]>", stripped[m.end():], flags=re.I | re.S)
        if not eyebrow or not nxt:
            continue
        heading = re.sub(r"<[^>]+>", "", nxt.group(1)).strip()
        norm = lambda t: re.sub(r"[\s·:：,，。.\-–—]+", "", t).lower()
        a, b = norm(eyebrow), norm(heading)
        if a and b and (a in b or b in a):
            stutters.append(eyebrow)
    if stutters:
        warns.append(
            f"眉标口吃 {len(stutters)} 处（{'、'.join(stutters[:3])}）：眉标只保留标题没有的范围、状态或来源；重复标题时删掉"
        )

    ink_cards = len(re.findall(r'<[a-z][^>]*\bdata-variant=["\']ink["\']', stripped, flags=re.I))
    if ink_cards > 1:
        warns.append(
            f"页面有 {ink_cards} 块反色暗卡：反色与 hero 共用强调预算，一页只留一块给决定性的数字或结论"
        )

    if has_math_source(stripped):
        errors.append("正文里还有未编译的 LaTeX 定界符（$…$ / $$…$$ / \\(…\\)）：跑一遍不带 --check-only 的 build，"
                      "或检查定界符是否成对")

    # 行内 MathML 里的堆叠分数会把正文行高撑坏；MathML Core 不支持 bevelled，行内改写线性形式
    for m in re.finditer(r"<(p|li)\b[^>]*>(.*?)</\1>", html, re.S):
        if "<mfrac" in m.group(2):
            warns.append("正文里的行内 <math> 用了 <mfrac>，会撑坏行高："
                         "行内公式写成 `2P₀ / Δ` 的线性形式，<mfrac> 只用在 display=\"block\" 里")
            break

    # 高亮脚本发的是 class，页面没给对应规则的话代码块只会变成一色黑
    if HL_MARK in html and ".shj-syn-" not in html:
        warns.append("页面内联了语法高亮，但没有 .shj-syn-* 的配色规则："
                     "从 assets/shell.html 重新起手，或把那段 CSS 补进来")

    own = SYSTEM_STYLE_RE.sub("", stripped)
    # @media print 块里的字面色是合法的：打印重置的目的就是无视主题强制白纸深字，
    # 用 var() 会循环引用。剥掉 print 块再查。
    own = re.sub(
        r"@media print\b[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", own
    )
    hard = [m.group(1) for m in HARDCODED_COLOR_RE.finditer(own)]
    if hard:
        shown = "、".join(dict.fromkeys(hard))[:80]
        warns.append(f"页面自己写死了 {len(hard)} 处颜色（{shown}）："
                     "深色主题下不会跟着变，改用 var(--color-*) / var(--tone-*) / var(--chart-*)")

    check_font_stacks(html, warns, errors)
    check_native_controls(html, warns)
    authored = SYSTEM_STYLE_RE.sub("", SYSTEM_SCRIPT_RE.sub("", stripped))
    check_svgs(authored, warns, errors)
    check_grid_tracks(stripped, warns)

    # 这些页面主要走 IM / 邮件附件转发，分级预警让作者在发送前知情。
    if size > 3_000_000:
        warns.append(f"页面 {size/1e6:.1f} MB，过大：检查是否内联了大图/长代码")
    elif size > 1_000_000:
        warns.append(f"页面 {size/1e6:.1f} MB，超过 1 MB：IM/邮件转发可能被压缩或拒收")
    elif size > 400_000:
        warns.append(f"页面 {size/1e3:.0f} KB，超过 400 KB：检查是否有可裁的内联内容")
    return errors, warns


# ── 渲染检查（有 Chrome 才跑）─────────────────────────────────────────────

PROBE = """
<script>addEventListener('load', function(){
  var de = document.documentElement, over = [];
  var scrolls = function(el){
    for (var p = el.parentElement; p && p !== de; p = p.parentElement) {
      var o = getComputedStyle(p).overflowX;
      if (o === 'auto' || o === 'scroll' || o === 'hidden') return true;
    }
    return false;
  };
  if (de.scrollWidth > de.clientWidth + 1) {
    document.querySelectorAll('body *').forEach(function(el){
      var r = el.getBoundingClientRect();
      if (r.width && r.right > de.clientWidth + 1 && !scrolls(el)) {
        over.push(el.tagName.toLowerCase() +
          (el.id ? '#' + el.id : '') +
          (typeof el.className === 'string' && el.className.trim()
            ? '.' + el.className.trim().split(/\\s+/).slice(0,2).join('.') : '') +
          '(右缘 ' + Math.round(r.right) + 'px)');
      }
    });
  }
  // 盒子都没越界、越界的是盒子装不下的内容（长路径、长标识符等不断行的长串）时，上一段找不到元素：
  // 顺着 overflow 为 visible 且内容比盒子宽的子元素往下走，报最深的那一个
  if (de.scrollWidth > de.clientWidth + 1 && !over.length) {
    var deepest = function(el){
      for (var i = 0; i < el.children.length; i++) {
        var c = el.children[i];
        if (getComputedStyle(c).overflowX === 'visible' && c.scrollWidth > c.clientWidth + 1) return deepest(c);
      }
      return el;
    };
    var culprit = deepest(document.body);
    if (culprit !== document.body)
      over.push(culprit.tagName.toLowerCase() + (culprit.id ? '#' + culprit.id : '') +
        (typeof culprit.className === 'string' && culprit.className.trim()
          ? '.' + culprit.className.trim().split(/\\s+/).slice(0,2).join('.') : '') +
        '(内容比盒子宽 ' + (culprit.scrollWidth - culprit.clientWidth) + 'px)');
  }
  document.querySelectorAll('.sheet').forEach(function(s){
    if (s.scrollHeight > s.clientHeight + 1 || s.scrollWidth > s.clientWidth + 1)
      over.push('定尺卡溢出：内容 ' + s.scrollHeight + 'px > 卡高 ' + s.clientHeight + 'px，换更少的内容或另一张卡，不缩字号');
  });
  var sw = de.scrollWidth, cw = de.clientWidth;
  // 字号下限（charts.md「文字」，viewBox 单位，半宽与通栏都是 8）：图只在滚入视野时才画，先强制全画，等入场定时器跑完再量
  document.querySelectorAll('figure[data-chart] svg').forEach(function(s){ if (s._replay) s._replay(); });
  setTimeout(function(){
    var small = [];
    document.querySelectorAll('figure[data-chart]').forEach(function(f){
      var floor = 8, min = Infinity;
      f.querySelectorAll('svg text, svg tspan').forEach(function(t){
        if (t.textContent.trim()) min = Math.min(min, parseFloat(getComputedStyle(t).fontSize));
      });
      if (min < floor) {
        var svg = f.querySelector('svg[id]');
        small.push(f.dataset.chart + (svg ? '（#' + svg.id + '）' : '') + ' 最小 ' + min + ' < 下限 ' + floor);
      }
    });
    // 正文文字字号下限（不含图内 SVG 与公式）：页面 <style> 用宽选择器压掉骨架字号时，构建要看得见。
    // 只量自己直接带文字的可见元素；收起的 <details> 内容尺寸为 0，自动跳过
    var text = [], doc = document.getElementById('doc') || document.body;
    var name = function(el){
      return el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className.trim()
        ? '.' + el.className.trim().split(/\\s+/).slice(0,2).join('.') : '');
    };
    var shown = function(el){ var r = el.getBoundingClientRect(); return r.width >= 2 && r.height >= 2; };
    doc.querySelectorAll('*').forEach(function(el){
      if (el.closest('svg, math')) return;
      var own = false;
      for (var n = el.firstChild; n; n = n.nextSibling)
        if (n.nodeType === 3 && n.textContent.trim()) { own = true; break; }
      if (!own || !shown(el)) return;
      var fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 10) text.push(name(el) + ' ' + fs + 'px「' + el.textContent.trim().slice(0, 12) + '」 < 10px');
    });
    // 大数契约（components.md「大数」）：.stat-num 最小 1.75rem。更小说明被页面样式覆盖了
    doc.querySelectorAll('.stat-num').forEach(function(el){
      if (!shown(el)) return;
      var fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 27.5) text.push('.stat-num「' + el.textContent.trim().slice(0, 12) + '」' + fs + 'px < 1.75rem');
    });
    // 宽窄两版的示意图（diagrams.md「窄屏另画一版」）：量当前显示那一版渲染后的字号，
    // 被媒体查询隐藏的那一版没有盒子，跳过。和上面的 viewBox 单位不同，这里随视口变，每档都报
    var diag = [];
    document.querySelectorAll('.diagram-wide, .diagram-narrow').forEach(function(v){
      (v.tagName.toLowerCase() === 'svg' ? [v] : Array.from(v.querySelectorAll('svg'))).forEach(function(s){
        if (!s.getClientRects().length || !shown(s)) return;
        var min = Infinity;
        s.querySelectorAll('text, tspan').forEach(function(t){
          var m = t.getScreenCTM();
          if (!m || !t.textContent.trim()) return;
          min = Math.min(min, parseFloat(getComputedStyle(t).fontSize) * Math.hypot(m.a, m.b));
        });
        if (min < 8) diag.push((v.classList.contains('diagram-wide') ? '宽版' : '窄版')
          + (s.id ? '#' + s.id : '') + ' 最小 ' + min.toFixed(1) + 'px');
      });
    });
    // 没画窄版的数据图（charts.md「五件套外壳」）：通栏 800 宽的图在 500px 下约缩到 0.6 倍，9 号字只剩 5px 多。
    // 判据比示意图松半档（渲染后 < 7.5px）：图内字下限是 8 个 viewBox 单位，半宽图在 1024px 下约缩到 0.96 倍、渲染 7.7px，
    // 这是下限本身，不算缩坏。只报 WARN：存量页面的通栏图普遍如此，由作者决定是否补窄版
    var chartsmall = [];
    document.querySelectorAll('figure[data-chart] svg').forEach(function(s){
      if (s.closest('.diagram-wide, .diagram-narrow') || !s.getClientRects().length || !shown(s)) return;
      var min = Infinity;
      s.querySelectorAll('text, tspan').forEach(function(t){
        var m = t.getScreenCTM();
        if (!m || !t.textContent.trim()) return;
        min = Math.min(min, parseFloat(getComputedStyle(t).fontSize) * Math.hypot(m.a, m.b));
      });
      if (min < 7.5) chartsmall.push(s.closest('figure').dataset.chart + (s.id ? '（#' + s.id + '）' : '')
        + ' 最小 ' + min.toFixed(1) + 'px');
    });
    // 文字对比度（visual-system.md「对比度」）：render_check 把页面固定在亮色主题下量，亮色是明度阶与主角色最差的一侧。
    // 颜色先经 canvas 解析成 sRGB（color-mix、oklab 也读得出），再按 WCAG 2.x 算；正文要 4.5:1，24px 以上或 18.66px 以上的粗体要 3:1
    var cv = document.createElement('canvas'); cv.width = cv.height = 1;
    var cx = cv.getContext('2d', {willReadFrequently: true});
    var rgba = function(c){ cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = c; cx.fillRect(0, 0, 1, 1); return cx.getImageData(0, 0, 1, 1).data; };
    var lum = function(a){
      var f = function(v){ v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
      return 0.2126 * f(a[0]) + 0.7152 * f(a[1]) + 0.0722 * f(a[2]);
    };
    var ratio = function(a, b){ var x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
    var need = function(px, weight){ return px >= 24 || (px >= 18.66 && weight >= 700) ? 3 : 4.5; };
    // 盒子的底色：往上找第一个不透明的背景
    var boxBg = function(el){
      for (var p = el; p && p.nodeType === 1; p = p.parentElement) {
        var v = rgba(getComputedStyle(p).backgroundColor);
        if (v[3] > 200) return v;
      }
      return rgba(getComputedStyle(document.body).backgroundColor);
    };
    // SVG 文字的底色：文字中心往下第一个有填充的图形，没有就是图所在的卡面
    var SHAPE = {rect: 1, circle: 1, ellipse: 1, path: 1, polygon: 1};
    var svgBg = function(t){
      var r = t.getBoundingClientRect(), stack = document.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      for (var i = 0; i < stack.length; i++) {
        var e = stack[i], tag = e.tagName.toLowerCase();
        if (e === t || e.closest('text')) continue;
        if (e.namespaceURI !== 'http://www.w3.org/2000/svg' || tag === 'svg') break;
        if (!SHAPE[tag]) continue;
        var cs = getComputedStyle(e), v = rgba(cs.fill);
        if (cs.fill !== 'none' && v[3] > 128 && parseFloat(cs.fillOpacity) * parseFloat(cs.opacity) > 0.5) return v;
      }
      return boxBg(t.closest('svg'));
    };
    var dim = [], dimSeen = {};
    var dimNote = function(where, cr, s){
      var k = where + cr.toFixed(2);
      if (dimSeen[k]) { dimSeen[k].n++; return; }
      dimSeen[k] = {s: where + '「' + s.split('|').join('/').slice(0, 10) + '」' + cr.toFixed(2) + ':1', n: 1};
      dim.push(dimSeen[k]);
    };
    doc.querySelectorAll('*').forEach(function(el){
      if (el.closest('svg, math, pre, [aria-hidden="true"]') || el.matches(':disabled')) return;
      var own = false;
      for (var n = el.firstChild; n; n = n.nextSibling)
        if (n.nodeType === 3 && n.textContent.trim()) { own = true; break; }
      if (!own || !shown(el)) return;
      var cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return;
      var cr = ratio(rgba(cs.color), boxBg(el));
      if (cr < need(parseFloat(cs.fontSize), parseInt(cs.fontWeight, 10))) dimNote(name(el), cr, el.textContent.trim());
    });
    doc.querySelectorAll('svg').forEach(function(s){
      var texts = [].filter.call(s.querySelectorAll('text'), function(t){ return t.textContent.trim(); });
      if (!texts.length || !s.getClientRects().length || s.closest('[aria-hidden="true"]')) return;
      // 命中测试只认视口里的点，先把图滚进视口；页面有 scroll-behavior: smooth，不写 instant 就不会立刻到位
      s.scrollIntoView({block: 'center', behavior: 'instant'});
      var fig = s.closest('figure[data-chart]'), where = (fig ? fig.dataset.chart : 'svg') + (s.id ? '（#' + s.id + '）' : '');
      texts.forEach(function(t){
        var cs = getComputedStyle(t), m = t.getScreenCTM(), r = t.getBoundingClientRect();
        if (!m || r.width < 1 || cs.fill === 'none' || parseFloat(cs.opacity) === 0 || t.closest('[aria-hidden="true"]')) return;
        var cr = ratio(rgba(cs.fill), svgBg(t));
        if (cr < need(parseFloat(cs.fontSize) * Math.hypot(m.a, m.b), parseInt(cs.fontWeight, 10))) dimNote(where, cr, t.textContent.trim());
      });
    });
    // 图的显示倍率（charts.md「五件套外壳」）：字号下限按 viewBox 单位核对，前提是图大致按 1:1 显示。
    // 半宽卡的 400 宽 viewBox 单独放进整栏会放大一倍多，刻度和珠子变疏、字比同页别的图大一圈；缩到 0.8 倍以下字就小于下限
    var scaled = [];
    document.querySelectorAll('figure[data-chart] svg[viewBox]').forEach(function(s){
      var vb = s.viewBox.baseVal, w = s.getBoundingClientRect().width;
      if (!vb || !vb.width || !w) return;
      var k = w / vb.width;
      if (k > 1.5 || k < 0.8)
        scaled.push(s.closest('figure').dataset.chart + (s.id ? '（#' + s.id + '）' : '') + ' viewBox 宽 ' + vb.width + '，显示 ' + Math.round(w) + 'px，' + k.toFixed(2) + ' 倍');
    });
    // 文字越出图框（charts.md「交付前自检」第 3 条）：SVG 外面的部分被裁掉，读者看到半截字。
    // 判据同 gallery.py 的探针：只比水平文字，外接框超出 SVG 的盒子 1px 以上就算
    var clipped = [];
    doc.querySelectorAll('svg').forEach(function(s){
      if (!s.getClientRects().length || !shown(s) || getComputedStyle(s).overflow === 'visible') return;
      var sr = s.getBoundingClientRect(), fig = s.closest('figure[data-chart]');
      var where = (fig ? fig.dataset.chart : 'svg') + (s.id ? '（#' + s.id + '）' : '');
      s.querySelectorAll('text').forEach(function(t){
        var cs = getComputedStyle(t), m = t.getScreenCTM(), r = t.getBoundingClientRect();
        if (!t.textContent.trim() || !m || Math.abs(m.b) > 1e-3 || Math.abs(m.c) > 1e-3 || r.width < 1
            || cs.display === 'none' || parseFloat(cs.opacity) === 0) return;
        if (r.left < sr.left - 1 || r.right > sr.right + 1 || r.top < sr.top - 1 || r.bottom > sr.bottom + 1)
          clipped.push(where + '「' + t.textContent.trim().split('|').join('/').split('；').join(';').slice(0, 12) + '」');
      });
    });
    document.title = 'PROBE|' + sw + '|' + cw + '|' + over.slice(0, 4).join('  ') + '|' + small.join('；')
      + '|' + text.slice(0, 4).join('；') + (text.length > 4 ? ' 等 ' + text.length + ' 处' : '')
      + '|' + diag.join('；')
      + '|' + dim.slice(0, 6).map(function(d){ return d.s + (d.n > 1 ? ' ×' + d.n : ''); }).join('；')
      + (dim.length > 6 ? ' 等 ' + dim.length + ' 组' : '')
      + '|' + scaled.join('；')
      + '|' + clipped.slice(0, 20).join('；')
      + '|' + chartsmall.join('；');
  }, 1500);
});</script>
"""

# ── 定尺卡截图（--shot）────────────────────────────────────────────
SHOT_CSS = """
<style>
  .page-chrome, .toc { display: none !important; }
  body { background: transparent !important; }
  .layout, main { max-width: none !important; padding: 0 !important; margin: 0 !important; }
  .sheet-stage { justify-content: flex-start !important; overflow: visible !important; }
  .sheet { box-shadow: none !important; }
  main > section { margin: 0 !important; }
</style>
"""


def sheet_size(html):
    """页面可在自己的 <style> 里改 --sheet-w / --sheet-h；读不到就用配方默认 600×1000。"""
    def pick(name, default):
        found = re.findall(rf"{name}\s*:\s*(\d+)px", html)
        return int(found[-1]) if found else default
    return pick("--sheet-w", 600), pick("--sheet-h", 1000)


def print_pdf(page):
    """按页面的打印样式出 PDF（show-me.css 定为 A4），放在页面旁边、同名 .pdf。返回 (路径, 错误信息)。
    数据图先全部画出、reduced motion 下画末帧，再打印（render.mjs 的 pdf 任务）。"""
    out = page.with_suffix(".pdf")
    results, err = run_jobs([{"url": page.resolve().as_uri(), "reduced": True, "pdf": str(out)}])
    if results is None:
        return None, err or "找不到 Chrome/Chromium 或 Node 22+"
    if results[0].get("error"):
        return None, results[0]["error"]
    return out, None


def shoot_sheets(page, theme="light", scale=2):
    """把每张 .sheet 渲染成 PNG：按卡的尺寸开视口，隐藏 chrome 与桌面，两倍像素。
    返回 (输出文件列表, 错误信息)。"""
    import tempfile
    html = page.read_text(encoding="utf-8")
    # 只数 class 里独立的 sheet 一词：sheet-stage / sheet-body 不算
    n = len(re.findall(r'class=["\'](?:[^"\']*\s)?sheet(?:\s[^"\']*)?["\']', html))
    if not n:
        return [], "页面里没有 .sheet"
    w, h = sheet_size(html)
    # shell.js 的 fit() 视口比卡窄时把卡等比缩小；截图视口就是卡宽，读出缩放说明隐藏 chrome 的样式没在 fit() 之前生效
    scaled = "[].map.call(document.querySelectorAll('.sheet'), function(s){ return s.style.transform; }).join(' ').trim()"
    jobs = []
    with tempfile.TemporaryDirectory() as td:
        for i in range(n):
            hide = "".join(
                f".sheet-stage:nth-of-type({j + 1}){{display:none!important}}" for j in range(n) if j != i
            )
            # 样式放进 <head>：fit() 在页面脚本执行时就量版心，追加在文末的样式那时还没生效
            themed = html.replace(
                "<head>",
                f'<head><script>try{{localStorage.setItem("show-me-theme","{theme}")}}catch(e){{}}</script>'
                + SHOT_CSS + f"<style>{hide}</style>", 1,
            )
            probe = Path(td) / f"shot-{i}.html"
            probe.write_text(themed, encoding="utf-8")
            suffix = f"-{i + 1}" if n > 1 else ""
            out = page.with_name(f"{page.stem}{suffix}{'-dark' if theme == 'dark' else ''}.png")
            jobs.append({"url": probe.as_uri(), "width": w, "height": h, "dpr": scale, "mobile": False,
                         "eval": scaled, "shot": str(out)})
        results, err = run_jobs(jobs)
    if results is None:
        return [], err or "找不到 Chrome/Chromium 或 node 22+"
    outs = []
    for job, r in zip(jobs, results):
        if r.get("error"):
            return outs, f"截图失败：{r['error']}"
        if r.get("value"):
            return outs, f"截图失败：卡片被缩放（{r['value']}），截出来不是原尺寸"
        outs.append(Path(job["shot"]))
    return outs, None


# ── 整页快照（--snap）──────────────────────────────────────────────
# 眼睛关的替身：agent 没有交互浏览器，但能读图。每个主题 × 宽度按视口高度切片截图（长图读进来会被降采样），
# 每片写明含哪几节，小修后只重读受影响的那几片；外加页面自带导出器的 Markdown。
SNAP_EVAL = """(function(){
  var heads = [].map.call(document.querySelectorAll('#doc h2'), function(h){
    return [Math.round(h.getBoundingClientRect().top + scrollY), h.textContent.replace(/\\s+/g, ' ').trim()];
  });
  return {md: window.showMeMarkdown ? window.showMeMarkdown() : null,
    reply: window.showMeReply ? window.showMeReply() : null, heads: heads};
})()"""
SNAP_SLICE = {390: 1600, 500: 1600}  # 每片高度：读图时不被明显降采样（2026-10 实测 1280×1500、500×1600 读得清）；其余宽度 1500


def snap_page(page, out_dir, widths=(390, 500, 1280), themes=("light", "dark")):
    """返回 (输出列表 [(路径, 说明)], 提示信息列表, 错误信息或 None)。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    md_from = ("light" if "light" in themes else themes[0], max(widths))
    jobs = [{"url": page.resolve().as_uri(), "width": w, "theme": t, "reduced": True, "eval": SNAP_EVAL,
             "slices": {"prefix": str(out_dir / f"{t}-{w}"), "height": SNAP_SLICE.get(w, 1500)}}
            for t in themes for w in widths]
    results, err = run_jobs(jobs)
    if results is None:
        return [], [], err or "找不到 Chrome/Chromium 或 node 22+"
    outs, notes = [], []
    for job, r in zip(jobs, results):
        if r.get("error"):
            return outs, notes, f"{job['theme']} {job['width']}px：{r['error']}"
        heads = r["value"]["heads"]
        for s in r["slices"]:
            names = [h for top, h in heads if s["top"] <= top < s["top"] + s["height"]]
            about = "含：" + "、".join(names) if names else ("（页首）" if s["top"] == 0 else "（接上一片）")
            outs.append((Path(s["path"]), about))
        if (job["theme"], job["width"]) == md_from:
            md = out_dir / "export.md"
            md.write_text(r["value"]["md"] or "", encoding="utf-8")
            outs.append((md, ""))
            if r["value"]["md"] is None:
                notes.append("页面没有 window.showMeMarkdown：导出器缺失，export.md 为空")
            if r["value"].get("reply") is not None:  # 只有开启回复能力的页面有 showMeReply
                reply = out_dir / "reply.md"
                reply.write_text(r["value"]["reply"], encoding="utf-8")
                outs.append((reply, ""))
    return outs, notes, None


CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)


def find_chrome():
    import shutil
    for p in CHROME_PATHS:
        if Path(p).exists():
            return p
    for n in ("google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(n)
        if p:
            return p
    return None


RENDER_SCRIPT = Path(__file__).resolve().parent / "render.mjs"


def run_jobs(jobs):
    """在一个无头 Chrome 实例里依次跑完 jobs（scripts/render.mjs，走 CDP），返回 (结果列表, 错误信息)。
    任务与结果的字段见 render.mjs 文件头。找不到 Chrome 或 node、或 node 早于 22（没有内置 WebSocket）时
    返回 (None, None)：调用方按「这道关没跑」处理。"""
    import contextlib, json, os, shutil, signal, subprocess, tempfile
    chrome, node = find_chrome(), shutil.which("node")
    if not chrome or not node:
        return None, None
    with tempfile.TemporaryDirectory() as td:
        spec = Path(td) / "jobs.json"
        spec.write_text(json.dumps({"chrome": chrome, "jobs": jobs}, ensure_ascii=False), encoding="utf-8")
        # 运行器单独一个进程组：超时或被中断时连同它启动的 Chrome 一起结束，不留孤儿进程
        proc = subprocess.Popen([node, str(RENDER_SCRIPT), str(spec)], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, encoding="utf-8", start_new_session=True)

        def stop():
            # 先对整组发 SIGTERM：运行器（cdp.mjs）收到后结束 Chrome、删掉配置目录再退出；最多等 5 秒，再 SIGKILL 剩下的。
            # 进程组可能已经全部退出（ProcessLookupError）；macOS 上组长被回收后再 killpg 还可能报 PermissionError。
            # 两种都忽略，否则会盖掉原来的 KeyboardInterrupt，或让超时路径崩掉
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=5)
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)

        try:
            out, err = proc.communicate(timeout=90 * len(jobs) + 30)
        except subprocess.TimeoutExpired:
            stop()
            proc.communicate()
            return None, "Chrome 运行器超时"
        except BaseException:  # Ctrl-C 等：单独的进程组收不到终端发来的信号，要自己结束它
            stop()
            raise
    if proc.returncode == 3:
        return None, None
    if proc.returncode:
        return None, (err.strip().splitlines() or [f"运行器退出码 {proc.returncode}"])[-1]
    try:
        return json.loads(out), None
    except ValueError:
        return None, f"运行器的输出不是完整的 JSON（{len(out)} 字节）"


# 390 用 CDP 的手机模拟（--window-size 最窄只到 500px，模拟不受这个限制），只查横向溢出、报 WARN；
# 字号、对比度、倍率这些检查只在 500 / 1024 / 1280 跑。
def render_check(page, widths=(500, 1024, 1280)):
    """返回 (issues, notes, measured, ran)。issues 是 ERROR，notes 是 WARN；
    ran=False 表示没有 Chrome、node 或 node 早于 22，这道关没跑。"""
    import html as htmllib, tempfile

    html = page.read_text(encoding="utf-8")
    issues, notes, measured = [], [], []
    clipped = []  # 越框文字跨宽度去重：数据图的 viewBox 不随视口变，同一处在每个宽度都会报
    with tempfile.TemporaryDirectory() as td:
        probe = Path(td) / "probe.html"
        # 固定亮色主题：对比度在亮色下最差；其余几何检查与主题无关，固定下来结果也不随本机外观变
        probe.write_text(html.replace(
            "<head>", '<head><script>document.documentElement.dataset.theme="light";'
            'try{localStorage.setItem("show-me-theme","light")}catch(e){}</script>', 1) + PROBE,
            encoding="utf-8")
        # 一个 Chrome 依次跑完所有宽度（scripts/render.mjs）。PROBE 把结果写进 <title>；包回 --dump-dom 的样子，
        # 下面的正则与 unescape 原样沿用。读标题元素的文本而不是 document.title：后者会合并连续空格。
        # reduced motion 下量末帧，与 gallery.py 的探针、--snap 一致：逐帧布局的图（如 K09 力导向图）
        # 在无头 Chrome 里不一定跑完，量到的是节点还在原点的中间状态
        title = "(document.querySelector('head > title') || {}).textContent || ''"
        results, err = run_jobs([{"url": probe.as_uri(), "width": w, "reduced": True, "eval": title}
                                 for w in (390, *widths)])
        if results is None:  # err 为空：没有 Chrome、node 或 node 早于 22，这道关没跑；err 非空：运行器出错，记 ERROR
            return ([f"渲染检查跑不起来：{err}"] if err else []), [], [], False
        wrap = lambda r: "<title>" + htmllib.escape(r.get("value") or "", quote=False) + "</title>"
        why = lambda r: r.get("error") or "；".join(r.get("errors", [])[:2]) or "页面没写回结果"
        # 390（手机）只看横向溢出，报 WARN：字号类检查在 500px 已经量过窄版
        phone = re.search(r"<title>PROBE\|(\d+)\|(\d+)\|(.*?)\|", wrap(results[0]), re.S)
        if not phone:
            notes.append(f"390px（手机）：探针没返回结果（{why(results[0])}），这一档没查")
        elif int(phone.group(1)) > int(phone.group(2)) + 1:
            who = htmllib.unescape(phone.group(3).strip())
            notes.append(f"390px（手机）视口横向溢出：文档宽 {phone.group(1)}px" + (f"；越界元素：{who}" if who else "")
                         + "。手机上要横向拖动整页，把越界元素收窄或放进局部滚动容器（visual-system.md「响应式与打印」）")
        for w, r in zip(widths, results[1:]):
            out = wrap(r)
            m = re.search(r"<title>PROBE\|(\d+)\|(\d+)\|(.*?)\|(.*?)\|(.*?)\|(.*?)\|(?P<contrast>.*?)\|(?P<scaled>.*?)\|(?P<clipped>.*?)\|(?P<chartsmall>.*?)</title>", out, re.S)
            if not m:
                issues.append(f"{w}px：探针没返回结果（{why(r)}）")
                continue
            try:
                sw, cw = (int(value) for value in m.group(1, 2))
            except ValueError:
                issues.append(f"{w}px：探针返回了无效宽度")
                continue
            who = m.group(3).strip()
            measured.append(cw)
            if sw > cw + 1:
                issues.append(f"{cw}px 视口横向溢出：文档宽 {sw}px"
                              + (f"；越界元素：{who}" if who else ""))
            elif "定尺卡溢出" in who and w == max(widths):
                issues.append(who)
            small = htmllib.unescape(m.group(4).strip())  # --dump-dom 把 <title> 里的 < 转义了
            if small and w == max(widths):  # viewBox 单位与视口宽度无关，报一次
                issues.append(f"图内字号低于下限：{small}。装不下改 <title> hover 出，不缩字号硬塞（charts.md「文字」）")
            text = htmllib.unescape(m.group(5).strip())
            if text and w == max(widths):
                issues.append(f"正文字号过小：{text}。多半是页面 <style> 的宽选择器（如 .xxx p）压掉了骨架字号，"
                              "改窄选择器或换骨架组件（components.md「大数」「指标带」）")
            diag = htmllib.unescape(m.group(6).strip())
            if diag:
                issues.append(f"{cw}px 下示意图字号渲染后低于 8px：{diag}。宽版缩得太小就画窄版，"
                              "窄版控制 viewBox 宽度（diagrams.md「窄屏另画一版」）；Mermaid 图把主流向改成 TD、"
                              "缩短标签或拆成两幅（diagrams.md「Mermaid 图」）")
            contrast = htmllib.unescape(m.group("contrast").strip())
            if contrast and w == max(widths):
                issues.append(f"文字对比度不足（亮色主题；正文要 4.5:1，大字要 3:1）：{contrast}。次要文字用 --color-muted-foreground，"
                              "主角色写字用 --chart-hero-text，纯装饰的字加 aria-hidden=\"true\"（visual-system.md「对比度」）")
            scaled = htmllib.unescape(m.group("scaled").strip())
            if scaled and w == max(widths):
                notes.append(f"{cw}px 下图的显示倍率超出 0.8–1.5：{scaled}。单张图独占整栏时写成 .fig.wide 配 800 宽 viewBox，"
                             "按单位计数的图（刻度、珠子、点阵）把单位细一档，保持标记间距（charts.md「五件套外壳」）")
            chartsmall = htmllib.unescape(m.group("chartsmall").strip())
            if chartsmall:
                notes.append(f"{cw}px 下数据图字号渲染后低于 7.5px：{chartsmall}。手机上读不清：按 diagrams.md「窄屏另画一版」"
                             "补一版窄图（.diagram-narrow，viewBox 宽 320–360），宽窄两版各自 reveal（charts.md「五件套外壳」）")
            for c in htmllib.unescape(m.group("clipped").strip()).split("；"):
                if c and c not in clipped:
                    clipped.append(c)
    if clipped:
        notes.append(f"文字越出图框，SVG 外的部分会被裁掉：{'；'.join(clipped[:6])}"
                     + (f" 等 {len(clipped)} 处" if len(clipped) > 6 else "")
                     + "。把字挪进 viewBox 或缩短；确实放不下再加宽 viewBox，不缩字号（charts.md「交付前自检」第 3 条）")
    return issues, notes, measured, True


def main():
    if any(arg == "--style" or arg.startswith("--style=") for arg in sys.argv[1:]):
        print("ERROR  --style 已移除；show-me-html 现在只有一套自有视觉系统。", file=sys.stderr)
        return 2

    ap = argparse.ArgumentParser(description="内联资产并自检 show-me-html 页面")
    ap.add_argument("page", type=Path)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--no-render", action="store_true", help="跳过无头浏览器的溢出检查")
    ap.add_argument(
        "--open",
        action="store_true",
        help="自检通过后用系统默认浏览器打开（macOS: open / Windows: os.startfile / Linux·WSL: wslview→xdg-open）",
    )
    ap.add_argument(
        "--shot",
        nargs="?",
        const="light",
        choices=("light", "dark", "both"),
        help="share-card 配方：自检通过后把每张 .sheet 截成 PNG（两倍像素，放在页面旁边）。默认浅色，可选 dark / both",
    )
    ap.add_argument("--pdf", action="store_true",
                    help="自检通过后按打印样式出一份 A4 PDF，放在页面旁边（同名 .pdf）")
    ap.add_argument(
        "--snap",
        nargs="?",
        const="",
        metavar="DIR",
        help="自检通过后按 light/dark × 390/500/1280px 切片截图（每片约一屏多高，输出时写明每片含哪几节），并导出 Markdown 到 export.md，开启回复能力的页面另写 reply.md；不给 DIR 时写到新建的临时目录。供眼睛关读图用",
    )
    ap.add_argument("--snap-theme", choices=("light", "dark", "both"), default="both",
                    help="--snap 拍哪个主题，默认 both；小修只拍受影响的主题")
    ap.add_argument("--snap-width", default="390,500,1280", metavar="W[,W…]",
                    help="--snap 拍哪些视口宽度（px），逗号分隔，默认 390,500,1280；小于 500 按手机模拟")
    args = ap.parse_args()
    try:
        snap_widths = tuple(int(x) for x in args.snap_width.split(",") if x.strip())
    except ValueError:
        snap_widths = ()
    if not snap_widths or any(not 320 <= w <= 2560 for w in snap_widths):
        ap.error("--snap-width 要写 320–2560 之间的整数，逗号分隔，例如 390,1280")

    if not args.page.exists():
        sys.exit(f"ERROR  找不到文件：{args.page}")
    html = args.page.read_text(encoding="utf-8")

    build_errors, build_warns = [], []
    if not args.check_only:
        if compile_math(args.page, build_errors, build_warns):
            html = args.page.read_text(encoding="utf-8")
        if compile_mermaid(args.page, build_errors, build_warns):
            html = args.page.read_text(encoding="utf-8")
        html, changed, used, images, code_ref_count, langs, warns_from_build = build(
            html, build_errors, args.page.absolute().parent, Path.cwd())
        build_warns += warns_from_build
        if changed:
            args.page.write_text(html, encoding="utf-8")
            print(f"已合成  {args.page}  图标={len(used)} 个  图片={images} 张  代码引用={code_ref_count} 处"
                  f"{'  语法=' + ','.join(sorted(langs)) if langs else ''}"
                  f"  体积={len(html.encode('utf-8'))/1024:.0f} KB")

    errors, warns = check(html, args.page, allow_legacy_recipe=args.check_only, just_built=not args.check_only)
    errors = build_errors + errors
    warns = build_warns + warns

    rendered, measured = False, []
    if not args.no_render and not errors:
        render_issues, render_notes, measured, rendered = render_check(args.page)
        errors += render_issues
        warns += render_notes

    for w in warns:
        print(f"WARN   {w}")
    for e in errors:
        print(f"ERROR  {e}")

    if errors:
        print(f"\n自检未通过：{len(errors)} 个错误。")
        return 1

    print(f"自检通过{f'（{len(warns)} 个警告需逐条判断）' if warns else ''}。")
    if rendered:
        print(f"渲染检查：{' / '.join(f'{w}px' for w in measured)} 无横向溢出；390px 手机视口另查，溢出只报 WARN。")
    elif not args.no_render:
        print("渲染检查未运行：找不到 Chrome/Chromium 或 node 22+。横向溢出没有被验证过，"
              "自己在浏览器里拉一遍窄屏，不要报「已验证」。")

    if args.snap is not None:
        import tempfile
        out_dir = Path(args.snap) if args.snap else Path(tempfile.mkdtemp(prefix=f"show-me-snap-{args.page.stem}-"))
        themes = ("light", "dark") if args.snap_theme == "both" else (args.snap_theme,)
        outs, notes, err = snap_page(args.page, out_dir, snap_widths, themes)
        for path, about in outs:
            print(f"已快照  {path}" + (f"  {about}" if about else ""))
        for n in notes:
            print(f"注意    {n}")
        if err:
            print(f"--snap 未完成：{err}")

    if args.shot:
        for theme in (("light", "dark") if args.shot == "both" else (args.shot,)):
            outs, err = shoot_sheets(args.page, theme)
            for o in outs:
                print(f"已截图  {o}")
            if err:
                print(f"--shot 未完成：{err}")

    if args.pdf:
        out, err = print_pdf(args.page)
        print(f"已导出  {out}" if out else f"--pdf 未完成：{err}")

    if args.open:  # 走到这里自检已通过：有 ERROR 时上面已经 return 1
        if not open_page(args.page.resolve()):
            print("--open 未执行：找不到可用的打开命令（macOS 需要 open，"
                  "Linux/WSL 需要 wslview 或 xdg-open，Windows 用 os.startfile）。")
        else:
            print(f"已在默认浏览器打开 {args.page}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
