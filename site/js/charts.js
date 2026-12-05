// Tiny SVG line-chart helper for lesson pages (no external libraries)
const Charts = (() => {
  const NS = "http://www.w3.org/2000/svg";

  function el(name, attrs) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function niceMax(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }

  // series: [{points: [[x,y],...], color}]
  // opts: {xLabel, yLabel, xTicks, xReverse, marker:{x,label}}
  function line(container, series, opts = {}) {
    const W = 640, H = 300, m = { t: 16, r: 16, b: 46, l: 54 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const all = series.flatMap((s) => s.points);
    let xMin = Math.min(...all.map((p) => p[0]));
    let xMax = Math.max(...all.map((p) => p[0]));
    const yMax = niceMax(Math.max(...all.map((p) => p[1])));
    const sx = (x) => {
      const f = (x - xMin) / (xMax - xMin || 1);
      return m.l + (opts.xReverse ? 1 - f : f) * iw;
    };
    const sy = (y) => m.t + ih - (y / yMax) * ih;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" });

    // gridlines + y ticks
    for (let i = 0; i <= 4; i++) {
      const v = (yMax / 4) * i, y = sy(v);
      svg.appendChild(el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: "#EEE9DE" }));
      const t = el("text", { x: m.l - 8, y: y + 4, "text-anchor": "end" });
      t.textContent = v % 1 === 0 ? v.toFixed(0) : v.toFixed(1);
      svg.appendChild(t);
    }
    // x ticks
    (opts.xTicks || [xMin, xMax]).forEach((v) => {
      const t = el("text", { x: sx(v), y: H - m.b + 18, "text-anchor": "middle" });
      t.textContent = v;
      svg.appendChild(t);
    });
    // axes labels
    const xl = el("text", { x: m.l + iw / 2, y: H - 6, "text-anchor": "middle" });
    xl.textContent = opts.xLabel || "";
    svg.appendChild(xl);
    const yl = el("text", { x: 14, y: m.t + ih / 2, "text-anchor": "middle", transform: `rotate(-90 14 ${m.t + ih / 2})` });
    yl.textContent = opts.yLabel || "";
    svg.appendChild(yl);
    // baseline
    svg.appendChild(el("line", { x1: m.l, x2: W - m.r, y1: sy(0), y2: sy(0), stroke: "#BDB6A6" }));

    // marker
    if (opts.marker) {
      const x = sx(opts.marker.x);
      svg.appendChild(el("line", { x1: x, x2: x, y1: m.t, y2: m.t + ih, stroke: "#BDB6A6", "stroke-dasharray": "4 4" }));
      const t = el("text", { x: x + 6, y: m.t + 12 });
      t.textContent = opts.marker.label;
      svg.appendChild(t);
    }

    // series
    series.forEach((s) => {
      const d = s.points.map((p, i) => `${i ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
      svg.appendChild(el("path", { d, fill: "none", stroke: s.color || "#1F4D3A", "stroke-width": 2.5, "stroke-linejoin": "round" }));
    });

    container.innerHTML = "";
    container.appendChild(svg);
  }

  return { line };
})();
