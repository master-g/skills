#!/usr/bin/env node
// 检查技能自带样式表和图表模板里算得出来的显示问题：文字对比度、图内字号、行内代码折行、
// 变体的悬停底色、旧浏览器会整条作废的选择器、打印尺寸与代码换行、版面宽度。
// 用法: node scripts/check-styles.mjs [仓库根目录]。逐条打印「路径: 说明」；0 没有问题，1 有问题，3 一个样式表都没找到。
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";

const ROOT = process.argv[2] ?? ".";
const AA = 4.5; // WCAG AA，正文字号
const problems = new Set();
const read = (f) => readFileSync(f, "utf8");
const report = (f, msg) => problems.add(`${relative(ROOT, f)}: ${msg}`);
const list = (dir, ext) =>
  existsSync(dir)
    ? readdirSync(dir)
        .filter((n) => n.endsWith(ext))
        .sort()
        .map((n) => join(dir, n))
    : [];

/** 在最外层的逗号处切开，括号里的逗号不算。 */
function splitTop(text) {
  const out = [""];
  let depth = 0;
  for (const ch of text) {
    depth += (ch === "(") - (ch === ")");
    if (ch === "," && depth === 0) out.push("");
    else out[out.length - 1] += ch;
  }
  return out.map((s) => s.trim());
}

/** 从 start 处的括号起，取到与它配对的括号为止。 */
function balanced(text, start) {
  const open = text[start];
  const close = { "(": ")", "{": "}" }[open];
  let depth = 0;
  for (let i = start; i < text.length; i++) {
    if (text[i] === open) depth++;
    else if (text[i] === close && --depth === 0)
      return text.slice(start, i + 1);
  }
  return text.slice(start);
}

/** 样式规则：{ at: 外层 @ 规则, selectors, body }。 */
function cssRules(css) {
  const rules = [];
  const stack = [];
  let buf = "";
  for (const ch of css.replace(/\/\*[\s\S]*?\*\//g, "")) {
    if (ch === "{") {
      stack.push(buf.trim().replace(/\s+/g, " "));
      buf = "";
    } else if (ch === "}") {
      const sel = stack.pop() ?? "";
      if (!/^@(media|supports|layer|container)/.test(sel))
        rules.push({
          at: stack.join(" "),
          selectors: splitTop(sel),
          body: buf,
        });
      buf = "";
    } else if (ch === ";" && !stack.length) buf = "";
    else buf += ch;
  }
  return rules;
}

// ── 颜色：把 var() 和 oklab 的 color-mix() 算成线性 RGB ──
const mul = (m, v) => m.map((r) => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]);
const RGB_LMS = [
  [0.4122214708, 0.5363325363, 0.0514459929],
  [0.2119034982, 0.6806995451, 0.1073969566],
  [0.0883024619, 0.2817188376, 0.6299787005],
];
const LMS_LAB = [
  [0.2104542553, 0.793617785, -0.0040720468],
  [1.9779984951, -2.428592205, 0.4505937099],
  [0.0259040371, 0.7827717662, -0.808675766],
];
const LAB_LMS = [
  [1, 0.3963377774, 0.2158037573],
  [1, -0.1055613458, -0.0638541728],
  [1, -0.0894841775, -1.291485548],
];
const LMS_RGB = [
  [4.0767416621, -3.3077115913, 0.2309699292],
  [-1.2684380046, 2.6097574011, -0.3413193965],
  [-0.0041960863, -0.7034186147, 1.707614701],
];
const toLab = (c) => mul(LMS_LAB, mul(RGB_LMS, c).map(Math.cbrt));
const fromLab = (c) =>
  mul(
    LMS_RGB,
    mul(LAB_LMS, c).map((x) => x ** 3)
  ).map((x) => Math.min(1, Math.max(0, x)));

/** 算不出（透明色、别的函数）时返回 null。 */
function color(expr, vars, depth = 0) {
  expr = expr.trim();
  if (depth > 30) return null;
  const hex = expr.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i)?.[1];
  if (hex) {
    const full = hex.length === 3 ? hex.replace(/./g, "$&$&") : hex;
    return [0, 2, 4].map((i) => {
      const c = parseInt(full.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
  }
  const ref = expr.match(/^var\(\s*(--[\w-]+)/)?.[1];
  if (ref) return ref in vars ? color(vars[ref], vars, depth + 1) : null;
  const mix = expr.match(/^color-mix\(([\s\S]*)\)$/)?.[1];
  if (!mix) return null;
  const [space, a, b] = splitTop(mix);
  if (space !== "in oklab" || !b) return null;
  const part = (s) => s.match(/^([\s\S]*?)(?:\s+([\d.]+)%)?$/);
  const [, ca, pa] = part(a);
  const [, cb, pb] = part(b);
  const w = pa ? pa / 100 : pb ? 1 - pb / 100 : 0.5;
  const [x, y] = [ca, cb].map((c) => color(c, vars, depth + 1));
  if (!x || !y) return null;
  const [p, q] = [toLab(x), toLab(y)];
  return fromLab(p.map((v, i) => w * v + (1 - w) * q[i]));
}

function lowContrast(fg, bg, vars) {
  const [a, b] = [color(fg, vars), color(bg, vars)];
  if (!a || !b) return false;
  const lum = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05) < AA;
}

function themeVars(rules, theme) {
  const vars = {};
  for (const { at, selectors, body } of rules) {
    const applies =
      selectors.includes(":root") ||
      (theme === "dark" && selectors.includes(':root[data-theme="dark"]'));
    if (at || !applies) continue;
    for (const [, name, value] of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+)/g))
      vars[name] = value.trim();
  }
  return vars;
}

// ── 各项检查 ──
function checkContrast(css, rules) {
  const themes = ["light", "dark"].map((t) => [t, themeVars(rules, t)]);
  const assets = dirname(css);
  const text = (file, what, fg, bg) => {
    for (const [theme, vars] of themes)
      if (lowContrast(fg, bg, vars))
        report(file, `${what}，对比度不到 ${AA}:1（${theme}）`);
  };
  for (const name of Object.keys(themes[0][1])) {
    const role = name.match(/^--(\w+)-foreground$/)?.[1];
    // 次要文字主要写在卡面上，不写在 --muted 底色上
    const bg = role === "muted" ? "--card" : `--${role}`;
    if (role) text(css, `${name} 写在 ${bg} 上`, `var(${name})`, `var(${bg})`);
  }
  for (const name of ["--fg", "--muted", "--mark", "--strong"])
    text(css, `${name} 写在 --bg 上`, `var(${name})`, "var(--bg)");

  const charts = join(assets, "charts.js");
  if (existsSync(charts)) {
    const src = read(charts);
    const ink = Object.fromEntries(
      [
        ...(src.match(/ink:\s*\{[\s\S]*?\}/)?.[0] ?? "").matchAll(
          /(\w+):\s*"(var\([^"]+\))"/g
        ),
      ].map((m) => [m[1], m[2]])
    );
    // 文字样式函数：(a) => ({ "font-size": …, fill: … })
    for (const m of src.matchAll(/=\s*\(a(?:, hero)?\)\s*=>\s*\(?\{/g)) {
      const style = balanced(src, m.index + m[0].length - 1);
      if (!style.includes('"font-size"')) continue;
      for (const [, fill] of style.matchAll(/\bfill:\s*([^\n]+)/g)) {
        for (const [, n] of fill.matchAll(/G\.ink\.(\w+)/g))
          if (ink[n]) text(charts, `文字用 G.ink.${n}`, ink[n], "var(--card)");
        for (const [, v] of fill.matchAll(/"(var\([^"]+\))"/g))
          text(charts, `文字用 ${v}`, v, "var(--card)");
      }
    }
  }
  for (const page of list(join(assets, "gallery"), ".html")) {
    const src = read(page);
    const env = {};
    for (const [, n, v] of src.matchAll(
      /\b([A-Z][A-Z0-9_]*) = ("var\([^"]+\)"|[A-Z][A-Z0-9_]*)\s*[,;]/g
    ))
      env[n] ??= v;
    for (const m of src.matchAll(/\btxt\(/g)) {
      const call = balanced(src, m.index + 3);
      let fill = call.match(
        /\bfill: ([A-Z][A-Z0-9_]*|"var\([^"]+\)")\s*[,}\n]/
      )?.[1];
      for (let i = 0; i < 5 && fill && !fill.startsWith('"'); i++)
        fill = env[fill];
      // 纸色、卡面色和固定深墨写在深色块上，底色不是图卡
      if (!fill?.startsWith('"') || /paper|card|fixed|hero-on/.test(fill))
        continue;
      const v = fill.slice(1, -1);
      text(page, `图内文字用 ${v}`, v, "var(--paper)");
    }
  }
}

function checkChartFonts(css) {
  const script = join(dirname(css), "../scripts/gallery.py");
  const decl =
    existsSync(script) && read(script).match(/MIN_FONT\s*=\s*(.+)/)?.[1];
  if (!decl) return;
  const floor = Math.min(...decl.match(/[\d.]+/g).map(Number));
  for (const page of list(join(dirname(css), "gallery"), ".html"))
    for (const [, size] of read(page).matchAll(/"font-size": ([\d.]+)/g))
      if (Number(size) < floor)
        report(
          page,
          `图内字号 ${size} 低于 gallery.py 的 MIN_FONT 下限 ${floor}`
        );
}

function checkInlineCode(css, rules) {
  const parts = rules
    .filter((r) => !r.at.includes("print"))
    .flatMap((r) => r.selectors.map((sel) => ({ sel, body: r.body })));
  const code = parts.filter((p) => /(^|[\s>)])code$/.test(p.sel));
  if (!code.length) return;
  const wrap = code.filter((p) => /overflow-wrap|word-break/.test(p.body));
  if (!wrap.some((p) => /^(:not\(pre\) ?>? ?)?code$/.test(p.sel)))
    report(css, "行内 code 没有折行规则，长标识符会撑宽窄屏");
  if (
    wrap.some((p) => p.sel === "code" && p.body.includes("anywhere")) &&
    parts.some((p) => p.sel.startsWith(".table")) &&
    !wrap.some((p) => p.sel.includes("table"))
  )
    report(
      css,
      "code 用 overflow-wrap: anywhere，表格里没有另设，列会被压成竖条"
    );
  const keepsCase = code.some(
    (p) => /src|source/.test(p.sel) && p.body.includes("text-transform: none")
  );
  for (const { sel, body } of parts)
    if (
      body.includes("text-transform: uppercase") &&
      /src|source/.test(sel) &&
      !keepsCase
    )
      report(css, `${sel} 整行转大写，里面的 code 没有还原，标识符会被改名`);
}

function checkVariantHover(css, rules) {
  const flat = rules.flatMap((r) =>
    r.selectors.map((sel) => ({ sel, body: r.body }))
  );
  const bases = flat
    .filter((p) => /^\.[\w-]+:hover/.test(p.sel) && /background/.test(p.body))
    .map((p) => p.sel.split(":")[0]);
  for (const base of new Set(bases)) {
    const variants = flat.filter((p) =>
      p.sel.startsWith(`${base}[data-variant=`)
    );
    const name = (p) => p.sel.slice(0, p.sel.indexOf("]") + 1);
    const hovered = new Set(
      variants.filter((p) => p.sel.includes("]:hover")).map(name)
    );
    for (const p of variants)
      if (
        p.sel === name(p) &&
        /(?<![-\w])color:/.test(p.body) &&
        !hovered.has(p.sel)
      )
        report(
          css,
          `${p.sel} 没有自己的 :hover，悬停时文字会落在 ${base}:hover 的底色上`
        );
  }
}

function checkSelectorLists(css, rules) {
  for (const { selectors } of rules) {
    const has = selectors.filter((s) => s.includes(":has("));
    if (has.length && has.length < selectors.length)
      report(
        css,
        `「${has[0]}」和别的选择器写在一个列表里：不认 :has() 的浏览器会丢掉整条规则，拆成单独一条`
      );
  }
}

function checkPrint(css, rules) {
  if (!rules.some((r) => r.at.includes("print"))) return;
  if (
    !rules.some(
      (r) => r.selectors[0].startsWith("@page") && /size/.test(r.body)
    )
  )
    report(css, "有打印样式却没写 @page size，无头浏览器会按 Letter 出 PDF");
  const isPre = (r) => r.selectors.some((s) => /(^|[\s(])pre\b/.test(s));
  const scrolls = rules.some(
    (r) => !r.at && isPre(r) && r.body.includes("overflow")
  );
  const wraps = rules.some(
    (r) => r.at.includes("print") && isPre(r) && r.body.includes("pre-wrap")
  );
  if (scrolls && !wraps)
    report(css, "代码块在屏幕上横向滚动，打印时没有改成换行，长行会被裁掉");
}

function checkPageWidth(css, rules) {
  for (const { selectors, body } of rules) {
    if (selectors[0] !== "body") continue;
    const decl = Object.fromEntries(
      [...body.matchAll(/([\w-]+)\s*:\s*([^;]+)/g)].map((m) => [m[1], m[2]])
    );
    // 只算纯百分比的版面；min(百分比, 上限) 在窄于上限的视口里取百分比
    const percent = (value) => {
      for (let i = 0; i < 8; i++)
        value = value?.replace(/var\((--[\w-]+)\)/g, (_, n) => `(${decl[n]})`);
      value = value
        ?.replace(/min\(([\d.]+%),[^()]*\)/g, "$1")
        .replaceAll("calc", "")
        .replaceAll("%", "");
      return value && /^[\d.\s()+*/-]+$/.test(value)
        ? Function(`return (${value})`)()
        : NaN;
    };
    if (percent(decl.width) + percent(decl["margin-left"]) > 100.01)
      report(css, "body 的左外边距加宽度超过视口，整页会横向滚动");
  }
}

const sheets = list(join(ROOT, "skills"), "").flatMap((skill) =>
  list(join(skill, "assets"), ".css")
);
for (const css of sheets) {
  const rules = cssRules(read(css));
  checkContrast(css, rules);
  checkChartFonts(css);
  checkInlineCode(css, rules);
  checkVariantHover(css, rules);
  checkSelectorLists(css, rules);
  checkPrint(css, rules);
  checkPageWidth(css, rules);
}

if (!sheets.length) {
  console.error("skills/*/assets/ 下没有找到样式表，检查没有对象");
  process.exit(3);
}
if (problems.size) {
  console.error([...problems].join("\n"));
  console.error(`\n${problems.size} 处问题，共检查 ${sheets.length} 个样式表`);
  process.exit(1);
}
console.log(`样式检查通过（${sheets.length} 个样式表）`);
