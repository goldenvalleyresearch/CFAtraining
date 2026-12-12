-- =====================================================================
-- GVR SHORT-SIDE STRATEGY  -  DATABASE  (v1, PostgreSQL)
-- Jake + Rohee  -  December 2026
--
-- How to read this file:
--   PART 1  Tables         where the raw and cleaned data lives
--   PART 2  Concept map    which SEC XBRL tags feed each line item
--   PART 3  Metrics view   every financial ratio, calculated in SQL
--   (The daily scan query lives in its own file, added in a later step.)
--
-- Safe to run again and again (python setup_db.py): it only creates
-- what's missing and never deletes data.
--
-- Rule that runs through everything: a number only "exists" on the day
-- it was FILED with the SEC, not the day the quarter ended. That is what
-- keeps the backtest honest (no look-ahead bias).
-- =====================================================================


-- =====================================================================
-- PART 1: TABLES
-- =====================================================================

-- One row per company. CIK (the SEC's company ID) is the permanent key,
-- because tickers change and get reused after a company dies.
CREATE TABLE IF NOT EXISTS companies (
    cik             CHAR(10) PRIMARY KEY,          -- 10 digits, leading zeros
    name            TEXT NOT NULL,
    sic_code        TEXT,                          -- SEC industry code
    sector          TEXT,
    is_financial    BOOLEAN NOT NULL DEFAULT FALSE,-- banks/insurers/REITs: excluded in v1
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    delisted_date   DATE,                          -- keep dead companies! (survivorship bias)
    sic_description TEXT,
    facts_pulled_at TIMESTAMP,                     -- last time we downloaded its XBRL facts
    facts_through   DATE                           -- newest 10-Q/10-K filing date at that time
);

-- Every 10-Q, 10-K and 8-K the company filed (from the SEC submissions API).
-- 8-Ks with item 2.02 = earnings releases, used for Trigger 2 later.
CREATE TABLE IF NOT EXISTS filings (
    accession_no    TEXT PRIMARY KEY,
    cik             CHAR(10) NOT NULL REFERENCES companies(cik),
    form            TEXT NOT NULL,
    filing_date     DATE NOT NULL,
    report_date     DATE,                          -- period the filing covers
    items           TEXT                           -- 8-K item numbers, e.g. '2.02,9.01'
);
CREATE INDEX IF NOT EXISTS idx_filings_cik ON filings (cik, form, filing_date);

-- Which ticker belonged to which company, and when.
CREATE TABLE IF NOT EXISTS ticker_map (
    ticker          TEXT NOT NULL,
    cik             CHAR(10) NOT NULL REFERENCES companies(cik),
    start_date      DATE NOT NULL,
    end_date        DATE,                          -- NULL = still in use
    PRIMARY KEY (ticker, start_date)
);

-- RAW layer: every XBRL fact exactly as the SEC API returns it.
-- We never edit this table; we only add to it.
CREATE TABLE IF NOT EXISTS xbrl_facts (
    fact_id         BIGSERIAL PRIMARY KEY,
    cik             CHAR(10) NOT NULL REFERENCES companies(cik),
    taxonomy        TEXT NOT NULL,                 -- 'us-gaap' or 'dei'
    concept         TEXT NOT NULL,                 -- e.g. 'NetIncomeLoss'
    unit            TEXT NOT NULL,                 -- 'USD', 'shares', 'USD/shares'
    period_start    DATE,                          -- NULL for balance-sheet (instant) facts
    period_end      DATE NOT NULL,
    value           NUMERIC NOT NULL,
    fiscal_year     INT,
    fiscal_period   TEXT,                          -- 'Q1','Q2','Q3','FY'
    form            TEXT NOT NULL,                 -- '10-Q','10-K', amendments
    filed_date      DATE NOT NULL,                 -- the date the market could see it
    accession_no    TEXT NOT NULL                  -- unique ID of the filing
);
CREATE INDEX IF NOT EXISTS idx_facts_lookup ON xbrl_facts (cik, concept, period_end, filed_date);

-- CLEAN layer: one row per company per fiscal quarter, single-quarter
-- values only (Python builds this from xbrl_facts - see walkthrough Step 2).
-- Values are AS FIRST REPORTED, so later restatements don't leak backward.
CREATE TABLE IF NOT EXISTS fundamentals_quarterly (
    cik                  CHAR(10) NOT NULL REFERENCES companies(cik),
    period_end           DATE NOT NULL,
    filed_date           DATE NOT NULL,            -- first filing that reported this quarter
    form                 TEXT NOT NULL,
    -- income statement (single quarter, flows)
    revenue              NUMERIC,
    cost_of_revenue      NUMERIC,
    gross_profit         NUMERIC,
    operating_income     NUMERIC,                  -- proxy for EBIT
    interest_expense     NUMERIC,
    net_income           NUMERIC,
    eps_diluted          NUMERIC,
    diluted_shares       NUMERIC,                  -- weighted average for the quarter
    -- cash flow statement (single quarter, derived from year-to-date)
    cfo                  NUMERIC,                  -- cash from operations
    capex                NUMERIC,                  -- positive number = cash spent
    -- balance sheet (point in time, at period_end)
    cash                 NUMERIC,
    receivables          NUMERIC,
    inventory            NUMERIC,
    current_assets       NUMERIC,
    total_assets         NUMERIC,
    current_liabilities  NUMERIC,
    total_liabilities    NUMERIC,
    long_term_debt       NUMERIC,
    retained_earnings    NUMERIC,
    stockholders_equity  NUMERIC,
    shares_outstanding   NUMERIC,                  -- cover-page count, for market cap
    -- bookkeeping
    q4_derived           BOOLEAN NOT NULL DEFAULT FALSE, -- TRUE if Q4 = annual minus 9 months
    PRIMARY KEY (cik, period_end)
);

-- Daily prices from Massive (split-adjusted).
CREATE TABLE IF NOT EXISTS prices_daily (
    ticker          TEXT NOT NULL,
    trade_date      DATE NOT NULL,
    open            NUMERIC,
    high            NUMERIC,
    low             NUMERIC,
    close           NUMERIC NOT NULL,
    volume          BIGINT,
    PRIMARY KEY (ticker, trade_date)
);

-- Technical indicators, calculated by our own Python from prices_daily
-- (so the backtest and live scan use the exact same math).
CREATE TABLE IF NOT EXISTS technicals_daily (
    ticker              TEXT NOT NULL,
    trade_date          DATE NOT NULL,
    sma_50              NUMERIC,
    sma_200             NUMERIC,
    rsi_14              NUMERIC,                   -- Wilder's RSI, 0-100
    high_252            NUMERIC,                   -- 52-week high (252 trading days)
    ret_126d            NUMERIC,                   -- 6-month price return
    avg_dollar_vol_20   NUMERIC,                   -- liquidity filter
    PRIMARY KEY (ticker, trade_date)
);

-- Earnings releases (SEC 8-K, Item 2.02) and how the stock reacted.
CREATE TABLE IF NOT EXISTS earnings_events (
    cik                 CHAR(10) NOT NULL REFERENCES companies(cik),
    ticker              TEXT NOT NULL,
    event_date          DATE NOT NULL,             -- 8-K filing date
    accession_no        TEXT,
    reaction_1d         NUMERIC,                   -- stock return, day before -> day after
    abnormal_1d         NUMERIC,                   -- reaction minus small-cap index (IWM)
    PRIMARY KEY (cik, event_date)
);

-- Every time the scan fires, it writes a row here. Never deleted.
CREATE TABLE IF NOT EXISTS signals (
    signal_id           BIGSERIAL PRIMARY KEY,
    ticker              TEXT NOT NULL,
    cik                 CHAR(10) NOT NULL REFERENCES companies(cik),
    signal_date         DATE NOT NULL,
    trigger_type        TEXT NOT NULL CHECK (trigger_type IN
                            ('trend_break','post_earnings','double_top')),
    deterioration_score NUMERIC NOT NULL,          -- 0-100, higher = worse fundamentals
    expectations_flag   BOOLEAN NOT NULL,          -- TRUE = market not pricing it in yet
    details             JSONB,                     -- the numbers behind the signal
    UNIQUE (ticker, signal_date, trigger_type)
);

-- Paper-trading journal: the honest scorecard.
CREATE TABLE IF NOT EXISTS paper_trades (
    trade_id            BIGSERIAL PRIMARY KEY,
    signal_id           BIGINT REFERENCES signals(signal_id),
    ticker              TEXT NOT NULL,
    instrument          TEXT NOT NULL CHECK (instrument IN
                            ('short_stock','long_put','put_spread')),
    thesis              TEXT NOT NULL,             -- written BEFORE entry
    entry_date          DATE NOT NULL,
    entry_price         NUMERIC NOT NULL,          -- puts: the ASK, not the mid
    quantity            NUMERIC NOT NULL,          -- shares or contracts
    strike              NUMERIC,
    short_strike        NUMERIC,                   -- put spreads only
    expiration          DATE,
    max_risk            NUMERIC NOT NULL,          -- dollars you can lose
    stop_rule           TEXT NOT NULL,
    exit_date           DATE,
    exit_price          NUMERIC,                   -- puts: the BID, not the mid
    exit_reason         TEXT,
    pnl                 NUMERIC,
    benchmark_return    NUMERIC                    -- IWM over the same dates
);


-- =====================================================================
-- PART 2: CONCEPT MAP
-- Companies use different XBRL tags for the same line item. Python tries
-- them in priority order (1 first) and uses the first one the company has.
-- =====================================================================

CREATE TABLE IF NOT EXISTS concept_map (
    line_item   TEXT NOT NULL,
    taxonomy    TEXT NOT NULL,
    concept     TEXT NOT NULL,
    priority    INT  NOT NULL,
    PRIMARY KEY (line_item, concept)
);

INSERT INTO concept_map (line_item, taxonomy, concept, priority) VALUES
 ('revenue','us-gaap','RevenueFromContractWithCustomerExcludingAssessedTax',1),
 ('revenue','us-gaap','Revenues',2),
 ('revenue','us-gaap','SalesRevenueNet',3),
 ('revenue','us-gaap','RevenueFromContractWithCustomerIncludingAssessedTax',4),
 ('cost_of_revenue','us-gaap','CostOfRevenue',1),
 ('cost_of_revenue','us-gaap','CostOfGoodsAndServicesSold',2),
 ('cost_of_revenue','us-gaap','CostOfGoodsSold',3),
 ('gross_profit','us-gaap','GrossProfit',1),
 ('operating_income','us-gaap','OperatingIncomeLoss',1),
 ('interest_expense','us-gaap','InterestExpense',1),
 ('interest_expense','us-gaap','InterestExpenseNonoperating',2),
 ('net_income','us-gaap','NetIncomeLoss',1),
 ('net_income','us-gaap','ProfitLoss',2),
 ('eps_diluted','us-gaap','EarningsPerShareDiluted',1),
 ('diluted_shares','us-gaap','WeightedAverageNumberOfDilutedSharesOutstanding',1),
 ('cfo','us-gaap','NetCashProvidedByUsedInOperatingActivities',1),
 ('cfo','us-gaap','NetCashProvidedByUsedInOperatingActivitiesContinuingOperations',2),
 ('capex','us-gaap','PaymentsToAcquirePropertyPlantAndEquipment',1),
 ('cash','us-gaap','CashAndCashEquivalentsAtCarryingValue',1),
 ('cash','us-gaap','CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents',2),
 ('receivables','us-gaap','AccountsReceivableNetCurrent',1),
 ('inventory','us-gaap','InventoryNet',1),
 ('current_assets','us-gaap','AssetsCurrent',1),
 ('total_assets','us-gaap','Assets',1),
 ('current_liabilities','us-gaap','LiabilitiesCurrent',1),
 ('total_liabilities','us-gaap','Liabilities',1),
 ('long_term_debt','us-gaap','LongTermDebtNoncurrent',1),
 ('long_term_debt','us-gaap','LongTermDebt',2),
 ('retained_earnings','us-gaap','RetainedEarningsAccumulatedDeficit',1),
 ('stockholders_equity','us-gaap','StockholdersEquity',1),
 ('shares_outstanding','dei','EntityCommonStockSharesOutstanding',1)
ON CONFLICT (line_item, concept) DO NOTHING;


-- =====================================================================
-- PART 3: METRICS VIEW
-- Every ratio from the walkthrough, calculated with window functions.
--   LAG(x, 4)  = the same quarter one year ago  (year-over-year)
--   LAG(x, 1)  = last quarter
--   SUM over the last 4 rows = trailing twelve months (TTM)
-- The *_valid flags make sure "4 rows back" really is ~1 year back,
-- so a missing quarter can't silently produce a garbage comparison.
-- =====================================================================

CREATE OR REPLACE VIEW v_quarterly_metrics AS
WITH base AS (
    SELECT
        f.*,
        COALESCE(f.gross_profit, f.revenue - f.cost_of_revenue)             AS gp,
        COALESCE(f.total_liabilities, f.total_assets - f.stockholders_equity) AS liab,
        f.cfo - COALESCE(f.capex, 0)                                        AS fcf
    FROM fundamentals_quarterly f
),
lagged AS (
    SELECT
        b.*,
        -- same quarter last year
        LAG(b.period_end, 4)     OVER p AS pe_4q,
        LAG(b.revenue, 4)        OVER p AS revenue_4q,
        LAG(b.receivables, 4)    OVER p AS receivables_4q,
        LAG(b.inventory, 4)      OVER p AS inventory_4q,
        LAG(b.total_assets, 4)   OVER p AS assets_4q,
        LAG(b.diluted_shares, 4) OVER p AS shares_4q,
        LAG(b.current_assets, 4) OVER p AS cur_assets_4q,
        LAG(b.current_liabilities, 4) OVER p AS cur_liab_4q,
        LAG(b.long_term_debt, 4) OVER p AS ltd_4q,
        -- trailing twelve months
        SUM(b.revenue)          OVER t AS rev_ttm,
        SUM(b.net_income)       OVER t AS ni_ttm,
        SUM(b.cfo)              OVER t AS cfo_ttm,
        SUM(b.operating_income) OVER t AS ebit_ttm,
        SUM(b.interest_expense) OVER t AS int_ttm,
        SUM(b.gp)               OVER t AS gp_ttm,
        COUNT(*)                OVER t AS q_in_ttm,
        MIN(b.period_end)       OVER t AS ttm_first_pe,
        -- last two quarters of free cash flow, for burn rate
        AVG(b.fcf) OVER (PARTITION BY b.cik ORDER BY b.period_end
                         ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) AS fcf_avg_2q
    FROM base b
    WINDOW p AS (PARTITION BY b.cik ORDER BY b.period_end),
           t AS (PARTITION BY b.cik ORDER BY b.period_end
                 ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)
),
ratios AS (
    SELECT
        l.cik, l.period_end, l.filed_date,
        -- data-quality guards
        (l.pe_4q BETWEEN l.period_end - 380 AND l.period_end - 350) AS yoy_valid,
        (l.q_in_ttm = 4 AND l.ttm_first_pe >= l.period_end - 300)  AS ttm_valid,

        -- 1. GROWTH
        l.revenue / NULLIF(l.revenue_4q, 0) - 1                     AS rev_growth_yoy,

        -- 2. MARGINS
        l.gp / NULLIF(l.revenue, 0)                                 AS gross_margin,
        l.operating_income / NULLIF(l.revenue, 0)                   AS op_margin,
        l.net_income / NULLIF(l.revenue, 0)                         AS net_margin,

        -- 3. EARNINGS QUALITY
        --    accruals ratio: profits the cash flow statement can't confirm
        (l.ni_ttm - l.cfo_ttm)
            / NULLIF((l.total_assets + l.assets_4q) / 2, 0)         AS accruals_ratio,
        --    days sales outstanding: how long customers take to pay
        l.receivables / NULLIF(l.revenue, 0) * 91.25                AS dso,
        l.receivables_4q / NULLIF(l.revenue_4q, 0) * 91.25          AS dso_4q,
        --    inventory growing faster than sales = unsold goods piling up
        (l.inventory / NULLIF(l.inventory_4q, 0) - 1)
          - (l.revenue / NULLIF(l.revenue_4q, 0) - 1)               AS inv_minus_sales_growth,

        -- 4. CASH RUNWAY  (999 = not burning cash)
        CASE WHEN l.fcf_avg_2q < 0
             THEN l.cash / (-l.fcf_avg_2q)
             ELSE 999 END                                           AS cash_runway_q,
        l.diluted_shares / NULLIF(l.shares_4q, 0) - 1               AS share_dilution_yoy,

        -- 5. BALANCE SHEET STRESS
        l.ebit_ttm / NULLIF(l.int_ttm, 0)                           AS interest_coverage,
        --    Altman Z pieces (market-value piece added in the daily scan)
        (l.current_assets - l.current_liabilities) / NULLIF(l.total_assets, 0) AS z_wc_ta,
        l.retained_earnings / NULLIF(l.total_assets, 0)             AS z_re_ta,
        l.ebit_ttm / NULLIF(l.total_assets, 0)                      AS z_ebit_ta,
        l.rev_ttm / NULLIF(l.total_assets, 0)                       AS z_sales_ta,
        l.liab,
        --    Piotroski inputs (this year vs last year)
        l.ni_ttm / NULLIF(l.total_assets, 0)                        AS roa_ttm,
        l.cfo_ttm,
        l.ni_ttm,
        l.long_term_debt / NULLIF(l.total_assets, 0)                AS leverage,
        l.ltd_4q / NULLIF(l.assets_4q, 0)                           AS leverage_4q,
        l.current_assets / NULLIF(l.current_liabilities, 0)         AS current_ratio,
        l.cur_assets_4q / NULLIF(l.cur_liab_4q, 0)                  AS current_ratio_4q,
        l.gp_ttm / NULLIF(l.rev_ttm, 0)                             AS gross_margin_ttm,
        l.rev_ttm / NULLIF(l.total_assets, 0)                       AS asset_turnover,
        -- raw values the scan needs
        l.cash, l.long_term_debt, l.shares_outstanding, l.rev_ttm
    FROM lagged l
),
changes AS (
    SELECT
        r.*,
        LAG(r.rev_growth_yoy, 1) OVER p                       AS rev_growth_yoy_prev,
        r.gross_margin - LAG(r.gross_margin, 4) OVER p        AS gm_change_yoy,
        r.op_margin    - LAG(r.op_margin, 4)    OVER p        AS om_change_yoy,
        r.dso - r.dso_4q                                      AS dso_change_yoy,
        LAG(r.roa_ttm, 4)          OVER p                     AS roa_ttm_4q,
        LAG(r.gross_margin_ttm, 4) OVER p                     AS gm_ttm_4q,
        LAG(r.asset_turnover, 4)   OVER p                     AS asset_turnover_4q
    FROM ratios r
    WINDOW p AS (PARTITION BY r.cik ORDER BY r.period_end)
)
SELECT
    c.*,
    -- growth deceleration: this quarter's growth minus last quarter's
    c.rev_growth_yoy - c.rev_growth_yoy_prev AS rev_growth_accel,
    -- Piotroski F-score: 9 yes/no tests of financial strength (0 = weakest)
    ( (c.roa_ttm > 0)::INT
    + (c.cfo_ttm > 0)::INT
    + (c.roa_ttm > c.roa_ttm_4q)::INT
    + (c.cfo_ttm > c.ni_ttm)::INT
    + (c.leverage < c.leverage_4q)::INT
    + (c.current_ratio > c.current_ratio_4q)::INT
    + (c.share_dilution_yoy <= 0)::INT
    + (c.gross_margin_ttm > c.gm_ttm_4q)::INT
    + (c.asset_turnover > c.asset_turnover_4q)::INT
    ) AS piotroski_f
FROM changes c;
-- Note: in Postgres, a comparison involving NULL gives NULL, and the sum
-- becomes NULL. That's intentional: no F-score if data is missing.
