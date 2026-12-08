# 交互配方

自有组件层覆盖不到的交互，代码在这里。**照抄，不要重写**，这些实现已经处理键盘路径与边界情况。

标签页、下拉菜单继续使用保留的 basecoat JS；对话框、折叠和普通控件使用浏览器原生能力。外观都来自 `assets/show-me.css`，见 `components.md`。

共同约束：

- 所有可操作元素必须是真 `<button>` / `<a>` / `<input>`，或带 `tabindex="0"` + 键盘处理。
- 页面 chrome（工具条、筛选器、导出按钮）加 `data-md-skip`，否则会被复制进 Markdown。
- 自动播放的动效包在 `@media (prefers-reduced-motion: no-preference)` 里。
- 交互图必须在图头写明能怎么操作（「拖动这个循环」「挑一个改动」），否则读者不会发现它能动。

---

## 拖拽排序（看板 / 优先级列表）

原生 HTML5 拖放，附带键盘替代路径 —— 只有鼠标能用的看板等于没做无障碍。

```html
<div class="board" data-md-skip-controls>
  <section class="col" data-col="todo">
    <h3>待处理 <span class="badge" data-count>0</span></h3>
    <div class="slot"></div>
  </section>
  <section class="col" data-col="doing">
    <h3>进行中 <span class="badge" data-count>0</span></h3>
    <div class="slot"></div>
  </section>
</div>
```

```css
.board {
  display: grid;
  gap: 1rem;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
}
.slot {
  min-height: 6rem;
  display: grid;
  gap: 0.5rem;
  align-content: start;
  padding: 0.5rem;
  border: 1px dashed var(--color-border);
  border-radius: var(--radius);
}
.slot.over {
  border-color: var(--color-primary);
  background: var(--color-accent);
}
.ticket {
  cursor: grab;
}
.ticket.dragging {
  opacity: 0.5;
}
```

```js
let dragged = null;
document.querySelectorAll(".ticket").forEach((el) => {
  el.draggable = true;
  el.tabIndex = 0;
  el.addEventListener("dragstart", () => {
    dragged = el;
    el.classList.add("dragging");
  });
  el.addEventListener("dragend", () => {
    el.classList.remove("dragging");
    dragged = null;
    recount();
  });
  // 键盘替代：← → 在列之间移动
  el.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const slots = [...document.querySelectorAll(".slot")];
    const i = slots.indexOf(el.closest(".slot"));
    const next = slots[i + (e.key === "ArrowRight" ? 1 : -1)];
    if (next) {
      next.appendChild(el);
      el.focus();
      recount();
    }
  });
});
document.querySelectorAll(".slot").forEach((slot) => {
  slot.addEventListener("dragover", (e) => {
    e.preventDefault();
    slot.classList.add("over");
  });
  slot.addEventListener("dragleave", () => slot.classList.remove("over"));
  slot.addEventListener("drop", (e) => {
    e.preventDefault();
    slot.classList.remove("over");
    if (dragged) slot.appendChild(dragged);
    recount();
  });
});
function recount() {
  document
    .querySelectorAll(".col")
    .forEach(
      (c) =>
        (c.querySelector("[data-count]").textContent =
          c.querySelectorAll(".ticket").length)
    );
}
recount();
```

## 幻灯片键盘导航

`slide-deck` 的固定画布、翻页、地址同步和打印前画图都靠这一段脚本，放在页面脚本的**最后**（图表块的 `reveal(...)` 都已调用之后）。画布几何和打印规则在 `show-me.css`，脚本只做状态。翻页控件写在 `.layout` 之后、`<!--SHOW-ME:JS-->` 之前（`main` 的直接子元素只能是 `section`）：

```html
<nav class="deck-nav" data-md-skip aria-label="翻页">
  <button
    type="button"
    class="btn"
    data-variant="ghost"
    data-size="icon-sm"
    data-deck-prev
    aria-label="上一页"
    title="上一页（←）"
  >
    <i data-lucide="chevron-left"></i>
  </button>
  <span class="deck-pos" aria-live="polite">1 / 8</span>
  <button
    type="button"
    class="btn"
    data-variant="ghost"
    data-size="icon-sm"
    data-deck-next
    aria-label="下一页"
    title="下一页（→）"
  >
    <i data-lucide="chevron-right"></i>
  </button>
  <span class="deck-hint">← → 翻页</span>
</nav>
```

```js
(() => {
  const slides = [...document.querySelectorAll("main#doc > section.slide")];
  const N = slides.length;
  if (!N) return;
  const narrow = matchMedia("(max-width: 640px)");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const pos = document.querySelector(".deck-nav .deck-pos");
  const charts = (s) => s.querySelectorAll("figure[data-chart] svg");
  const entered = new Set();
  let cur = -1;
  /* ?slide=N 为准，兼容 #N 和 #sN */
  const parse = () => {
    const q = new URLSearchParams(location.search).get("slide");
    const h = location.hash.match(/^#s?(\d+)$/);
    const n = parseInt(q || (h && h[1]) || "1", 10);
    return Math.min(N, Math.max(1, n || 1)) - 1;
  };
  const show = (i) => {
    i = Math.min(N - 1, Math.max(0, i));
    if (i === cur) return;
    if (cur >= 0) {
      slides[cur].classList.remove("is-current");
      slides[cur].classList.add("seen"); // 回来时图停在终态
    }
    slides[i].classList.add("is-current");
    cur = i;
    if (!entered.has(i)) {
      entered.add(i);
      /* 首次进入：重画本页的图，入场动画从头播 */
      if (!reduce.matches) charts(slides[i]).forEach((s) => s._replay?.());
    }
    if (pos) pos.textContent = `${i + 1} / ${N}`;
    const u = new URL(location.href);
    u.searchParams.set("slide", String(i + 1));
    u.hash = "";
    try {
      history.replaceState(history.state, "", u); // 不为每次翻页加一条历史
    } catch (e) {}
  };
  /* 同步画好所有页的图：打印不依赖翻页，也不依赖异步的 beforeprint */
  slides.forEach((s) => charts(s).forEach((svg) => svg._replay?.()));
  const fit = () =>
    document.documentElement.style.setProperty(
      "--k",
      String(Math.min(innerWidth / 1600, innerHeight / 900))
    );
  fit();
  addEventListener("resize", fit);
  document.body.classList.add("deck-on");
  /* 焦点在这些控件上时，方向键和空格归控件 */
  const SKIP =
    'input, select, textarea, [contenteditable=""], [contenteditable="true"], ' +
    '[role="slider"], [role="spinbutton"], [role="listbox"], [role="tablist"], ' +
    '[role="menu"], .fig [tabindex], svg [tabindex]';
  addEventListener("keydown", (e) => {
    if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
    if (narrow.matches) return; // 窄屏是长文，键盘交还浏览器滚动
    const t = e.target instanceof Element ? e.target : null;
    if (t?.closest(SKIP)) return;
    if (e.key === " " && t?.closest("button, a[href], summary")) return;
    let to = null;
    if (["ArrowRight", "PageDown"].includes(e.key)) to = cur + 1;
    else if (["ArrowLeft", "PageUp"].includes(e.key)) to = cur - 1;
    else if (e.key === " ") to = e.shiftKey ? cur - 1 : cur + 1;
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = N - 1;
    if (to === null) return;
    e.preventDefault();
    show(to);
  });
  document
    .querySelector(".deck-nav [data-deck-prev]")
    ?.addEventListener("click", () => show(cur - 1));
  document
    .querySelector(".deck-nav [data-deck-next]")
    ?.addEventListener("click", () => show(cur + 1));
  /* 地址栏里改 #N 时以 hash 为准（此时 ?slide 还是上一页） */
  addEventListener("hashchange", () => {
    const h = location.hash.match(/^#s?(\d+)$/);
    if (h) show(+h[1] - 1);
  });
  addEventListener("popstate", () => show(parse()));
  show(parse());
})();
```

这段脚本兑现的行为，每条都在原型实验里用无头 Chrome 量过：

- **地址**：`?slide=N` 直接打开第 N 页，`#N` 也认；翻页用 `replaceState` 写回 `?slide=N`，不新增历史记录（连翻 8 页后 `history.length` 仍是 2）。不写 `#N`：页内锚点（目录、脚注）会和它抢 hash。
- **焦点**：焦点在输入框、select、滑块或图里带 `tabindex` 的节点上时，方向键和空格不翻页；焦点在按钮上时空格按下按钮（如「重播」），方向键照常翻页。
- **动画**：`reveal` 只管「滚入才画」，画布模式下隐藏页是 `display:none`，再显示时 CSS 入场动画会从头播。脚本因此自己记「进过哪页」：首次进入重画并播放，离开时加 `.seen`，`show-me.css` 让 `.seen` 页的入场动画直接取终态。
- **适用范围**：以上只在用 CSS 入场类的图上验证过。靠 `keep` 登记定时器或 rAF 的图（K07、K14–K16 等）在隐藏页上会被 `reveal` 停在中间帧，打印和返回时的行为未验证。
- **打印**：加载时同步对每张图调一次 `_replay()`，所以从没翻到的页也已画好；`show-me.css` 的打印规则再关掉入场动画。Chrome 的 `printToPDF` 确实会派发 `beforeprint`，但不等它里面的异步工作，不要把画图放进 `beforeprint`。
- **窄屏**：≤ 640px 不进画布模式，按键交还浏览器，页面是连续长文。

页面上要能看见「← → 翻页」：翻页胶囊里的 `.deck-hint` 就是它。

## 旋钮驱动实时预览

```html
<div class="field">
  <label for="k-radius">圆角 <output for="k-radius">8</output>px</label>
  <input
    type="range"
    id="k-radius"
    min="0"
    max="24"
    value="8"
    data-bind="--demo-radius"
    data-unit="px"
  />
</div>
<div class="preview" style="border-radius: var(--demo-radius, 8px)">…</div>
```

```js
document.querySelectorAll("[data-bind]").forEach((inp) => {
  const out = document.querySelector(`output[for="${inp.id}"]`);
  const sync = () => {
    document.documentElement.style.setProperty(
      inp.dataset.bind,
      inp.value + (inp.dataset.unit || "")
    );
    if (out) out.textContent = inp.value;
    document.querySelectorAll("[data-snippet]").forEach(render);
  };
  inp.addEventListener("input", sync);
  sync();
});
```

`data-snippet` 是随旋钮更新的 markup 展示块 —— 读者要能把调好的结果抄走，否则旋钮只是玩具。

滑块本身长什么样归骨架管，见下方「滑块与其它原生控件」。

## 图（figure）的固定外壳

一页里出现两张以上图时，全部套同一个外壳：**标题 + 单位行 / 操作提示 + 内容 + 来源 + 图注**。
CSS 已在 `show-me.css`（`.fig*`、`.charts` 栅格、入场动画类），页面不再复制；完整契约与数据图版本见 `charts.md`「五件套外壳」。

```html
<figure class="fig">
  <div class="fig-box">
    <div class="fig-head">
      <span class="fig-title">钱花到哪儿去了</span>
      <span class="fig-hint" data-md-skip>拖动这个循环</span>
    </div>
    <!-- 控件与画面。所有控件加 data-md-skip -->
  </div>
  <figcaption>
    累计成本按 token 归属拆开。前缀带线性增长，负载带按平方增长 ——
    所以它最终一定赢。
  </figcaption>
</figure>
```

**图内也要有间距节奏，不要让每个元素自己声明 margin。**
和骨架的 `main > section > * + *` 同一套思路 —— 间距由「谁排在谁后面」决定，`show-me.css` 已给 `.fig-box > * + *` 默认 0.5rem，
页面只补紧耦合的对子：

```css
/* 紧耦合的一对：后者是前者的标签或刻度，贴紧才读得出从属 */
.fig-axis + .bars {
  margin-top: 0.25rem;
}
/* 角标溢出 svg 上下缘时，后面那块要让开 */
.plot + * {
  margin-top: 1.75rem;
}
```

元素自己带 margin 的写法在**只有一张图**时看不出问题，多一张就露馅：
`.chips { margin-top: 1rem }` 在「条带在上、按钮在下」的图里是对的，
换成「按钮在上、条带在下」的图，按钮上方就是 2rem、下方是 **0** —— 按钮直接贴着条带。
这个 bug 真发生过，而且只有人眼看得出来。

三条硬要求：

- **`fig-hint` 不能省。**「挑一个改动」「拖动这个循环」「拖动切换点」—— 没有它，一半读者不会发现图能动。数据图用 `fig-sub` 写单位与图例，动态图型把操作提示接在同一行。
- **图注承载论点，不重复标题。** 每条 `figcaption` 单独拎出来也要是一句成立的结论。
- 图头、控件、旋钮全部 `data-md-skip`；标题与图注**不加**，它们要进 Markdown 导出。

## 先写模型，再写图

一页里多张图讲同一件事时，**先写出那个模型函数，三张图和正文里的每个数字都从它派生**。
这不是代码复用，是正确性保证 —— 没人手打过数字，数字就不可能编错。

```js
/* 例：agent 循环的逐回合成本模型。三张图 + 正文金额都调用它 */
const M = 1e6,
  READ = 0.1,
  WRITE = 1.25;
function simulate(P0, D, bases) {
  const rows = [];
  let cum = 0;
  for (let i = 0; i < bases.length; i++) {
    const p = bases[i],
      L = P0 + i * D;
    const switched = i > 0 && bases[i] !== bases[i - 1];
    let read = 0,
      write = 0;
    /* 第 0 回合、以及任何切换的回合，整份上下文都要重写进缓存（无读价）；L 在 i=0 时正好等于 P0 */
    if (i === 0 || switched) write = L + D;
    else {
      read = L;
      write = D;
    }
    const cost = (read * READ * p + write * WRITE * p) / M;
    cum += cost;
    rows.push({ n: i + 1, cost, cum, base: p, switched });
  }
  return rows;
}
```

正文里写「这趟往返花掉 $1.17」时，那个 $1.17 应该是 `simulate(...)` 跑出来的，不是抄进 HTML 的。
模型建好之后，先在命令行跑一遍对齐已知数字，再开始画图。

## 入屏自播一次

图第一次进视口时自己演示一帧，之后不再打扰，另配一个手动重播。

```js
const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

/* 首次进入视口触发一次，然后断开 */
function onReveal(el, fn) {
  if (REDUCE) {
    fn();
    return;
  }
  const io = new IntersectionObserver(
    ([e]) => {
      if (e.isIntersecting) {
        io.disconnect();
        fn();
      }
    },
    { threshold: 0.35 }
  );
  io.observe(el);
}

onReveal(document.getElementById("fig2"), play);
```

重播按钮用文字标签就够：`<button class="linkish">[重放]</button>`。

数字本身的动效走下面的「数字滚动（odometer）」，**不要再另写一个数值插值函数** ——
两套东西做同一件事，页面上就会出现两种手感。

## 相对基线的差值图

回答「这个策略比对照组好还是差」时，**不要画两条绝对成本曲线让读者自己比**，画差值：
一条 Δ 曲线加一条零线，零线上方与下方填不同颜色。翻过零线的那一刻就是结论。

```html
<svg
  viewBox="0 0 1000 260"
  preserveAspectRatio="none"
  role="img"
  aria-label="相对于对照组的累计差，零线以上为更差"
>
  <defs>
    <clipPath id="below">
      <rect id="clip-below" x="0" width="1000"></rect>
    </clipPath>
    <clipPath id="above">
      <rect id="clip-above" x="0" y="0" width="1000"></rect>
    </clipPath>
  </defs>
  <path
    id="fill-below"
    fill="var(--chart-3)"
    fill-opacity=".24"
    clip-path="url(#below)"
  ></path>
  <path
    id="fill-above"
    fill="var(--chart-1)"
    fill-opacity=".24"
    clip-path="url(#above)"
  ></path>
  <path
    id="line"
    fill="none"
    stroke="var(--chart-1)"
    stroke-width="2"
    vector-effect="non-scaling-stroke"
  ></path>
  <line
    id="zero"
    x1="0"
    x2="1000"
    stroke="var(--chart-5)"
    stroke-dasharray="3 5"
    vector-effect="non-scaling-stroke"
  ></line>
</svg>
```

```js
/* delta[] 是「本策略 − 对照组」的累计差。纵轴要把零线摆进画面，上下各留 12% 余量。 */
const flat = Math.max(...delta) - Math.min(...delta) === 0;
const lo = flat ? -0.05 : Math.min(0, ...delta);
const span = (flat ? 0.05 : Math.max(0, ...delta)) - lo,
  pad = span * 0.12;
const X = (i) => (i / (delta.length - 1)) * 1000;
const Y = (v) => 260 - ((v - (lo - pad)) / (span + pad * 2)) * 260;
const zeroY = Y(0);

const line = delta.map((v, i) => `${i ? "L" : "M"} ${X(i)} ${Y(v)}`).join(" ");
const area = `${line} L ${X(delta.length - 1)} ${zeroY} L 0 ${zeroY} Z`;
document.getElementById("line").setAttribute("d", line);
document
  .getElementById("line")
  .setAttribute(
    "stroke",
    delta.at(-1) > 0 ? "var(--chart-1)" : "var(--chart-3)"
  );
["fill-below", "fill-above"].forEach((id) =>
  document.getElementById(id).setAttribute("d", area)
);
document.getElementById("zero").setAttribute("y1", zeroY);
document.getElementById("zero").setAttribute("y2", zeroY);
document.getElementById("clip-below").setAttribute("y", zeroY);
document
  .getElementById("clip-below")
  .setAttribute("height", Math.max(0, 260 - zeroY));
document
  .getElementById("clip-above")
  .setAttribute("height", Math.max(0, zeroY));
```

零线的两侧各写一行小字说明方向（「↑ 比不做还贵」/「↓ 省下来的钱」），否则读者要猜哪边是好。
`vector-effect="non-scaling-stroke"` 必须写 —— `preserveAspectRatio="none"` 会把线宽也拉变形。

## 术语 tooltip

给外行读者补词，又不打断行文。词条集中放一处，正文只写引用。

```html
<span class="gloss-wrap"
  ><button type="button" class="gloss">稳定前缀</button
  ><span class="gloss-pop" data-md-skip
    >请求之间逐字节相同的那段开头。所有可缓存的东西都住在这里。</span
  ></span
>
```

```css
.gloss {
  appearance: none;
  background: none;
  border: 0;
  padding: 0;
  font: inherit;
  color: inherit;
  cursor: help;
  text-decoration: underline dotted var(--color-border);
  text-underline-offset: 3px;
}
.gloss:is(:hover, :focus-visible) {
  text-decoration-color: var(--color-primary);
}
.gloss-wrap {
  position: relative;
  display: inline-block;
}
.gloss-pop {
  position: absolute;
  z-index: 40;
  left: 50%;
  bottom: 100%;
  transform: translateX(-50%);
  margin-bottom: 0.5rem;
  width: min(19rem, 78vw);
  padding: 0.6rem 0.75rem;
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
  background: var(--color-card);
  color: var(--color-muted-foreground);
  font-size: 0.8rem;
  font-weight: 400;
  line-height: 1.6;
  text-align: left;
  display: none;
  pointer-events: none; /* 不要用 visibility/opacity，见下 */
}
.gloss-wrap:is(:hover, :focus-within) .gloss-pop {
  display: block;
}
.gloss-pop[data-below] {
  bottom: auto;
  top: 100%;
  margin: 0.5rem 0 0;
}
```

```js
/* 贴视口边时横向夹回来；靠页顶时翻到下方 */
document.querySelectorAll(".gloss-wrap").forEach((w) => {
  const pop = w.querySelector(".gloss-pop");
  const place = () => {
    pop.style.transform = "translateX(-50%)";
    delete pop.dataset.below;
    if (w.getBoundingClientRect().top < 190) pop.dataset.below = "";
    const r = pop.getBoundingClientRect(),
      pad = 12;
    let shift = 0;
    if (r.left < pad) shift = pad - r.left;
    else if (r.right > innerWidth - pad) shift = innerWidth - pad - r.right;
    if (shift) pop.style.transform = `translateX(calc(-50% + ${shift}px))`;
  };
  w.addEventListener("pointerenter", place);
  w.addEventListener("focusin", place);
});
```

四个坑：

- **藏浮层必须用 `display: none`，不能用 `visibility: hidden` 或 `opacity: 0`。**
  绝对定位元素即使不可见也照样撑出横向滚动，`build.py` 的窄屏检查会直接报 ERROR。
  代价是没有淡入过渡 —— 值得。
- 触发器必须是真 `<button>`，键盘能 focus，`:focus-within` 才生效。
- 浮层加 `data-md-skip`，否则每个术语的解释都会掉进 Markdown 导出里，正文被切碎。
- `.gloss-wrap` 内部不能有多余空白，否则术语和标点之间会多出一个空格；用示例里那种把 `>` 折到下一行的写法。

## 用动效编码论点，不要用它装饰

一段动效要么承载页面的论点，要么就不该存在。

反例与正例是同一张图：讲「缓存失效只向右流动」时，把失效的层级涂成均匀的红色块，
读者只知道「这几块变红了」；**换成一道从 position 0 向右扫过去、逐层错开的渐变**，
方向本身就成了论据 —— 读者不用读图注也知道失效是往哪边跑的。

```css
.seg {
  position: relative;
}
.seg::after {
  content: "";
  position: absolute;
  inset: 0 auto 0 0;
  width: 0;
  pointer-events: none;
  background: linear-gradient(
    90deg,
    transparent,
    color-mix(in oklab, var(--color-destructive) 34%, transparent)
  );
}
.seg[data-state="hit"]::after {
  animation: seg-wipe 0.45s var(--ease-expo) both;
  animation-delay: var(--wipe-delay, 0s); /* 逐层错开，波才看得出方向 */
}
@keyframes seg-wipe {
  from {
    width: 0;
  }
  to {
    width: 100%;
  }
}
@media (prefers-reduced-motion: reduce) {
  .seg[data-state="hit"]::after {
    animation: none;
    width: 100%;
  }
}
```

```js
tiers.forEach((el, k) => {
  if (k < from) {
    delete el.dataset.state;
    return;
  }
  el.style.setProperty("--wipe-delay", (k - from) * 0.08 + "s");
  el.dataset.state = "";
  delete el.dataset.state;
  void el.offsetWidth; // 强制回流，动画才会重放
  el.dataset.state = "hit";
});
```

`void el.offsetWidth` 那一行不能省：CSS 动画只在类名**变化**时触发，同一个状态重复设置
不会重放，波就只在第一次点击时出现。

## 滑块与其它原生控件

**滑块的外观由 `show-me.css` 统一提供，页面不要自己重写。** 自有 CSS 同时覆盖裸 `input[type=range]`、`.field` 和 `.input` 包裹；`build.py` 有一道 WARN 防止裸控件样式被误删。

轨道的已填充部分由 `--slider-value` 驱动，骨架的事件委托负责同步；这与 basecoat JS 是否内联无关。

旋钮的标签这样写，值靠右、等宽、随拖动实时更新：

```html
<label class="knob">
  <span class="knob-label"
    >前缀 P₀ <output for="k-p0" id="k-p0-out">15K</output></span
  >
  <input
    type="range"
    id="k-p0"
    min="2000"
    max="60000"
    step="1000"
    value="15000"
  />
</label>
```

## 控件用等宽，正文用正文字体

图里的 chips、旋钮标签、统计数字全部走 `var(--font-mono)`，正文保持 `--font-sans`。
这一条是「仪表盘感」的全部来源：控件是仪器，正文是文章，两者不该是同一种声音。
中文控件文案都很短，等宽的缺点在这个尺度上看不出来。

**分类色与语义色别混。** 模型身份、数据序列走 `var(--chart-1..5)`；
「坏了 / 比对照组差 / 失效」走 `var(--color-destructive)`。同一张图里两者同时存在很常见
（条带按模型上色、曲线按好坏上色），分错了读者就读不出哪个是身份、哪个是判断。

## 数字滚动（odometer）

统计数字瞬跳，读者看不出哪个数变了。让每一位像里程表一样滚过去，变化本身就成了信息。

**不要为此引库。** Motion 的浏览器版 140 KB（gzip 46 KB），而本 skill 的页面是单文件、
逐份转发的，没有跨页缓存可摊薄；Calligraph 更是 React 组件（peer deps 是 react + react-dom），
在原生页面里根本用不了。下面这段是从 Calligraph 的 Slots 里把做法搬出来的原生实现，
连缓动一起不到 120 行。

```css
.odo {
  display: inline-flex;
  align-items: baseline;
  font-variant-numeric: tabular-nums;
}
.odo-static {
  display: inline-block;
  white-space: pre;
}
.odo-col {
  position: relative;
  display: inline-block;
  vertical-align: top;
  line-height: 1.15;
  mask-image: linear-gradient(
    to bottom,
    transparent 0,
    #000 0.3em,
    #000 calc(100% - 0.3em),
    transparent 100%
  );
  mask-repeat: no-repeat;
  mask-size: 100% 100%;
  -webkit-mask-image: linear-gradient(
    to bottom,
    transparent 0,
    #000 0.3em,
    #000 calc(100% - 0.3em),
    transparent 100%
  );
  -webkit-mask-repeat: no-repeat;
  -webkit-mask-size: 100% 100%;
}
.odo-w {
  visibility: hidden;
} /* 宽度撑子，同时定住基线 */
.odo-d {
  position: absolute;
  inset: 0 0 auto 0;
  text-align: center;
}
.odo-text {
  /* 给导出与读屏用，视觉上不占位 */
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
```

```js
/* ── 缓动。与视觉系统的 --ease-expo 同形；数字反馈不使用过冲。 ── */
const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;
const EASE = (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t));

/* ── 数字滚动（odometer）───────────────────────────────────────────────
   做法借自 Calligraph 的 Slots（React + Motion），这里是原生实现。三个关键决定：

   1. 每一位只渲染 10 个 span，按环形距离钳到 ±1 行 —— 窗口附近永远只有三个数字，
      不是一条 0–9 的长纸带。
   2. 每一位各记一个**不封顶**的计数器 cum：9→0 时 cum 加 1 而不是减 9，
      所以进位是往前滚，不会倒回去。
   3. 上下用 mask 淡出，不用 overflow:hidden —— 后者会把行内基线搞坏，
      数字就和旁边的 "$" 对不齐了。

   静止时 cum 是整数，数字正好停在窗口中央，读起来是清楚的。这也是不能直接用
   v / 10^p 连续推位置的原因：那样静止时个位会停在两个数之间。

   用法：const set = odometer(el, (v) => "$" + v.toFixed(2)); set(1.17);
   set() 可以每帧调（滑块拖动），只有位数变化时才会重建 DOM。 */
function odometer(el, format, opts = {}) {
  const dur = REDUCE ? 0 : (opts.duration ?? 420);
  const stag = REDUCE ? 0 : (opts.stagger ?? 18);
  const ease = EASE;
  const isDigit = (c) => c >= "0" && c <= "9";

  el.classList.add("odo");
  const sr = document.createElement("span");
  sr.className = "odo-text";
  let cols = [],
    shape = null,
    raf = 0,
    prev = null,
    prevValue = 0;

  /* 位数变化时重建。按「从右数第几个数字」继承旧列的 cum，
     $9.70 → $10.05 这种进位才不会让所有列一起乱跳。 */
  function build(str) {
    const inherited = cols
      .slice()
      .reverse()
      .map((c) => c.cum);
    el.textContent = "";
    cols = [];
    const digits = [...str].filter(isDigit).length;
    let seen = 0;
    for (const ch of str) {
      if (!isDigit(ch)) {
        const s = document.createElement("span");
        s.className = "odo-static";
        s.textContent = ch;
        s.setAttribute("aria-hidden", "true");
        s.dataset.mdSkip = "";
        el.appendChild(s);
        continue;
      }
      const fromRight = digits - 1 - seen;
      const col = document.createElement("span");
      col.className = "odo-col";
      col.setAttribute("aria-hidden", "true");
      /* 十个数字面不能进 Markdown 导出，否则一个数字导出成 "0123456789" ×N。
         导出读的是下面那个 .odo-text。 */
      col.dataset.mdSkip = "";
      const w = document.createElement("span");
      w.className = "odo-w";
      w.textContent = "0";
      col.appendChild(w);
      const faces = [];
      for (let n = 0; n < 10; n++) {
        const d = document.createElement("span");
        d.className = "odo-d";
        d.textContent = n;
        col.appendChild(d);
        faces.push(d);
      }
      const start = inherited[fromRight];
      cols.push({
        faces,
        cum: start === undefined ? Number(ch) : start,
        cur: start === undefined ? Number(ch) : start,
        i: seen,
      });
      el.appendChild(col);
      seen++;
    }
    el.appendChild(sr);
  }

  const mod = (n, m) => ((n % m) + m) % m;

  function paint() {
    for (const c of cols) {
      for (let n = 0; n < 10; n++) {
        let off = mod(n - c.cur, 10);
        if (off > 5) off -= 10;
        const y = -Math.max(-1, Math.min(1, off)) * 100;
        c.faces[n].style.transform = `translateY(${y}%)`;
      }
    }
  }

  function run() {
    const from = cols.map((c) => c.cur);
    const t0 = performance.now();
    cancelAnimationFrame(raf);
    const step = (now) => {
      let busy = false;
      cols.forEach((c, i) => {
        const k = Math.max(0, (now - t0 - i * stag) / (dur || 1));
        if (k < 1) busy = true;
        c.cur = from[i] + (c.cum - from[i]) * ease(Math.min(1, k));
      });
      paint();
      if (busy) raf = requestAnimationFrame(step);
    };
    if (dur === 0) {
      cols.forEach((c) => (c.cur = c.cum));
      paint();
      return;
    }
    raf = requestAnimationFrame(step);
  }

  return function set(value) {
    const str = String(format(value));
    if (str === prev) return;
    const sh = [...str].map((c) => (isDigit(c) ? "#" : c)).join("");
    if (sh !== shape) {
      shape = sh;
      build(str);
    }
    sr.textContent = str;
    el.setAttribute("aria-label", str);
    /* 方向由值本身决定：数字变大就往前滚，变小就往回滚 —— 9→0 才不会
       在「加一」和「减九」之间随机挑一个。 */
    const dir = prev === null ? 1 : Math.sign(value - prevValue) || 1;
    prev = str;
    prevValue = value;
    let seen = 0;
    for (const ch of str) {
      if (!isDigit(ch)) continue;
      const c = cols[seen++];
      const target = Number(ch);
      const old = mod(c.cum, 10);
      let diff = target - old;
      if (dir > 0 && diff < 0) diff += 10;
      if (dir < 0 && diff > 0) diff -= 10;
      c.cum += diff;
    }
    run();
  };
}
```

三个关键决定，照抄时不要改：

- **每一位只渲染 10 个 span，按环形距离钳到 ±1 行。** 窗口附近永远只有三个数字，
  DOM 里不是一条 0–9 的长纸带。
- **每一位各记一个不封顶的计数器 `cum`。** 9→0 时 `cum` 加 1 而不是减 9，进位才是往前滚的。
  静止时 `cum` 是整数，数字正好停在窗口中央 —— 这就是不能直接拿 `v / 10^p` 连续推位置的原因，
  那样静止时个位会停在两个数之间，读起来是糊的。
- **上下用 `mask` 淡出，不用 `overflow: hidden`。** 后者会破坏行内基线，数字就和旁边的
  `$`、`,` 对不齐了。`mask-repeat: no-repeat` 必须写，否则渐变会平铺，等于没遮。
- **`Math.max(0, …)` 那一夹不是防御性代码。** `performance.now()` 在无头浏览器和虚拟时钟下
  会回退，`k` 变负时缓动函数会炸成几千倍，数字直接跳成 `$-2363.285`。这个坑真踩过。

其它注意：

- 十个数字面带 `data-md-skip`，导出读的是 `.odo-text` —— 少了这条，一个数字会导出成
  `0123456789` 重复 N 遍。
- `set()` 可以每帧调（滑块拖动），只有**位数**变化时才重建 DOM。
- `prefers-reduced-motion` 下 duration 归零，直接落位。
- 一页里滚动的数字不要超过一屏能看到的三五个。全页都在滚等于全页都不重要。

## 缓动

视觉系统给了两条，`--ease-expo` 与 `--ease-physical`，**别再造第三条**。

| token             | 曲线                             | 用在哪                       |
| ----------------- | -------------------------------- | ---------------------------- |
| `--ease-expo`     | `cubic-bezier(0.19, 1, 0.22, 1)` | 位移、淡入淡出、折叠、数字   |
| `--ease-physical` | `cubic-bezier(0.2, 0.8, 0.2, 1)` | 只用于拖拽释放等物理状态反馈 |

JS 数字动效使用上面 odometer 代码里的 `EASE`，它与 `--ease-expo` 同形。普通阅读反馈不使用过冲；拖拽释放才消费 `--ease-physical`。

时长：位移与淡入 180–260 ms，数字滚动 400–450 ms，页面级揭示 ≤ 600 ms。
超过 600 ms 的动效读者会开始等它，那就成了负担。

## 可点击的 SVG 节点

手写 SVG 的图按这一节写；Mermaid 源码编译出来的图见下一节「可点击的 Mermaid 节点」。

```html
<svg viewBox="0 0 720 220" role="img" aria-labelledby="flow-title flow-desc">
  <title id="flow-title">请求处理流程</title>
  <desc id="flow-desc">请求先到 ingress，再转给后端服务。</desc>
  <g
    class="node"
    tabindex="0"
    role="button"
    data-node="ingress"
    aria-label="ingress 节点"
  >
    <rect x="16" y="80" width="140" height="56" rx="8" />
    <text x="86" y="113" text-anchor="middle">ingress</text>
  </g>
</svg>
<aside id="node-detail" aria-live="polite"></aside>
```

```css
svg .node rect {
  fill: var(--color-card);
  stroke: var(--color-border);
  stroke-width: 1.5;
}
svg .node text {
  fill: var(--color-foreground);
  font: 500 12px var(--font-sans);
}
svg .node {
  cursor: pointer;
}
svg .node:is(:hover, :focus-visible) rect {
  stroke: var(--color-primary);
}
svg .node[aria-pressed="true"] rect {
  stroke: var(--color-primary);
  stroke-width: 2.5;
}
```

```js
const DETAIL = {
  ingress: { title: "ingress", body: "TLS 终止与路由。" },
  // …
};
const pick = (g) => {
  document
    .querySelectorAll("svg .node")
    .forEach((n) => n.setAttribute("aria-pressed", String(n === g)));
  const detail = document.getElementById("node-detail");
  const value = DETAIL[g.dataset.node];
  detail.replaceChildren();
  if (!value) return;
  const title = document.createElement("h3");
  const body = document.createElement("p");
  title.textContent = value.title;
  body.textContent = value.body;
  detail.append(title, body);
};
document.querySelectorAll("svg .node").forEach((g) => {
  g.addEventListener("click", () => pick(g));
  g.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      pick(g);
    }
  });
});
```

## 可点击的 Mermaid 节点

Mermaid 图（`diagrams.md`「Mermaid 图」）的 SVG 每次构建都重新生成，按钮属性写不进源码，由页面脚本在加载时补上。
编译出的每个节点是 `g.pele-node`，`data-id` 就是源码里的节点 id（`A[提交 PR]` 的 `A`）。详情表用节点 id 作键：

```html
<div class="diagram-layout">
  <div class="diagram-canvas">
    <pre class="mermaid">
flowchart LR
  accTitle: 请求处理流程
  accDescr: 请求先到 ingress，再转给后端服务。
  ingress[ingress] --> svc[后端服务]
</pre>
  </div>
  <aside
    class="node-detail"
    id="node-detail"
    aria-live="polite"
    data-md-skip
  ></aside>
</div>
```

`.diagram-layout`、`.diagram-canvas`、`.node-detail` 是 `flowchart` 配方的版式类（图在左、详情栏在右并随滚动停靠，窄屏时详情栏排到图后）；
别的配方里把图放进普通的 `figure.fig > .fig-box`，详情栏跟在 figure 后面，脚本不变。

```js
const DETAIL = {
  ingress: { title: "ingress", body: "TLS 终止与路由。" },
  // …键是 Mermaid 源码里的节点 id；没有详情的节点不写，保持不可点
};
const nodes = document.querySelectorAll(".pele-node[data-id]");
const pick = (id) => {
  nodes.forEach(
    (n) =>
      n.hasAttribute("role") &&
      n.setAttribute("aria-pressed", String(n.dataset.id === id))
  );
  const title = document.createElement("h3");
  const body = document.createElement("p");
  title.textContent = DETAIL[id].title;
  body.textContent = DETAIL[id].body;
  document.getElementById("node-detail").replaceChildren(title, body);
};
nodes.forEach((g) => {
  const value = DETAIL[g.dataset.id];
  if (!value) return;
  g.closest("svg").setAttribute("role", "group");
  g.setAttribute("role", "button");
  g.setAttribute("tabindex", "0");
  g.setAttribute("aria-label", value.title);
  g.setAttribute("aria-pressed", "false");
  g.addEventListener("click", () => pick(g.dataset.id));
  g.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      pick(g.dataset.id);
    }
  });
});
```

- 悬停、聚焦和选中的样式 `show-me.css` 已经给了（认 `role="button"` 和 `aria-pressed`），页面不用再写。
- 横向图有宽窄两版，同一个节点在两版里各有一个 `g`。上面的写法按 id 选中，两版一起标记，切换视口后选中态还在。
- 含按钮的图把 `<svg>` 的 `role` 从 `img` 改成 `group`：`img` 的子元素对读屏器不可见，按钮会读不到。
- 一页有多幅 Mermaid 图、节点 id 又重名时，把选择器收窄到那一幅图的容器（给 `figure` 一个 id）。

## 筛选 / 搜索

```js
const q = document.getElementById("filter");
q.addEventListener("input", () => {
  const t = q.value.trim().toLowerCase();
  let n = 0;
  document.querySelectorAll("[data-searchable]").forEach((el) => {
    const hit = !t || el.textContent.toLowerCase().includes(t);
    el.hidden = !hit;
    if (hit) n++;
  });
  document.getElementById("filter-count").textContent = `${n} 项`;
});
```

`hidden` 的元素会被「复制为 Markdown」跳过 —— 筛选后导出得到的正是读者看到的内容。

## 侧栏目录 + 滚动高亮

**骨架已内置，不要手写。** 骨架脚本（`assets/shell.js`，build 时注入）会扫描 `#doc` 的 h2/h3 自动生成右侧目录：
指示条随滚动滑动到当前节，点击条目平滑跳转。≥80rem 且条目 ≥2 时出现，否则整块不存在。
单个标题豁免加 `data-toc-skip`。目录整块带 `data-md-skip`，不进 Markdown 导出。

## 页面回复

**运行时已内置，不要手写。** `<body data-reply>` 的页面由 `build.py` 内联 `assets/reply.js`：决定块的作答、按节评论、本地保存、工具条与页尾的回复按钮、清空作答都由它负责，标记契约见 `components.md`「决定块」。页面脚本要读回复时调 `window.showMeReply()`，不要另写一份汇总。

`--snap` 的 `reply.md` 只覆盖标记与初始状态；下面这些靠真实浏览器或 `probe_page.mjs` 核对，没跑就写「未验证」：

- 点选单选与多选：选项整行可点，选中的一行有边框和底色；工具条计数随之变化。只用键盘时，Tab 进入单选组、方向键改选，Space 勾选复选框。
- 评论：Tab 到某节的「评论」按钮，Enter 展开、焦点落进文本框，Esc 收起并回到按钮；写过的节按钮变成「评论（已写）」。
- 刷新页面：选择和评论都还在。重做页面后决定块变了，旧作答不再套上来。
- 「清空作答」点一次变成「再点一次清空」，3 秒内再点才清，控件回到标记和初始状态的样子。
- 点回复按钮：图标换成对勾 1.6 秒，粘出来的文字与 `components.md`「回复」的格式一致，决定一个不漏。
- 打印预览：决定块和当前选择在，评论按钮、回复按钮和页尾一节不在；写了内容的评论以「读者评论：…」随所在节印出。

`probe_page.mjs` 在同一个 Chrome 里逐个控件重载页面，本地存储不清：前一个控件存下的作答会带到后一次加载，读「没反应」时考虑这一点。

## 复制单个代码块

顶部工具条已经能导出整页 Markdown；只有当读者需要**单独**拿走某段代码时才加这个。

```js
document.querySelectorAll("pre").forEach((pre) => {
  const b = document.createElement("button");
  b.className = "btn";
  b.dataset.variant = "ghost";
  b.dataset.size = "sm";
  b.dataset.mdSkip = "";
  b.textContent = "复制代码";
  b.onclick = () => {
    window.showMeCopy(pre.textContent); // 骨架的剪贴板写入，失败时自带回退
    b.dataset.variant = "secondary";
    setTimeout(() => (b.dataset.variant = "ghost"), 1200);
  };
  pre.style.position = "relative";
  b.style.cssText = "position:absolute;top:.5rem;right:.5rem";
  pre.append(b);
});
```

运行时创建的节点不会再经过 `build.py`。因此这里使用文字标签，不要把生成内容写进 `innerHTML`。
