// Lesson 6: Black-Scholes — interactive tools
document.addEventListener("DOMContentLoaded", () => {
  const $ = (id) => document.getElementById(id);
  const num = (id) => parseFloat($(id).value);
  const money = (x) => (x < 0 ? "−$" : "$") + Math.abs(x).toFixed(2);
  const f = (x, d = 4) => (x < 0 ? "−" : "") + Math.abs(x).toFixed(d);

  // ---------- Show-your-work Black-Scholes ----------
  function bs() {
    const S = num("bs-S"), K = num("bs-K"), T = num("bs-T");
    const sigma = num("bs-vol") / 100, r = num("bs-r") / 100, q = num("bs-q") / 100;
    const out = $("bs-steps");
    if ([S, K, T, sigma, r, q].some(isNaN) || S <= 0 || K <= 0 || T <= 0 || sigma <= 0) {
      out.innerHTML = "<p>Enter positive values for S, K, T and σ.</p>";
      return;
    }
    const b = OptionsMath.blackScholes({ S, K, T, sigma, r, q });
    const lnSK = Math.log(S / K);
    const drift = (r - q + (sigma * sigma) / 2) * T;
    const Nm1 = OptionsMath.cdf(-b.d1), Nm2 = OptionsMath.cdf(-b.d2);
    const parityL = b.call - b.put;
    const parityR = S * Math.exp(-q * T) - b.pvK;
    const qNote = q > 0 ? ` (with dividends, S is replaced by S × e^(−qT) = ${money(b.Sadj)})` : "";

    const steps = [
      ["ln(S/K)", `ln(${S} / ${K}) = <strong>${f(lnSK)}</strong>`],
      ["(r − q + σ²/2) × T", `(${f(r, 3)} − ${f(q, 3)} + ${f(sigma * sigma / 2, 3)}) × ${T} = <strong>${f(drift)}</strong>`],
      ["σ√T", `${f(sigma, 2)} × √${T} = ${f(sigma, 2)} × ${f(b.sqrtT)} = <strong>${f(b.sigSqrtT)}</strong>`],
      ["d₁", `(${f(lnSK)} + ${f(drift)}) ÷ ${f(b.sigSqrtT)} = <strong>${f(b.d1)}</strong>`],
      ["d₂", `d₁ − σ√T = ${f(b.d1)} − ${f(b.sigSqrtT)} = <strong>${f(b.d2)}</strong>`],
      ["N(d₁), N(d₂)", `N(${f(b.d1)}) = <strong>${f(b.Nd1)}</strong> &nbsp;·&nbsp; N(${f(b.d2)}) = <strong>${f(b.Nd2)}</strong>`],
      ["PV of strike", `${K} × e^(−${f(r, 3)} × ${T}) = <strong>${money(b.pvK)}</strong>`],
      ["Call", `${money(b.Sadj)} × ${f(b.Nd1)} − ${money(b.pvK)} × ${f(b.Nd2)} = <strong>${money(b.call)}</strong>${qNote}`],
      ["Put", `${money(b.pvK)} × N(${f(-b.d2)}) − ${money(b.Sadj)} × N(${f(-b.d1)}) = ${money(b.pvK)} × ${f(Nm2)} − ${money(b.Sadj)} × ${f(Nm1)} = <strong>${money(b.put)}</strong>`],
      ["Parity check", `C − P = ${money(parityL)} &nbsp;and&nbsp; S${q > 0 ? "e^(−qT)" : ""} − PV(K) = ${money(parityR)} ${Math.abs(parityL - parityR) < 0.005 ? "✓" : ""}`],
    ];
    out.innerHTML = "<table class='data'>" + steps.map(([a, b], i) => `<tr><td style="white-space:nowrap"><strong>${i + 1}.</strong> ${a}</td><td>${b}</td></tr>`).join("") + "</table>";

    $("bs-call").textContent = money(b.call);
    $("bs-put").textContent = money(b.put);
    $("bs-delta").textContent = (Math.exp(-q * T) * b.Nd1).toFixed(2);
    $("bs-prob").textContent = (b.Nd2 * 100).toFixed(1) + "%";
    $("bs-gap").textContent = ((Math.exp(-q * T) * b.Nd1 - b.Nd2) * 100).toFixed(1) + " pts";
  }
  ["bs-S", "bs-K", "bs-T", "bs-vol", "bs-r", "bs-q"].forEach((id) => $(id).addEventListener("input", bs));
  bs();

  // ---------- One-step binomial replication ----------
  function oneStep() {
    const S = num("b1-S"), up = num("b1-up"), dn = num("b1-dn"), K = num("b1-K");
    const msg = $("b1-msg");
    if ([S, up, dn, K].some(isNaN)) return;
    if (!(up > S && S > dn)) {
      msg.className = "verdict warn";
      msg.textContent = "The up price must be above today's price and the down price below it.";
      return;
    }
    const cu = Math.max(0, up - K), cd = Math.max(0, dn - K);
    const shares = (cu - cd) / (up - dn);
    const borrow = shares * dn - cd; // same at both nodes
    const value = shares * S - borrow;
    $("b1-cu").textContent = money(cu);
    $("b1-cd").textContent = money(cd);
    $("b1-shares").textContent = shares.toFixed(3);
    $("b1-borrow").textContent = money(borrow);
    $("b1-value").textContent = money(value);
    msg.className = "verdict";
    msg.textContent = `Buy ${shares.toFixed(3)} shares (${money(shares * S)}) and borrow ${money(borrow)}. In the up state that portfolio is worth ${money(shares * up - borrow)}; in the down state ${money(shares * dn - borrow)}: exactly the call's payoff both times. So the call must cost ${money(value)} today. No probability of up or down was needed.`;
  }
  ["b1-S", "b1-up", "b1-dn", "b1-K"].forEach((id) => $(id).addEventListener("input", oneStep));
  oneStep();

  // ---------- Multi-step convergence ----------
  function converge() {
    const n = num("bn-steps");
    $("bn-steps-val").textContent = n + (n === 1 ? " step" : " steps");
    const base = { S: 100, K: 100, T: 0.5, sigma: 0.4, r: 0.04 };
    const bsv = OptionsMath.blackScholes(base);
    const tree = OptionsMath.binomial({ ...base, steps: n, type: "call" });
    const eput = OptionsMath.binomial({ ...base, steps: n, type: "put" });
    const aput = OptionsMath.binomial({ ...base, steps: n, type: "put", american: true });
    $("bn-tree").textContent = money(tree.price);
    $("bn-bs").textContent = money(bsv.call);
    $("bn-err").textContent = money(tree.price - bsv.call);
    $("bn-eput").textContent = money(eput.price);
    $("bn-aput").textContent = money(aput.price);
    $("bn-prem").textContent = money(aput.price - eput.price);

    const pts = [];
    for (let k = 1; k <= Math.max(n, 2); k++) pts.push([k, OptionsMath.binomial({ ...base, steps: k }).price]);
    Charts.line($("bn-chart"), [
      { points: pts.map((p) => [p[0], bsv.call]), color: "#B5AFA2", dashed: true, label: "Black-Scholes" },
      { points: pts, color: "#1F4D3A", width: 2, dots: n <= 40, label: "Binomial tree" },
    ], {
      xLabel: "Number of steps",
      yLabel: "Call price ($)",
      tight: true,
      xTicks: [1, Math.round(n / 4) || 1, Math.round(n / 2) || 1, Math.round((3 * n) / 4) || 1, Math.max(n, 2)].filter((v, i, a) => a.indexOf(v) === i),
    });
  }
  $("bn-steps").addEventListener("input", converge);
  converge();
});
