// Lesson 5: Volatility — interactive tools
document.addEventListener("DOMContentLoaded", () => {
  const $ = (id) => document.getElementById(id);
  const num = (id) => parseFloat($(id).value);
  const money = (x) => (x < 0 ? "−$" : "$") + Math.abs(x).toFixed(2);
  const pct = (x, d = 1) => (x * 100).toFixed(d) + "%";

  // ---------- Historical volatility & rule of 16 ----------
  function hv() {
    const daily = num("hv-daily") / 100;
    if (!isNaN(daily)) $("hv-annual").textContent = pct(daily * Math.sqrt(252));
    const annual = num("hv-ann") / 100;
    if (!isNaN(annual)) {
      $("hv-dailymove").textContent = pct(annual / 16, 2);
      $("hv-exact").textContent = pct(annual / Math.sqrt(252), 2);
    }
  }
  ["hv-daily", "hv-ann"].forEach((id) => $(id).addEventListener("input", hv));
  hv();

  // ---------- Expected move ----------
  function em() {
    const S = num("em-S"), iv = num("em-iv") / 100, days = num("em-days");
    if ([S, iv, days].some(isNaN) || S <= 0) return;
    const move = S * iv * Math.sqrt(days / 365);
    $("em-move").textContent = "±" + money(move);
    $("em-pct").textContent = "±" + pct(move / S);
    $("em-range").textContent = `${money(S - move)} to ${money(S + move)}`;
    $("em-range2").textContent = `${money(S - 2 * move)} to ${money(S + 2 * move)}`;
    const b = OptionsMath.blackScholes({ S, K: S, T: days / 365, sigma: iv, r: 0 });
    $("em-straddle").textContent = money(b.call + b.put);
  }
  ["em-S", "em-iv", "em-days"].forEach((id) => $(id).addEventListener("input", em));
  em();

  // ---------- IV rank ----------
  function ivr() {
    const cur = num("ir-cur"), lo = num("ir-lo"), hi = num("ir-hi");
    if ([cur, lo, hi].some(isNaN)) return;
    const msg = $("ir-msg");
    if (hi <= lo) {
      $("ir-rank").textContent = "–";
      msg.className = "verdict warn";
      msg.textContent = "The 52-week high must be above the 52-week low.";
      return;
    }
    const rank = ((cur - lo) / (hi - lo)) * 100;
    $("ir-rank").textContent = rank.toFixed(0);
    $("ir-fill").style.width = Math.max(0, Math.min(100, rank)) + "%";
    if (rank < 30) {
      msg.className = "verdict";
      msg.textContent = "Near the low end of its own range: options are relatively cheap for this stock. Buying calls or puts means paying less for volatility.";
    } else if (rank > 55) {
      msg.className = "verdict warn";
      msg.textContent = "High in its own range: you'd be paying for elevated IV that tends to fall back, so long options carry vega risk. This is where spreads (Lesson 7) start to make sense.";
    } else {
      msg.className = "verdict";
      msg.textContent = "Middle of its range: neither especially cheap nor expensive. Check IV against historical volatility and upcoming events.";
    }
  }
  ["ir-cur", "ir-lo", "ir-hi"].forEach((id) => $(id).addEventListener("input", ivr));
  ivr();

  // ---------- IV crush simulator ----------
  function crush() {
    const S = num("cr-S"), K = num("cr-K"), days = num("cr-days");
    const ivPre = num("cr-pre") / 100, ivPost = num("cr-post") / 100;
    const mv = num("cr-move") / 100;
    $("cr-move-val").textContent = (mv >= 0 ? "+" : "−") + Math.abs(mv * 100).toFixed(0) + "%";
    if ([S, K, days, ivPre, ivPost].some(isNaN) || days < 2) return;
    const pre = OptionsMath.blackScholes({ S, K, T: days / 365, sigma: ivPre, r: 0 });
    const after = (s) => OptionsMath.blackScholes({ S: s, K, T: (days - 1) / 365, sigma: ivPost, r: 0 }).call;
    const post = after(S * (1 + mv));
    $("cr-cost").textContent = money(pre.call);
    $("cr-impl").textContent = "±" + pct((pre.call + pre.put) / S, 1);
    $("cr-value").textContent = money(post);
    const pl = post / pre.call - 1;
    $("cr-pl").textContent = (pl >= 0 ? "+" : "−") + Math.abs(pl * 100).toFixed(0) + "%";
    $("cr-pl").style.color = pl >= 0 ? "#1F4D3A" : "#A15C1F";

    // breakeven stock move (bisection on upside)
    let lo = 0, hi = 3;
    if (after(S * (1 + hi)) < pre.call) { $("cr-be").textContent = "> +300%"; }
    else {
      for (let i = 0; i < 60; i++) { const m = (lo + hi) / 2; after(S * (1 + m)) < pre.call ? (lo = m) : (hi = m); }
      $("cr-be").textContent = "+" + pct(hi, 1);
    }

    // table of outcomes
    const rows = [-10, -5, 0, 5, 7, 10, 15, 20].map((m) => {
      const v = after(S * (1 + m / 100));
      const p = v / pre.call - 1;
      return `<tr><td>${m >= 0 ? "+" : "−"}${Math.abs(m)}% ($${(S * (1 + m / 100)).toFixed(2)})</td><td>${money(v)}</td><td style="color:${p >= 0 ? "#1F4D3A" : "#A15C1F"}">${p >= 0 ? "+" : "−"}${Math.abs(p * 100).toFixed(0)}%</td></tr>`;
    });
    $("cr-table").innerHTML = "<tr><th>Stock after earnings</th><th>Call value</th><th>P&amp;L</th></tr>" + rows.join("");
  }
  ["cr-S", "cr-K", "cr-days", "cr-pre", "cr-post", "cr-move"].forEach((id) => $(id).addEventListener("input", crush));
  crush();
});
