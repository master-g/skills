/* show-me 图表运行时 —— 只有工具函数，没有图型。
   页面出现 data-chart 时由 build.py 内联到 JS 占位符处；图型代码从 assets/gallery/ 复制。
   颜色一律写 token（var(--ink) / var(--ink-45) / var(--chart-hero)），fill/stroke 里的 var() 会被搬进 style。 */
window.showMeChart = (function () {
  const NS = "http://www.w3.org/2000/svg";
  const PAINT = new Set(["fill", "stroke"]);
  const el = (p, t, a = {}) => {
    const n = document.createElementNS(NS, t);
    let style = "";
    for (const k in a) {
      if (a[k] == null) continue;
      if (PAINT.has(k) && String(a[k]).includes("var("))
        style += `${k}:${a[k]};`;
      else if (k === "style") style += a[k] + ";";
      else n.setAttribute(k, a[k]);
    }
    if (style) n.setAttribute("style", style);
    p.appendChild(n);
    return n;
  };
  const txt = (p, a, s) => {
    const n = el(p, "text", a);
    n.textContent = s;
    return n;
  };
  const tip = (n, s) => {
    const t = document.createElementNS(NS, "title");
    t.textContent = s;
    n.appendChild(t);
  };
  /* 确定性伪随机：演示数据与肌理抖动刷新后长得一样，截图可回归 */
  const rnd = (i, k) =>
    Math.abs(((i * 73856093) ^ (k * 19349663)) % 1000) / 1000;
  const D2R = Math.PI / 180;
  const pol = (cx, cy, r, deg) => [
    cx + r * Math.cos(deg * D2R),
    cy + r * Math.sin(deg * D2R),
  ];
  const sect = (cx, cy, r0, r1, a0, a1) => {
    const big = a1 - a0 > 180 ? 1 : 0;
    const [xa, ya] = pol(cx, cy, r1, a0),
      [xb, yb] = pol(cx, cy, r1, a1);
    const [xc, yc] = pol(cx, cy, r0, a1),
      [xd, yd] = pol(cx, cy, r0, a0);
    return `M${xa} ${ya} A${r1} ${r1} 0 ${big} 1 ${xb} ${yb} L${xc} ${yc} A${r0} ${r0} 0 ${big} 0 ${xd} ${yd} Z`;
  };
  /* 手绘感圆：圆周叠两个慢波加噪声，seed 定形 */
  const blob = (x, y, r, seed) => {
    const n = Math.max(14, Math.round(r * 1.6)),
      pts = [];
    for (let t = 0; t < n; t++) {
      const a = (t / n) * Math.PI * 2;
      const w =
        1 +
        0.055 * Math.sin(a * 2 + seed * 7) +
        0.04 * Math.sin(a * 3 + seed * 13) +
        (rnd(seed + t, 3) - 0.5) * 0.03;
      pts.push([x + Math.cos(a) * r * w, y + Math.sin(a) * r * w]);
    }
    let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let t = 0; t < n; t++) {
      const p = pts[t],
        q = pts[(t + 1) % n];
      d += ` Q${p[0].toFixed(1)} ${p[1].toFixed(1)} ${((p[0] + q[0]) / 2).toFixed(1)} ${((p[1] + q[1]) / 2).toFixed(1)}`;
    }
    return d + " Z";
  };
  /* 发丝语法：所有图块共用的粗细、点径、字号与墨色层级。构图各图自定，这些数只从这里取。
     数据线用发丝，主角只加粗一档；网格比数据更细更淡；点分三级（点标、标点、头点）；
     刻度与数值是小号等宽字加字距，类目名用正文字。两条补充：主角系列整体升一档，
     否则发丝下的橙色会发虚；大量叠加的线（丝线、辐条）用 mass 浅墨，否则叠密了自己会变深。
     网格用 ink-30 而非更浅一档：深色主题下 ink-22 的发丝几乎看不见。
     文字不用 quiet / mass / guide，它们是线和面的墨；次要文字用 note（卡面上 5.2:1）。
     抖动：线宽处处相同，长度、位置、点径、弯度带一点确定性的不齐，配上足够的密度，
     才有半手绘半机器的质感。抖动只加在不编码数据的维度上：档的横向长度可以抖，
     柱高、射线长度、点的个数不能抖。 */
  const G = {
    line: {
      grid: 0.35,
      base: 0.5,
      data: 0.6,
      heroData: 0.95,
      hero: 1.2,
      thread: 0.45,
      heroThread: 0.8,
      // 2026-12 收敛轮（规格「图形规则」1）：基础型的档与刻度 1.0；编辑型发丝中位 0.6、最粗 0.8；
      // 可见的线不细于 floor，只有不编码数据的纹理例外。已迁移的图块用这四个数，旧图块仍用上面的
      rung: 1.0,
      hair: 0.6,
      hairMax: 0.8,
      floor: 0.5,
    },
    dot: { tick: 0.9, mark: 2.1, head: 3.1 },
    type: {
      tick: 9,
      label: 10,
      value: 10,
      track: 0.5,
      num: 10,
      cat: 9,
      unit: 8,
    },
    ink: {
      strong: "var(--ink)",
      data: "var(--ink-70)",
      quiet: "var(--ink-45)",
      note: "var(--color-muted-foreground)",
      mass: "var(--ink-30)",
      guide: "var(--ink-30)",
      // 类目标签：对比度 4.5–5.7，不深于 ink-65；卡面与纸面各取一档，见 show-me.css 的 --chart-label
      label: "var(--chart-label)",
    },
    // 相对幅度：len 线段长度、size 点径、bend 曲线控制点；pos 是绝对位移（viewBox 单位）；accent 为改用 strong 墨的比例
    // cluster 给成簇的点（每点一个单位）：spread 是按点距算的位移比例，size 是点径倍数的上下限，
    // 取值 lo + (hi - lo) * rnd ** 1.8，多数点偏小、少数点大。点簇尺度下 ±14% 的点径看不出来
    jitter: {
      len: 0.08,
      pos: 0.4,
      size: 0.14,
      bend: 0.14,
      accent: 0.2,
      cluster: { spread: 0.28, size: [0.72, 1.32] },
      // 透明度乘数的范围（规格「手工感抖动」）：只给明度不编码数据的图元
      alpha: [0.75, 1],
    },
  };
  // 确定性抖动：返回 [-amp, amp] 内的值，同一 (i, k) 永远相同，刷新与截图可回归
  const jit = (i, k, amp) => (rnd(i + 1, k + 7) - 0.5) * 2 * amp;
  // 文字属性：txt(s, tick({ x, y }), "2k")。传入的属性覆盖默认值
  const tick = (a) => ({
    "font-size": G.type.tick,
    fill: G.ink.note,
    "letter-spacing": G.type.track,
    ...a,
  });
  const value = (a, hero) => ({
    "font-size": G.type.value,
    "font-weight": 600,
    fill: hero ? "var(--chart-hero-text)" : G.ink.strong,
    "letter-spacing": G.type.track * 0.6,
    ...a,
  });
  const label = (a) => ({
    "font-size": G.type.label,
    fill: G.ink.data,
    class: "name",
    ...a,
  });
  /* 2026-12 收敛轮的图内文字三档（规格「图内文字层级」），已迁移的图块用这三个，旧图块仍用 tick / value / label：
     num 数值标注 10、600、墨色；cat 类目标签 9、400、--chart-label；unit 单位说明行 8、加字距、拉丁大写（CSS .unit）。 */
  const num = (a, hero) => ({
    "font-size": G.type.num,
    "font-weight": 600,
    fill: hero ? "var(--chart-hero-text)" : G.ink.strong,
    ...a,
  });
  const cat = (a) => ({
    "font-size": G.type.cat,
    "font-weight": 400,
    fill: G.ink.label,
    class: "name",
    ...a,
  });
  const unit = (a) => ({
    "font-size": G.type.unit,
    fill: G.ink.note,
    class: "unit",
    ...a,
  });
  // 透明度抖动：返回 [0.75, 1] 内的乘数，三位小数，同一 (i, k) 永远相同；写进 stroke-opacity / fill-opacity，
  // 不写 opacity（入场动画 .fade 动的是 opacity）
  const alpha = (i, k) => {
    const [lo, hi] = G.jitter.alpha;
    return +(lo + (hi - lo) * rnd(i + 3, k + 29)).toFixed(3);
  };
  const motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fmt = (v, d = 0) =>
    Number(v).toLocaleString("en-US", {
      maximumFractionDigits: d,
      minimumFractionDigits: d,
    });

  /* reveal：滚入视野才画，滚出视野停；figure 里的 .fig-replay 按钮重播。
     循环定时器与 rAF 登记在 svg 上，停/重播前清掉 —— 循环图型不停会一直逼出重绘，
     页面越长越贵（图滚出视口后开销反而更高）。静态图画完即摘掉观察，永不重画。
     reduced-motion 下同样画：CSS 动画为 none，循环图型自己看 motion 决定走静态末帧。 */
  const reveal = (svg, fn) => {
    const stop = () => {
      const live = (svg._timers || []).length;
      (svg._timers || []).forEach((t) => {
        clearInterval(t);
        cancelAnimationFrame(t);
      });
      svg._timers = [];
      svg._live = false;
      return live;
    };
    const go = () => {
      stop();
      // 只清图形，保留无障碍契约要求的 <title>/<desc>
      [...svg.children].forEach((c) => {
        if (!/^(title|desc)$/i.test(c.tagName)) c.remove();
      });
      svg._live = true;
      fn(svg, { keep: (t) => svg._timers.push(t), motion });
    };
    /* 两道阈值：露出 20% 起画，完全离开才停 —— 中间的部分可见不来回切。 */
    const io = new IntersectionObserver(
      (es) => {
        const r = es[es.length - 1].intersectionRatio;
        if (r >= 0.2) {
          if (!svg._live) go();
        } else if (r === 0 && svg._live && !stop()) io.unobserve(svg);
      },
      { threshold: [0, 0.2] }
    );
    io.observe(svg);
    const btn = svg.closest("figure")?.querySelector(".fig-replay");
    if (btn) btn.addEventListener("click", go);
    svg._replay = go;
  };
  return {
    el,
    txt,
    tip,
    rnd,
    pol,
    sect,
    blob,
    reveal,
    motion,
    fmt,
    NS,
    G,
    jit,
    tick,
    value,
    label,
    num,
    cat,
    unit,
    alpha,
  };
})();
