// Tiny SVG line-chart helper for lesson pages (no external libraries)
const Charts = (() => {
  const NS = "http://www.w3.org/2000/svg";

  function el(name, attrs) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function niceStep(range) {
    if (range <= 0) return 1;
    const raw = range / 4;
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw) return m * p;
    return 10 * p;
  }

  function fmt(v, step) {
    const s = String(+step.toPrecision(3));
    const dec = s.includes(".") ? Math.min(4, s.split(".")[1].length) : 0;
    return v.toFixed(dec);
  }

  // series: [{points: [[x,y],...], color, dashed, label}]
  // opts: {xLabel, yLabel, xTicks, xReverse, marker:{x,label}, yMin, yMax, tight, dots}
  function line(container, series, opts = {}) {
    const W = 640, H = 300, m = { t: 16, r: 16, b: 46, l: 58 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const all = series.flatMap((s) => s.points).filter((p) => isFinite(p[1]));
    const xMin = Math.min(...all.map((p) => p[0]));
    const xMax = Math.max(...all.map((p) => p[0]));
    let lo = Math.min(...all.map((p) => p[1]));
    let hi = Math.max(...all.map((p) => p[1]));
    if (!opts.tight) { lo = Math.min(0, lo); hi = Math.max(0, hi); }
    if (opts.yMin !== undefined) lo = opts.yMin;
    if (opts.yMax !== undefined) hi = opts.yMax;
    if (hi === lo) { hi += 1; lo -= opts.tight ? 1 : 0; }
    const step = niceStep(hi - lo);
    lo = Math.floor(lo / step + 1e-9) * step;
    hi = Math.ceil(hi / step - 1e-9) * step;

    const sx = (x) => {
      const f = (x - xMin) / (xMax - xMin || 1);
      return m.l + (opts.xReverse ? 1 - f : f) * iw;
    };
    const sy = (y) => m.t + ih - ((y - lo) / (hi - lo)) * ih;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" });

    for (let v = lo; v <= hi + step / 2; v += step) {
      const y = sy(v);
      svg.appendChild(el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: Math.abs(v) < step / 1e6 ? "#BDB6A6" : "#EEE9DE" }));
      const t = el("text", { x: m.l - 8, y: y + 4, "text-anchor": "end" });
      t.textContent = fmt(Math.abs(v) < step / 1e6 ? 0 : v, step);
      svg.appendChild(t);
    }
    (opts.xTicks || [xMin, xMax]).forEach((v) => {
      const t = el("text", { x: sx(v), y: H - m.b + 18, "text-anchor": "middle" });
      t.textContent = v;
      svg.appendChild(t);
    });
    const xl = el("text", { x: m.l + iw / 2, y: H - 6, "text-anchor": "middle" });
    xl.textContent = opts.xLabel || "";
    svg.appendChild(xl);
    const yl = el("text", { x: 14, y: m.t + ih / 2, "text-anchor": "middle", transform: `rotate(-90 14 ${m.t + ih / 2})` });
    yl.textContent = opts.yLabel || "";
    svg.appendChild(yl);

    if (opts.marker) {
      const x = sx(opts.marker.x);
      svg.appendChild(el("line", { x1: x, x2: x, y1: m.t, y2: m.t + ih, stroke: "#BDB6A6", "stroke-dasharray": "4 4" }));
      const t = el("text", { x: x + 6, y: m.t + (series.some((s) => s.label) ? 34 : 12) });
      t.textContent = opts.marker.label;
      svg.appendChild(t);
    }

    series.forEach((s) => {
      const pts = s.points.filter((p) => isFinite(p[1]));
      const d = pts.map((p, i) => `${i ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
      const attrs = { d, fill: "none", stroke: s.color || "#1F4D3A", "stroke-width": s.width || 2.5, "stroke-linejoin": "round" };
      if (s.dashed) attrs["stroke-dasharray"] = "6 5";
      svg.appendChild(el("path", attrs));
      if (s.dots) pts.forEach((p) => svg.appendChild(el("circle", { cx: sx(p[0]), cy: sy(p[1]), r: 3, fill: s.color || "#1F4D3A" })));
    });

    if (series.some((s) => s.label)) {
      let lx = m.l + 10;
      series.filter((s) => s.label).forEach((s) => {
        svg.appendChild(el("line", { x1: lx, x2: lx + 18, y1: m.t + 10, y2: m.t + 10, stroke: s.color, "stroke-width": 2.5, "stroke-dasharray": s.dashed ? "6 5" : "none" }));
        const t = el("text", { x: lx + 24, y: m.t + 14 });
        t.textContent = s.label;
        svg.appendChild(t);
        lx += 34 + s.label.length * 6.2;
      });
    }

    container.innerHTML = "";
    container.appendChild(svg);
  }

  return { line };
})();
