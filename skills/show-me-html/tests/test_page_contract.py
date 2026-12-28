"""页面自检的输入矩阵：外部资源的各种写法、密钥文件、源页与成品页结论一致、代码引用的边界输入。

逐例起一次解释器太慢，这里在进程内反复调用 build.py 的 main()；不启动浏览器。
"""

import base64
import contextlib
import importlib.util
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"

sys.path.insert(0, str(SKILL / "scripts"))
_spec = importlib.util.spec_from_file_location("show_me_build", SKILL / "scripts" / "build.py")
build = importlib.util.module_from_spec(_spec)
sys.modules["show_me_build"] = build
_spec.loader.exec_module(build)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
# 单独列一份，不引用 build.py 的常量：那边漏了哪个目录，这里才看得出来
SECRET_DIRS = (".git", ".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".password-store")
REMOTE_IMAGE = '<img src="https://cdn.invalid/a.png" alt="x">'

# HTML、SVG 与 CSS 里会加载资源的写法，U 换成地址。build.py 支持新写法时在这里加一行。
RESOURCE_FORMS = {
    "img src": '<img src="U" alt="x">',
    "img src 单引号": "<img src='U' alt='x'>",
    "img src 无引号": "<img alt=x src=U >",
    "img srcset": '<img srcset="U 2x" alt="x">',
    "source srcset": '<picture><source srcset="U"></picture>',
    "source src": '<video><source src="U"></video>',
    "video src": '<video src="U"></video>',
    "video poster": '<video poster="U"></video>',
    "audio src": '<audio src="U"></audio>',
    "track src": '<video><track src="U"></video>',
    "iframe src": '<iframe src="U"></iframe>',
    "embed src": '<embed src="U">',
    "object data": '<object data="U"></object>',
    "input image": '<input type="image" src="U" alt="x">',
    "script src": '<script src="U"></script>',
    "link stylesheet": '<link rel="stylesheet" href="U">',
    "link icon": '<link rel="icon" href="U">',
    "link preload": '<link rel="preload" as="image" href="U">',
    "link modulepreload": '<link rel="modulepreload" href="U">',
    "svg image": '<svg aria-hidden="true"><image href="U"/></svg>',
    "svg image xlink": '<svg aria-hidden="true"><image xlink:href="U"/></svg>',
    "svg use": '<svg aria-hidden="true"><use href="U#a"/></svg>',
    "svg feImage": '<svg aria-hidden="true"><filter id="f"><feImage href="U"/></filter></svg>',
    "svg script": '<svg aria-hidden="true"><script href="U"></script></svg>',
    "svg fill": '<svg aria-hidden="true"><rect fill="url(U#g)" cursor="url(U)"/></svg>',
    "style 属性": '<div style="background:url(U)">x</div>',
    "style 元素": '<style>.zz{background:url("U")}</style>',
    "@import 字符串": '<style>@import "U";</style>',
    "@import url()": "<style>@import url(U);</style>",
    "image-set 字符串": '<style>.zz{background:image-set("U" 1x)}</style>',
    "@font-face": "<style>@font-face{font-family:q;src:url(U)}</style>",
    "cursor": "<style>.zz{cursor:url(U),auto}</style>",
}
# 只对远程地址有意义
CONNECT_FORMS = {
    "link preconnect": '<link rel="preconnect" href="U">',
    "link dns-prefetch": '<link rel="dns-prefetch" href="U">',
}
REMOTE = {
    "远程": "https://cdn.invalid/a.png",
    "协议相对": "//cdn.invalid/a.png",
    "少斜杠的远程": "https:cdn.invalid/a.png",
}


class PageContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def build(self, html, *args, cwd=None):
        """返回 (退出码, 输出, 构建后的页面)；main() 抛异常时测试直接报错。"""
        page = self.root / "page.html"
        page.write_text(html, encoding="utf-8")
        out, old_cwd, old_argv = io.StringIO(), os.getcwd(), sys.argv
        sys.argv = ["build.py", str(page), "--no-render", *args]
        os.chdir(cwd or self.root)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    code = build.main()
                except SystemExit as exit_:
                    code = exit_.code
        finally:
            os.chdir(old_cwd)
            sys.argv = old_argv
        return code or 0, out.getvalue(), page.read_text(encoding="utf-8")

    def shell(self, mark=""):
        html = (FIXTURES / "minimal-shell.html").read_text(encoding="utf-8")
        self.assertIn("</section>", html)
        return html.replace("</section>", mark + "</section>", 1)

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_every_resource_form_is_reported(self):
        code, out, _ = self.build(self.shell())
        self.assertEqual(code, 0, out)
        cases = [
            (name, kind, form.replace("U", url))
            for forms, urls in (
                (RESOURCE_FORMS, {**REMOTE, "本地": "missing/a.png"}),
                (CONNECT_FORMS, REMOTE),
            )
            for name, form in forms.items()
            for kind, url in urls.items()
        ]
        for name, kind, mark in cases:
            with self.subTest(写法=name, 地址=kind):
                self.assertNotEqual(self.build(self.shell(mark))[0], 0, "自检通过了")

    def test_secret_and_unreadable_files_stay_out_of_page(self):
        image = '<img src="{}" alt="图">'
        code_ref = '<pre><code data-src="{}"></code></pre>'
        blocked = [f"{d}/a" for secret in SECRET_DIRS for d in (secret, secret.upper())]
        cases = [(image, f"{name}.png", False) for name in blocked]
        cases += [(code_ref, f"{name}.ts", False) for name in blocked]
        cases += [
            (code_ref, name, False)
            for name in (".env", ".env.local", ".netrc", ".npmrc", "id_rsa", "id_ed25519", "x.pem", "x.key")
        ]
        cases += [(code_ref, name, True) for name in ("a.ts", ".env.example", ".env.sample", "id_utils.ts")]
        cases += [(image, "a.png", True), (image, "locked.png", False), (code_ref, "locked.ts", False)]
        for mark, name, allowed in cases:
            with self.subTest(文件=name, 写法=mark):
                path = self.put(name, PNG if name.endswith(".png") else b"const a = 1;\n")
                if name.startswith("locked"):
                    path.chmod(0)
                    if os.access(path, os.R_OK):
                        continue  # root 读得了任何文件，这一例没有意义
                code, out, _ = self.build(self.shell(mark.format(name)))
                self.assertEqual(code == 0, allowed, out)

    def test_running_inside_secret_directory_is_blocked(self):
        for secret in SECRET_DIRS:
            with self.subTest(目录=secret):
                path = self.put(f"{secret}/a.ts", b"const a = 1;\n")
                mark = '<pre><code data-src="a.ts"></code></pre>'
                self.assertNotEqual(self.build(self.shell(mark), cwd=path.parent)[0], 0)

    def test_source_and_built_page_agree(self):
        source = (FIXTURES / "reply-decisions.html").read_text(encoding="utf-8")
        code, out, built = self.build(source)
        self.assertEqual(code, 0, out)

        def at_end(html):
            cut = html.rindex("</body>")
            return html[:cut] + REMOTE_IMAGE + html[cut:]

        breaks = {
            "去掉回复开关": lambda h: re.sub(r"(<body\b[^>]*?)\s+data-reply(?=[\s>])", r"\1", h, count=1),
            "决定块漏写 class": lambda h: h.replace('class="decision" data-decision="queue"', 'data-decision="queue"', 1),
            "决定块标识重复": lambda h: h.replace('data-decision="gates"', 'data-decision="queue"', 1),
            "决定块没有标识": lambda h: h.replace(' data-decision="queue"', "", 1),
            "同一决定块里选项重名": lambda h: h.replace("方案丙", "方案乙", 1),
            "正文开头的外链图片": lambda h: h.replace("<h1>", REMOTE_IMAGE + "<h1>", 1),
            "页面末尾的外链图片": at_end,
        }
        for name, change in breaks.items():
            for where, html, args in (("源页", source, ()), ("成品页", built, ("--check-only",))):
                with self.subTest(错误=name, 页面=where):
                    broken = change(html)
                    self.assertNotEqual(broken, html, "夹具变了，这一例没有改到页面")
                    self.assertNotEqual(self.build(broken, *args)[0], 0, "自检通过了")

    def test_errors_between_system_scripts_are_reported(self):
        source = (FIXTURES / "reply-decisions.html").read_text(encoding="utf-8")
        built = self.build(source)[2]
        ends = [m.end() for m in re.finditer("</script>", built)]
        self.assertTrue(ends)
        errors = {
            "外链图片": REMOTE_IMAGE,
            "内联事件": '<div onclick="a()">x</div>',
            "空的决定块": '<fieldset data-decision="z"></fieldset>',
        }
        for index, end in enumerate(ends):
            for name, mark in errors.items():
                with self.subTest(错误=name, 第几段脚本之后=index + 1):
                    code = self.build(built[:end] + mark + built[end:], "--check-only")[0]
                    self.assertNotEqual(code, 0, "自检通过了")

    def test_reader_state_is_not_page_content(self):
        source = (FIXTURES / "reply-decisions.html").read_text(encoding="utf-8")
        state = (
            '<script type="application/json" data-reply-state>{"decisions":{},"comments":'
            '{"方案对比":"把 innerHTML 换掉，颜色 #ff0000，onclick= 也去掉"}}</script>'
        )
        cut = source.rindex("</body>")
        code, out, _ = self.build(source[:cut] + state + source[cut:])
        self.assertEqual(code, 0, out)

    def test_bare_and_empty_code_reference_attributes_match(self):
        self.put("a.ts", b"x\n")
        for bare, empty in (
            ("<code data-src>", '<code data-src="">'),
            ('<code data-src="a.ts" data-lines>', '<code data-src="a.ts" data-lines="">'),
        ):
            with self.subTest(写法=bare):
                results = []
                for tag in (bare, empty):
                    code, out, _ = self.build(self.shell(f"<pre>{tag}</code></pre>"))
                    results.append((code, [line for line in out.splitlines() if line.startswith("ERROR")]))
                self.assertEqual(*results)
                self.assertNotIn("None", str(results[0][1]))

    def test_summary_counts_failed_code_references(self):
        self.put("a.ts", b"x\n")
        self.put("b.ts", b"y\n")
        marks = "".join(f'<pre><code data-src="{n}"></code></pre>' for n in ("a.ts", "gone.ts", "b.ts"))
        out = self.build(self.shell(marks))[1]
        self.assertIn("代码引用=3", out)


if __name__ == "__main__":
    unittest.main()
