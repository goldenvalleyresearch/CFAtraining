// Lesson 3: Pricing Intuition — interactive tools
// Depends on options-math.js and charts.js

document.addEventListener("DOMContentLoaded", () => {
  const $ = (id) => document.getElementById(id);
  const num = (id) => parseFloat($(id).value);
  const money = (x) => (x < 0 ? "−$" : "$") + Math.abs(x).toFixed(2);

  // ---------- 1. Intrinsic / extrinsic splitter ----------
  function updateSplitter() {
    const type = $("sp-type").value;
    const S = num("sp-S"), K = num("sp-K"), price = num("sp-price");
    if ([S, K, price].some(isNaN)) return;
    const intr = OptionsMath.intrinsic(type, S, K);
    const extr = price - intr;
    $("sp-intr").textContent = money(intr);
    $("sp-extr").textContent = money(Math.max(0, extr));
    $("sp-pct").textContent = price > 0 ? ((Math.max(0, extr) / price) * 100).toFixed(0) + "%" : "–";
    const total = Math.max(price, intr);
    $("sp-bar-intr").style.width = total > 0 ? (intr / total) * 100 + "%" : "0";
    $("sp-bar-extr").style.width = total > 0 ? (Math.max(0, extr) / total) * 100 + "%" : "0";

    const msg = $("sp-msg");
    if (extr < -0.005) {
      msg.className = "verdict warn";
      msg.textContent = `This price is below intrinsic value. Anyone could buy the option, exercise it, and lock in ${money(-extr)} per share risk-free. Arbitrage traders would close that gap almost instantly.`;
    } else if (intr === 0) {
      msg.className = "verdict";
      msg.textContent = "This option is out of the money, so the entire price is extrinsic value: you are paying only for the chance it ends up worth something.";
    } else {
      msg.className = "verdict";
      msg.textContent = `Exercising captures only the ${money(intr)} of intrinsic value. Selling the option captures the full ${money(price)}, which is why holders almost always sell instead of exercising early.`;
    }
  }
  ["sp-type", "sp-S", "sp-K", "sp-price"].forEach((id) => $(id).addEventListener("input", updateSplitter));
  updateSplitter();

  // ---------- 2. Volatility coin flip ----------
  function updateCoin() {
    const swing = num("cf-swing");
    $("cf-swing-val").textContent = "$" + swing;
    const up = 100 + swing, down = 100 - swing;
    const callUp = Math.max(0, up - 100), callDown = 0;
    const putUp = 0, putDown = Math.max(0, 100 - down);
    $("cf-ends").textContent = `$${down} or $${up}`;
    $("cf-stockavg").textContent = "$100.00";
    $("cf-call").textContent = money((callUp + callDown) / 2);
    $("cf-put").textContent = money((putUp + putDown) / 2);
  }
  $("cf-swing").addEventListener("input", updateCoin);
  updateCoin();

  // ---------- 3. Time value across strikes ----------
  function updateStrikes() {
    const sigma = num("tv-vol") / 100;
    const days = num("tv-days");
    $("tv-vol-val").textContent = (sigma * 100).toFixed(0) + "%";
    $("tv-days-val").textContent = days + " days";
    const T = days / 365, S = 100;
    const pts = [];
    for (let K = 60; K <= 140; K += 1) {
      const c = OptionsMath.blackScholes({ S, K, T, sigma, r: 0 }).call;
      pts.push([K, c - Math.max(0, S - K)]);
    }
    Charts.line($("tv-chart"), [{ points: pts, color: "#1F4D3A" }], {
      xLabel: "Strike price ($100 stock)",
      yLabel: "Extrinsic value ($)",
      xTicks: [60, 80, 100, 120, 140],
      marker: { x: 100, label: "At the money" },
    });
  }
  ["tv-vol", "tv-days"].forEach((id) => $(id).addEventListener("input", updateStrikes));
  updateStrikes();

  // ---------- 4. Time-decay curve ----------
  function updateDecay() {
    const S = num("td-S");
    const sigma = num("td-vol") / 100;
    $("td-vol-val").textContent = (sigma * 100).toFixed(0) + "%";
    if (isNaN(S) || S <= 0) return;
    const pts = [];
    for (let d = 365; d >= 0; d -= 3) pts.push([d, OptionsMath.atmShortcut(S, sigma, d / 365)]);
    Charts.line($("td-chart"), [{ points: pts, color: "#1F4D3A" }], {
      xLabel: "Days to expiration",
      yLabel: "ATM option price ($)",
      xReverse: true,
      xTicks: [365, 270, 180, 90, 0],
    });
    const p = (d) => OptionsMath.atmShortcut(S, sigma, d / 365);
    $("td-180").textContent = money(p(180));
    $("td-90").textContent = money(p(90));
    $("td-30").textContent = money(p(30));
    const early = (p(180) - p(90)) / 90;
    const late = p(30) / 30;
    $("td-early").textContent = money(early) + "/day";
    $("td-late").textContent = money(late) + "/day";
    $("td-ratio").textContent = (late / early).toFixed(1) + "×";
  }
  ["td-S", "td-vol"].forEach((id) => $(id).addEventListener("input", updateDecay));
  updateDecay();

  // ---------- 5. Put-call parity checker ----------
  function updateParity() {
    const C = num("pc-C"), P = num("pc-P"), S = num("pc-S"), K = num("pc-K");
    const r = num("pc-r") / 100, T = num("pc-T");
    if ([C, P, S, K, r, T].some(isNaN)) return;
    const res = OptionsMath.parity({ C, P, S, K, r, T });
    $("pc-pvk").textContent = money(res.pvK);
    $("pc-fair").textContent = money(res.fair);
    $("pc-actual").textContent = money(res.actual);
    const msg = $("pc-msg");
    if (Math.abs(res.gap) < 0.05) {
      msg.className = "verdict";
      msg.textContent = "Parity holds (within 5 cents). The call and put are priced consistently with each other.";
    } else if (res.gap > 0) {
      msg.className = "verdict warn";
      msg.textContent = `C − P is ${money(res.gap)} too high: the call is rich relative to the put. Conversion: sell the call, buy the put, buy the stock (borrowing the net cost). Locked-in profit at expiration ≈ ${money(res.profitAtExpiry)} per share, wherever the stock ends.`;
    } else {
      msg.className = "verdict warn";
      msg.textContent = `C − P is ${money(-res.gap)} too low: the put is rich relative to the call. Reversal: buy the call, sell the put, short the stock (investing the proceeds). Locked-in profit at expiration ≈ ${money(res.profitAtExpiry)} per share, wherever the stock ends.`;
    }
  }
  ["pc-C", "pc-P", "pc-S", "pc-K", "pc-r", "pc-T"].forEach((id) => $(id).addEventListener("input", updateParity));
  updateParity();
});
