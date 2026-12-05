// Golden Valley Research — options math library
// One source of truth for every calculator on the site.
// Conventions: S = stock price, K = strike, T = years to expiration,
// sigma = volatility (decimal, e.g. 0.40), r = risk-free rate (decimal),
// q = dividend yield (decimal, optional).

const OptionsMath = (() => {
  // Standard normal probability density
  function pdf(x) {
    return Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
  }

  // Standard normal cumulative probability N(x)
  // Abramowitz & Stegun 7.1.26 via erf, accurate to ~1e-7
  function cdf(x) {
    const sign = x < 0 ? -1 : 1;
    const z = Math.abs(x) / Math.SQRT2;
    const t = 1 / (1 + 0.3275911 * z);
    const y =
      1 -
      (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) *
        t *
        Math.exp(-z * z);
    return 0.5 * (1 + sign * y);
  }

  function intrinsic(type, S, K) {
    return type === "call" ? Math.max(0, S - K) : Math.max(0, K - S);
  }

  // Black-Scholes with every intermediate step exposed
  function blackScholes({ S, K, T, sigma, r = 0, q = 0 }) {
    if (T <= 0 || sigma <= 0) {
      return {
        call: Math.max(0, S - K),
        put: Math.max(0, K - S),
        d1: NaN, d2: NaN, Nd1: NaN, Nd2: NaN, pvK: K, sqrtT: 0,
      };
    }
    const sqrtT = Math.sqrt(T);
    const sigSqrtT = sigma * sqrtT;
    const Sadj = S * Math.exp(-q * T);
    const d1 = (Math.log(S / K) + (r - q + (sigma * sigma) / 2) * T) / sigSqrtT;
    const d2 = d1 - sigSqrtT;
    const pvK = K * Math.exp(-r * T);
    const Nd1 = cdf(d1);
    const Nd2 = cdf(d2);
    const call = Sadj * Nd1 - pvK * Nd2;
    const put = pvK * cdf(-d2) - Sadj * cdf(-d1);
    return { call, put, d1, d2, Nd1, Nd2, pvK, sqrtT, sigSqrtT, Sadj };
  }

  // Greeks. Theta per calendar day, vega and rho per 1 percentage point.
  function greeks({ S, K, T, sigma, r = 0, q = 0 }) {
    const b = blackScholes({ S, K, T, sigma, r, q });
    const { d1, d2, sqrtT } = b;
    const eq = Math.exp(-q * T);
    const er = Math.exp(-r * T);
    const nd1 = pdf(d1);
    const gamma = (eq * nd1) / (S * sigma * sqrtT);
    const vega = (S * eq * nd1 * sqrtT) / 100;
    const callTheta =
      (-(S * eq * nd1 * sigma) / (2 * sqrtT) - r * K * er * cdf(d2) + q * S * eq * cdf(d1)) / 365;
    const putTheta =
      (-(S * eq * nd1 * sigma) / (2 * sqrtT) + r * K * er * cdf(-d2) - q * S * eq * cdf(-d1)) / 365;
    return {
      ...b,
      callDelta: eq * cdf(d1),
      putDelta: eq * (cdf(d1) - 1),
      gamma,
      vega,
      callTheta,
      putTheta,
      callRho: (K * T * er * cdf(d2)) / 100,
      putRho: (-K * T * er * cdf(-d2)) / 100,
    };
  }

  // At-the-money shortcut: 0.4 x S x sigma x sqrt(T)
  function atmShortcut(S, sigma, T) {
    return 0.4 * S * sigma * Math.sqrt(T);
  }

  // Put-call parity (European, no dividends, annual compounding as in Lesson 3)
  function parity({ C, P, S, K, r, T }) {
    const pvK = K / Math.pow(1 + r, T);
    const fair = S - pvK;          // what C - P should equal
    const actual = C - P;
    const gap = actual - fair;     // + means call rich, - means put rich
    return { pvK, fair, actual, gap, profitAtExpiry: Math.abs(gap) * Math.pow(1 + r, T) };
  }

  // Cox-Ross-Rubinstein binomial tree. american=true checks early exercise at every node.
  function binomial({ S, K, T, sigma, r = 0, steps = 100, type = "call", american = false }) {
    const dt = T / steps;
    const u = Math.exp(sigma * Math.sqrt(dt));
    const d = 1 / u;
    const disc = Math.exp(-r * dt);
    const p = (Math.exp(r * dt) - d) / (u - d); // risk-neutral up probability
    const vals = new Array(steps + 1);
    for (let i = 0; i <= steps; i++) {
      const ST = S * Math.pow(u, steps - i) * Math.pow(d, i);
      vals[i] = intrinsic(type, ST, K);
    }
    for (let n = steps - 1; n >= 0; n--) {
      for (let i = 0; i <= n; i++) {
        let v = disc * (p * vals[i] + (1 - p) * vals[i + 1]);
        if (american) {
          const ST = S * Math.pow(u, n - i) * Math.pow(d, i);
          v = Math.max(v, intrinsic(type, ST, K));
        }
        vals[i] = v;
      }
    }
    return { price: vals[0], u, d, p };
  }

  return { pdf, cdf, intrinsic, blackScholes, greeks, atmShortcut, parity, binomial };
})();

if (typeof module !== "undefined") module.exports = OptionsMath;
