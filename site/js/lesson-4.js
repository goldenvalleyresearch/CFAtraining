// Lesson 4: The Greeks — interactive tools
document.addEventListener("DOMContentLoaded", () => {
  const $ = (id) => document.getElementById(id);
  const num = (id) => parseFloat($(id).value);
  const money = (x, d = 2) => (x < 0 ? "−$" : "$") + Math.abs(x).toFixed(d);
  const signed = (x, d) => (x < 0 ? "−" : "") + Math.abs(x).toFixed(d);

  // ---------- Greeks explorer ----------
  const ids = ["gx-type", "gx-S", "gx-K", "gx-days", "gx-vol", "gx-r", "gx-n", "gx-chart-sel"];
  function explorer() {
    const type = $("gx-type").value;
    const S = num("gx-S"), K = num("gx-K"), days = num("gx-days");
    const sigma = num("gx-vol") / 100, r = num("gx-r") / 100, n = num("gx-n");
    $("gx-days-val").textContent = days + " days";
    $("gx-vol-val").textContent = (sigma * 100).toFixed(0) + "%";
    if ([S, K, r, n].some(isNaN) || S <= 0 || K <= 0) return;
    const T = days / 365;
    const g = OptionsMath.greeks({ S, K, T, sigma, r });
    const isCall = type === "call";
    const price = isCall ? g.call : g.put;
    const delta = isCall ? g.callDelta : g.putDelta;
    const theta = isCall ? g.callTheta : g.putTheta;
    const rho = isCall ? g.callRho : g.putRho;

    $("gx-price").textContent = money(price);
    $("gx-delta").textContent = signed(delta, 2);
    $("gx-gamma").textContent = g.gamma.toFixed(3);
    $("gx-theta").textContent = money(theta, 3);
    $("gx-vega").textContent = money(g.vega);
    $("gx-rho").textContent = money(rho);
    $("gx-shares").textContent = signed(n * delta * 100, 0) + " shares";
    $("gx-thetapct").textContent = price > 0.005 ? ((Math.abs(theta) / price) * 100).toFixed(2) + "%/day" : "–";
    $("gx-prob").textContent = ((isCall ? g.Nd2 : 1 - g.Nd2) * 100).toFixed(0) + "%";

    // chart: chosen Greek vs stock price
    const sel = $("gx-chart-sel").value;
    const pts = [];
    for (let s = K * 0.5; s <= K * 1.5 + 1e-9; s += K / 100) {
      const h = OptionsMath.greeks({ S: s, K, T, sigma, r });
      const v = {
        price: isCall ? h.call : h.put,
        delta: isCall ? h.callDelta : h.putDelta,
        gamma: h.gamma,
        theta: isCall ? h.callTheta : h.putTheta,
        vega: h.vega,
      }[sel];
      pts.push([+s.toFixed(2), v]);
    }
    const labels = { price: "Option price ($)", delta: "Delta", gamma: "Gamma", theta: "Theta ($/day)", vega: "Vega ($ per 1 pt IV)" };
    Charts.line($("gx-chart"), [{ points: pts, color: "#1F4D3A" }], {
      xLabel: "Stock price",
      yLabel: labels[sel],
      xTicks: [K * 0.5, K * 0.75, K, K * 1.25, K * 1.5].map((v) => +v.toFixed(0)),
      marker: { x: S, label: "Current stock price" },
    });
  }
  ids.forEach((id) => $(id).addEventListener("input", explorer));
  explorer();

  // ---------- Delta-gamma estimator ----------
  function estimator() {
    const move = num("dg-move");
    $("dg-move-val").textContent = (move >= 0 ? "+$" : "−$") + Math.abs(move);
    const base = { S: 100, K: 100, T: 0.5, sigma: 0.4, r: 0 };
    const g = OptionsMath.greeks(base);
    const deltaTerm = g.callDelta * move;
    const gammaTerm = 0.5 * g.gamma * move * move;
    const est = deltaTerm + gammaTerm;
    const actual = OptionsMath.blackScholes({ ...base, S: 100 + move }).call - g.call;
    $("dg-dterm").textContent = money(deltaTerm);
    $("dg-gterm").textContent = "+" + money(gammaTerm);
    $("dg-est").textContent = money(est);
    $("dg-actual").textContent = money(actual);
    $("dg-err-d").textContent = money(deltaTerm - actual);
    $("dg-err-dg").textContent = money(est - actual);

    const pts = { actual: [], d: [], dg: [] };
    for (let x = -30; x <= 30; x += 1) {
      pts.actual.push([x, OptionsMath.blackScholes({ ...base, S: 100 + x }).call - g.call]);
      pts.d.push([x, g.callDelta * x]);
      pts.dg.push([x, g.callDelta * x + 0.5 * g.gamma * x * x]);
    }
    Charts.line($("dg-chart"), [
      { points: pts.d, color: "#B5AFA2", dashed: true, label: "Delta only" },
      { points: pts.dg, color: "#9DBBA9", width: 4, label: "Delta + gamma" },
      { points: pts.actual, color: "#1F4D3A", width: 2, label: "Actual (Black-Scholes)" },
    ], {
      xLabel: "Stock move ($)",
      yLabel: "Change in call price ($)",
      xTicks: [-30, -15, 0, 15, 30],
      marker: { x: move, label: "Your move" },
    });
  }
  $("dg-move").addEventListener("input", estimator);
  estimator();
});
