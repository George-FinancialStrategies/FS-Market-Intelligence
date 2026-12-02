# FS Market Intelligence — Investment Monitoring and Technical Analysis Platform

**Independent research report for Financial Strategies, Christchurch, New Zealand**  
**Research date:** 2 December 2026  
**Scope:** internal professional/commercial use; Windows/local or office-shared deployment; delayed/EOD data acceptable; no trade execution; target recurring data/software expenditure below NZ$50/month across the business.

This report treats the full attached 24-section brief as the research specification. fileciteturn0file0

## Executive findings, feasibility and TradingView

### Executive summary and overall feasibility

The proposed platform is **technically realistic**. Nothing in the required core workflow—watchlists, multiple linked charts, indicators, comparative performance, local screening, pattern detection, model portfolios, alerts, fund-price imports, or authorised custodial imports—requires technology that is unusual or beyond a small internal development project. The difficult part is not software engineering; it is **commercial market-data rights, New Zealand/Australian coverage, index licensing, managed-fund data consistency and maintenance of a professional-quality charting experience**. Exchange licences can apply according to how data are displayed, processed and redistributed even when an application is internal and locally hosted. NZX explicitly separates distribution, non-display and derived-data licences, while professional status and exchange-specific rules also matter for providers serving ASX and other markets. citeturn296742search6turn296742search2

The most important budget finding is that **NZ$50/month is plausible for software plus some EOD data, but not yet safely verified for the full professional-use data requirement**. Using the 1 December RBNZ NZD/USD reference rate of NZ$1 = US$0.5428, US$19.99 is about NZ$36.83 and US$29.99 is about NZ$55.25. EODHD advertises US$19.99/month for its EOD all-world plan and US$29.99/month for EOD+intraday, but its own commercial-use documentation states that pricing-page packages are personal unless commercial licensing is separately arranged and that regulated individuals/businesses are generally treated as professional users. Therefore **EODHD cannot be treated as a verified NZ$37 commercial solution without a written commercial quote**. citeturn893691search0turn589494view1turn589494view0

Twelve Data has similarly attractive individual pricing, but explicitly says its Basic plan is not commercial, business licensing is required where data form part of a commercial product/service, and commercial use outside the US may require additional approval. ASX arrangements are particularly use-case dependent. citeturn296742search0turn296742search2turn296742search3 Tiingo is clearer: its internal commercial plan is US$50/month, about **NZ$92/month** at the current reference rate, and its terms require an organisation to use a Commercial plan. citeturn868481search0turn868481search1 Marketstack's Basic plan is US$9.99/month and marked “Commercial Use”, but its actual exchange-specific rights and usable NZX/ASX data quality must be validated before relying on it for adviser research. citeturn868481search7

The recommended direction is therefore **Option C, a hybrid architecture**, but with an important interpretation: use independently sourced data and custom analytics for the application's own workflows, while keeping TradingView either as an external launch target or, where legally permitted, in narrowly scoped widgets. Do **not** make provider-supplied TradingView market data the application's database. The hybrid should be built so TradingView can be removed without disrupting master data, screening, performance or portfolio logic.

A useful first version can be completed in roughly **150–240 internal developer hours**. A mature Phase 1–3 platform is more realistically **350–550 hours**; authorised Apex/NZX Wealth integrations and client-grade transaction performance can add another **120–250 hours**, depending on vendor access and data quality. These are engineering estimates, not vendor quotations.

### TradingView integration assessment

TradingView's products must be separated into three categories. **Widgets** are hosted applications whose data comes from TradingView; TradingView says you cannot connect your own data to them. **Lightweight Charts** and **Advanced Charts** contain no market data and require you to supply it. **Broker REST APIs** are for brokers integrating trading services into TradingView rather than for extracting TradingView market data. TradingView explicitly states that it does not currently provide an API giving users access to TradingView data or indicator values. citeturn301923search0turn666306search4

**Lightweight Charts** is Apache-2.0 open source, small and high performance, but has no built-in indicator library and only basic financial-chart interaction relative to TradingView's full product. citeturn301923search4turn301923search0 **Advanced Charts** offers 14+ chart types, 100+ indicators, 110+ drawing tools, symbol comparison and extensive technical-analysis functionality, but TradingView's current documentation says its free licence requires visible attribution and a **public implementation environment—not private use or deployment behind a paywall**. That creates a direct mismatch with Financial Strategies' internal authenticated/local-office requirement unless TradingView grants a separate licence in writing. The library is also proprietary, obtained from TradingView's private repository and not redistributable through a public source repository. citeturn301923search1turn301923search2

TradingView's own Trading Platform product supports multi-chart layouts and synchronisation of symbols, intervals, crosshairs and time, while TradingView's consumer product supports up to 16 charts depending on subscription. Drawings can be synchronised for the same symbol. citeturn301923search1turn666306search1turn666306search7 That functionality is technically reproducible in a custom app, but reproducing the whole polished drawing/indicator ecosystem would consume a disproportionate amount of development time.

The direct answers to the TradingView questions are:

| Question | Finding |
|---|---|
| Multiple TradingView charts in one local HTML app? | **Technically yes** for multiple widgets or library instances, but commercial/internal rights must be confirmed. Advanced Charts' standard free licence does not fit a private internal deployment. citeturn301923search1 |
| Shared investment selector? | **Widgets: limited/awkward. Libraries: yes**, by controlling their symbol/datafeed APIs yourself. |
| Synchronised timeframes? | **Yes in custom library integration**; TradingView itself synchronises symbol, interval, crosshair and time. citeturn666306search1 |
| Programmatic indicators? | **Advanced Charts yes**; Lightweight requires custom indicators. citeturn301923search0turn301923search1 |
| Retained drawings/annotations? | Advanced Charts can support drawings; persistence is an application integration concern. TradingView's own layouts retain symbol-specific drawings. citeturn666306search5 |
| Import existing watchlists? | TradingView officially supports TXT watchlist export/import; a custom parser can ingest exported symbols. citeturn666306search0 |
| Reuse existing TradingView layouts? | **Not as a general custom-app import format.** No documented API found for exporting TradingView layouts into third-party applications. |
| Reuse Pine indicators? | **Not directly.** Pine runs in TradingView; proprietary Pine logic would need an authorised/manual reimplementation in Python/TypeScript. Pine itself can access TradingView-supported data contexts, but that does not create an external market-data API. citeturn666306search8 |
| TradingView alerts into dashboard? | **Yes, with caution.** TradingView webhooks send POST requests to an external endpoint, but a localhost-only machine is not internet-reachable. An authorised secure relay or office-accessible endpoint would be needed. citeturn301923search5turn301923search6 |
| Existing TV subscription as API data source? | **No.** TradingView says it has no API for market data/indicator values. citeturn666306search4 |
| Independent data in TV libraries? | **Yes** for Lightweight and Advanced Charts; **no** for widgets. citeturn301923search0 |
| Widgets in internal commercial app? | **Needs written confirmation.** TradingView's Terms restrict commercial use except by separate agreement, and Advanced Charts' standard free terms require public deployment. citeturn301923search8turn301923search1 |
| Local/private deployment? | Lightweight Charts: yes under Apache 2.0. Advanced Charts: standard free licence does **not** fit private implementation. citeturn301923search4turn301923search1 |
| Export TradingView chart data? | User-driven CSV export is supported for chart-loaded data; it is not a substitute for a licensed programmatic API. citeturn666306search3 |

TradingView alerts themselves can run on TradingView's servers and send webhooks, email or app notifications. Pine alerts snapshot script state when created; modifying the script does not update an existing alert. TradingView also notes that its screener does not run arbitrary custom Pine scripts across symbols. citeturn301923search5turn301923search7

**Conclusion:** TradingView should be treated as a **reference/adjunct charting environment, not a data provider or foundational API**. Lightweight Charts is legally straightforward; Advanced Charts is functionally excellent but requires explicit licensing approval for the intended private commercial deployment.

## Data sources, representative coverage, managed funds and custodial integration

### Financial market data provider comparison

The following matrix distinguishes published capability from verified suitability. “Quote” means commercial/professional rights must be priced directly. “Unverified” means no sufficient primary-source evidence was found for the exact Financial Strategies use case.

| Provider | Useful coverage | Commercial/professional status for this project | Indicative recurring cost | Assessment |
|---|---|---|---:|---|
| **EODHD** | Global EOD stocks, ETFs, FX, indices; dividends/splits; intraday on higher plan; 30+ years stated. citeturn589494view1 | **Commercial quote required.** Provider says pricing-page packages are personal and regulated businesses are professional. citeturn589494view0 | Published personal/self-serve: US$19.99 EOD; US$29.99 intraday | **Best technical candidate to quote**, but do not budget using self-serve price until commercial rights confirmed. |
| **Twelve Data** | Broad global shares/ETF/FX, EOD incl. NZX; ASX add-on; intraday. citeturn296742search1turn296742search2 | Business plan/approval required for commercial use; regional exchange permissions can apply. citeturn296742search3 | Grow US$29 personal/internal; business quote | **Strong second quote candidate.** |
| **Tiingo** | 110k+ global securities, ETFs/mutual funds, EOD, API; commercial tier. citeturn868481search3 | Explicit internal commercial licence available. citeturn868481search1 | US$50/mo ≈ NZ$92 | **Legally clearer but over target.** Verify NZX/ASX symbols before purchase. |
| **Marketstack** | EOD, intraday, dividends/splits, indices, ETFs; 2,700+ “exchanges” claimed. citeturn868481search7 | Paid Basic and above marked “Commercial Use”. | US$9.99/mo Basic ≈ NZ$18 | **Worth PoC testing**, especially EOD, but exchange-level quality/licensing details need written confirmation. |
| **FMP** | Historical prices, company fundamentals, forex and broad global coverage. | Commercial arrangements are quote-based; delayed exchange data may require enterprise tier. citeturn296742search8turn868481search12 | Quote | Good fundamentals; less attractive for the sub-NZ$50 objective. |
| **Alpha Vantage** | Global equity/FX/time-series functions and indicators. | Explicitly requires sales engagement for commercial use; premium US delayed data described for personal use. citeturn296742search4turn296742search5 | Quote | Not shortlist leader because commercial price is unknown. |
| **Massive (Polygon)** | Excellent US market data, 15-min delayed personal US plan, deep history. citeturn296742search10 | Business Stocks plan is US$2,499/month. citeturn296742search11 | Far above budget | Excellent US data; **not cost-appropriate**. |
| **Finnhub** | Global OHLC, fundamentals, ETFs/funds, pattern/support-resistance services. citeturn296742search12 | Commercial/redistribution = contact sales. | Quote | Interesting capability; no evidence it fits budget. |
| **Morningstar** | 1.4m+ investments across managed investments/equities/bonds/indices; feed/API products. citeturn918975search2 | Licensed enterprise/adviser data; entitlement required. citeturn918975search0turn918975search1 | Quote | **Best-quality managed-fund option**, probably above budget; quote only. |
| **Nasdaq Data Link** | Specialist financial/economic datasets. | Dataset-specific licences/prices. citeturn296742search16 | Variable/quote | Complementary, not primary global feed. |
| **NZX Data Services** | Authoritative NZX market data. | Explicit licences depend on display/non-display/derived use. citeturn296742search6 | Quote | Best authority for NZX; likely not budget leader unless bundled through a licensed vendor. |
| **ASX data services** | Authoritative ASX price/trade data. citeturn296742search7 | Exchange licensing/use-case dependent. | Quote | Prefer via an authorised vendor for this project. |
| **Yahoo Finance / yfinance-like libraries** | Broad public website coverage. | **Not recommended as a production professional feed** without explicit rights. No official enterprise API suitable to rely on was verified. | Free technically | Use only as a comparison/testing source, not adviser production data. |

The pricing/rights asymmetry is important. A product may advertise commercial use at the API subscription level yet still be subject to exchange conditions; conversely, a provider may supply non-exchange composite/indicative prices that avoid some exchange entitlements but may be unsuitable as authoritative pricing. EODHD itself states that some pricing is aggregated from OTC/platform sources and may differ from exchange prices, reinforcing the need to test data quality for adviser research. citeturn589494view0

**Recommended procurement shortlist:** ask **EODHD, Twelve Data, Marketstack and Tiingo** the same written questions, then select based on rights and actual NZX/ASX/international instrument testing. Morningstar should be quoted separately only for managed funds if direct manager sources become burdensome.

### Representative investment coverage

A true coverage test requires authenticated vendor calls; public web research can verify only a subset. The matrix below therefore deliberately distinguishes **Verified public evidence**, **Provider-level likely**, and **Unconfirmed**.

| Universe | Representative instruments | EODHD | Twelve Data | Marketstack/Tiingo | Best practical source |
|---|---|---|---|---|---|
| NZX equities | FPH, AIA, MEL, CEN, MFT, IFT | **Exchange-level coverage likely; individual symbols unconfirmed in public search** | NZX EOD officially listed. citeturn296742search1 | Unconfirmed exact symbols | Commercial provider + NZX licence confirmation |
| ASX equities | CBA, BHP, CSL | **CBA and BHP publicly verified.** citeturn690589search17turn690589search12 | ASX supported subject to licensing. citeturn296742search2 | Exact symbols unconfirmed | EODHD/Twelve test |
| ASX ETFs | MVW, VAS | **Both publicly verified.** citeturn690589search28turn690589search22 | Provider-level ASX coverage | Unconfirmed | EODHD/Twelve |
| US shares | MSFT, AAPL, NVDA, GOOGL | Global/US coverage published | Supported at provider level | Supported at provider level | Any shortlisted provider |
| European share | ASML | **ASML.AS verified.** citeturn690589search2turn690589search4 | European coverage advertised | Verify plan | EODHD/Twelve |
| US ETFs | VOO, VT | **VOO verified; VT provider-level likely.** citeturn690589search6 | Provider-level likely | Provider-level likely | EODHD/Twelve/Tiingo |
| UCITS ETF | iShares Core MSCI World UCITS ETF | **Unconfirmed exact share class/listing** | Unconfirmed exact listing | Unconfirmed | Test ISIN and all relevant listings before go-live |
| NZ managed funds | Harbour NZ Index, Milford Trans-Tasman, Simplicity NZ Share, Mercer NZ Fixed Interest, Hyperion Australian Growth Companies | **Unconfirmed in commercial APIs** | Unconfirmed | Unconfirmed | Direct fund manager / Disclose / authorised fund feed |
| Indices | S&P/NZX 50, ASX 200, S&P 500, Nasdaq 100, DJIA, FTSE 100, DAX, MSCI World, VIX | EODHD verifies generic INDX architecture and S&P 500/DJIA/VIX examples; licensed indices can have separate rights. citeturn690589search14turn690589search23 | Some indices supported | Varies | Provider + index-licence check |
| FX | NZD/USD, NZD/AUD, NZD/EUR, NZD/GBP, AUD/USD, EUR/USD | Global FX advertised. citeturn589494view1 | FX is a core supported asset class. citeturn861117search5 | Verify pair convention | EODHD/Twelve |

For exchange-listed instruments, the initial validation should compare the provider's last close, adjusted close, volume, split/dividend history and timestamp against the exchange or issuer for at least 30 recent sessions. For indices, the team should not assume that “symbol available” means licensed internal display rights; index vendors can impose separate licence conditions.

### Managed fund sourcing strategy

New Zealand managed funds should be treated as a **different data class from exchange-traded securities**. The Companies Office Disclose Register contains managed-investment information and supports APIs/web services for registered data, while Sorted Smart Investor consumes information collected through Disclose. citeturn918975search10turn918975search6 This makes Disclose valuable for identifiers, disclosure documents, fund returns and metadata, but it should not automatically be treated as a daily operational NAV feed without testing the specific API fields and terms.

Direct manager sources are already viable for several brief instruments. Harbour publishes dated unit prices and performance; its Harbour NZ Index Shares Fund showed public unit-price data in late November 2026. citeturn343776search0turn343776search5 Milford publishes monthly factsheets and quarterly fund updates for the Trans-Tasman Equity Fund. citeturn343776search4turn343776search6 Mercer publishes a product table with fund prices/performance and quarterly fund updates including the Mercer NZ Fixed Interest Fund. citeturn343776search3turn343776search9 Simplicity publishes NZ Share Fund performance and current fund documentation. citeturn343776search31turn343776search37

The recommended order of precedence is:

1. authorised structured feed/API supplied by fund manager;
2. authorised downloadable CSV/XLSX;
3. Disclose API/data export for regulatory/public fields;
4. Morningstar licensed feed if economics justify it;
5. manual periodic import with provenance and approval.

Do **not** scrape manager web pages. Where the manager only publishes PDF factsheets, use a manual import workflow or ask for an adviser/industry data file.

Managed funds should have their own dashboard emphasising **unit-price history, total/fund-reported performance, benchmark, fees, distributions, risk indicator and last valuation date**, not intraday RSI/VWAP. A stale-data badge should be based on each fund's expected valuation cadence.

Morningstar is the obvious enterprise consolidation path: it offers managed-investment APIs and feeds, including bulk requests up to 250 investments per feed request, but access requires a licence/entitlement agreement. citeturn918975search0turn918975search1

### Apex and NZX Wealth integration assessment

Apex integration is substantially more promising than the brief might imply. Apex New Zealand has publicly documented APIs. Its developer site states that the post-onboarding API can provide historical investor data updated daily and retrieve a range of investment information; its Wealth Administration documentation states that APIs can retrieve real-time and historical portfolio data. citeturn292234search0turn292234search1 Apex's architecture documentation lists Portfolio Admin and Trading REST APIs, and its current Artios platform describes APIs for portfolio administration and ongoing management. citeturn292234search2turn292234search3

Apex's documented security model uses OpenID Connect/OAuth 2 and requires the customer to register the application, receiving a client ID and confidential client secret. citeturn292234search6 Accordingly, **read-only Apex integration appears technically feasible and authorised**, subject to Financial Strategies' contract, scopes and Apex approval. The application should never automate the adviser's browser login or store personal portal credentials.

NZX Wealth Technologies publicly states that its custodial platform has “extensive API integration capabilities” and self-service data extract tools through management reporting. citeturn918975search5 NZX's annual reporting also describes the platform as cloud based and interfacing to other systems via modern APIs. citeturn918975search9 However, I found no public client-facing endpoint specification comparable to Apex's developer documentation. Therefore **NZX Wealth integration is plausible but unverified until the firm's account representative confirms API/export entitlement**.

For the MVP, start with **authorised CSV/Excel holdings imports** from both platforms. This avoids dependency on vendor onboarding, allows mapping and portfolio logic to mature first, and creates a reusable import schema that can later be fed by APIs.

## Charting, technical analysis, automated patterns and screening

### Charting and technical-analysis library comparison

| Library | Licence / cost | Financial-chart strength | Indicators | Drawing tools | Fit |
|---|---|---|---|---|---|
| **TradingView Lightweight Charts** | Apache 2.0, free. citeturn301923search4 | Excellent fast candlestick/line rendering | No built-in full indicator suite. citeturn301923search0 | Limited; custom plugins needed | **Recommended core chart renderer if budget-first** |
| **TradingView Advanced Charts** | Proprietary; standard free terms require public deployment. citeturn301923search1 | Closest to TradingView | 100+ | 110+ | **Best UX if TradingView grants private commercial licence** |
| **Highcharts Stock** | Commercial licence required; current shop lists US$366/seat for Core + US$366/seat Stock. citeturn469404search3 | Very strong | 40+ stock indicators. citeturn469404search0 | Annotations included | Strong but licence cost conflicts with low-budget objective |
| **Apache ECharts** | Open source | Good candlesticks, zoom, multi-pane custom layouts. citeturn469404search14 | Custom | Custom | Good value, more engineering |
| **Plotly.js** | MIT, free/open-source. citeturn469404search5 | Good candlestick and analytical charts. citeturn469404search7 | Custom | General annotations | Excellent for comparison/risk charts; less “trader workstation” feel |
| **Chart.js** | MIT, active open source. citeturn469404search13 | Generic rather than finance-specialised | Plugins/custom | Plugins/custom | Not first choice for core technical-analysis workspace |

**Recommended chart stack:** Lightweight Charts for main OHLCV technical charts plus ECharts or Plotly for portfolio/risk/allocation visualisation. If TradingView grants an appropriate private/internal Advanced Charts licence at an acceptable cost, the architecture should allow the chart component to be swapped.

For indicators, **TA-Lib is the strongest default**. It is BSD-licensed, has more than 200 indicators/candlestick algorithms, and its project states active development resumed in 2025 with native implementations including TypeScript. citeturn469404search8turn469404search9 A browser/Node library such as `technicalindicators` can also compute common indicators, but the TA-Lib project has the longer reference history. citeturn469404search10 Pandas-TA is less attractive as the sole long-term dependency because its maintainer warned in 2026 that continued maintenance depended on improved support. citeturn469404search11

Straightforward indicators include SMA/EMA/WMA, RSI, MACD, Bollinger Bands, ATR, stochastic, OBV, ADX, ROC and moving-average crossovers. VWAP is straightforward where intraday price/volume data are available. Relative strength against a benchmark is a simple ratio/normalised-return calculation. Fibonacci levels are straightforward mathematically but the **selection of swing anchors** is subjective. Automated support/resistance, trendlines, channels and pattern geometry are materially harder because the algorithm must decide which extrema are meaningful.

Heikin-Ashi is easy to calculate locally. Multi-pane charts, linked crosshairs, shared time ranges and indexed-to-100 charts are achievable. Reproducing TradingView's breadth and polish of drawing tools, snapping, templates, mobile interaction and symbol-aware persistence is not economically sensible for the initial release.

### Automated chart pattern recognition

The recommended pattern system is **transparent, rule-based first, statistical later**. Each detection should store its component extrema, rules, score and invalidation reason. Users should be able to inspect “why detected?” and adjust thresholds. A pattern should never be presented as a forecast.

A practical pipeline is:

`OHLCV → resample/smooth → extrema detection → candidate geometry → rule checks → volume/trend confirmation → confidence score → pattern event → chart overlay`

SciPy's `find_peaks` supports local extrema filtering by height, prominence, distance and width, making it suitable for robust peak/trough extraction after optional smoothing. citeturn469404search12

For **cup-and-handle**, one transparent detector could require:

- a prior uptrend, e.g. 20–30% advance over a configurable lookback;
- left rim and right rim within, say, 5–12%;
- cup depth between configurable bounds such as 10–35%;
- cup duration within a chosen bar window;
- a “roundness” test using the proportion of the lower half of the cup spent near the trough, or fit error versus a quadratic/smoothed bowl;
- rejection of a sharp one- or two-bar V-bottom;
- handle beginning near the right rim and retracing no more than a configurable portion of cup depth;
- handle duration shorter than cup duration;
- breakout close above rim resistance;
- optional breakout volume above a moving median;
- invalidation if the handle falls below a chosen cup retracement or if no breakout occurs within the expiry window.

A representative score could be:

\[
S = 0.20T + 0.15R + 0.15D + 0.15U + 0.15H + 0.10B + 0.10V
\]

where \(T\) = prior-trend quality, \(R\) = rim symmetry, \(D\) = depth fit, \(U\) = roundedness, \(H\) = handle quality, \(B\) = breakout confirmation and \(V\) = volume confirmation. Each term is scaled 0–1. This is an **engineering scoring model, not an empirically validated forecast probability**.

The same engine can detect flags, pennants, triangles, head-and-shoulders, double tops/bottoms, wedges and breakouts by combining extrema with fitted trend lines and tolerance rules. For 1,000 daily-price instruments, local pattern analysis is computationally trivial on an ordinary office PC once data are cached; the main problem is signal quality, not CPU.

Machine-learning classifiers and dynamic time warping can be explored later, but they make explainability and false-positive control harder. The academic evidence supports caution. Lo, Mamaysky and Wang showed that some automatically defined technical patterns contained incremental information in historical US data, but they also emphasised the subjective nature of pattern identification. citeturn635119search0 Sullivan, Timmermann and White demonstrated the need to adjust technical-rule results for data snooping. citeturn635119search3 A later study incorporating cup-and-handle and other patterns found statistically significant results only for subsets of securities and patterns, not universal predictive power. citeturn635119search7 Research on New Zealand data has also found that previously profitable technical rules lost profitability over time. citeturn635119search10

Therefore pattern results should be labelled **“detected formation”**, not “buy/sell signal”, and future backtests must use delisted securities where feasible, out-of-sample periods, multiple-comparison corrections and realistic transaction assumptions.

### Screening design

The screener should calculate most criteria **locally from the central cache**, not call a provider separately for every filter. Provider APIs should primarily ingest raw/reference data; local materialised metrics should then support interactive filtering.

A daily `security_metrics` table can store:

`return_1d, return_1w, return_1m, return_3m, return_6m, ytd, return_1y, return_3y_ann, volatility_1y, max_drawdown_1y, rsi_14, macd, macd_signal, sma_20, sma_50, sma_200, atr_14, distance_52w_high, rel_strength_benchmark, volume_zscore, detected_patterns, data_quality`

Fundamental metrics should be added only where licensed and reliable.

The screening query becomes a normal SQL predicate rather than a burst of API calls:

```sql
SELECT i.id, i.name, m.*
FROM investment i
JOIN security_metrics m ON m.investment_id = i.id
WHERE i.approved = 1
  AND m.rsi_14 BETWEEN 45 AND 65
  AND m.close > m.sma_200
  AND m.rel_strength_benchmark > 0
  AND m.data_quality = 'good'
ORDER BY m.rel_strength_benchmark DESC;
```

Initially screen the **approved investment universe**. Screening every security on every global exchange changes the problem: fundamentals, corporate actions and bulk history become much more expensive and introduce survivorship/delisting issues. Exchange-wide screening should be a later optional capability.

## Performance methodology, UX, architecture, API usage and security

### Investment performance and portfolio methodology

Use an explicit separation between **price return**, **total return**, **fund-reported return** and **client portfolio return**.

For a price series:

\[
R_{price,t}=\frac{P_t}{P_0}-1
\]

For a total-return index with distributions reinvested:

\[
TR_t = TR_{t-1}\times\frac{P_t + D_t}{P_{t-1}}
\]

where \(D_t\) is the distribution/dividend attributed to period \(t\), adjusted consistently for splits/corporate actions.

For daily simple return:

\[
r_t = \frac{V_t}{V_{t-1}}-1
\]

Cumulative return:

\[
R_{cum}=\prod_{t=1}^{n}(1+r_t)-1
\]

Annualised return over \(Y\) years:

\[
R_{ann}=(1+R_{cum})^{1/Y}-1
\]

Annualised volatility for daily returns:

\[
\sigma_{ann}=\operatorname{sd}(r_t)\sqrt{252}
\]

Sharpe:

\[
Sharpe=\frac{\bar r-r_f}{\sigma}
\]

using a frequency-consistent risk-free rate.

Sortino:

\[
Sortino=\frac{\bar r-r_{target}}{\sigma_{downside}}
\]

Maximum drawdown:

\[
MDD=\min_t\left(\frac{V_t}{\max_{u\leq t}V_u}-1\right)
\]

Tracking error:

\[
TE = sd(r_{portfolio}-r_{benchmark})\sqrt{252}
\]

Beta:

\[
\beta=\frac{Cov(r_p,r_b)}{Var(r_b)}
\]

For an NZD investor holding a foreign-currency asset:

\[
1+R_{NZD}=(1+R_{local})(1+R_{FX})
\]

where \(R_{FX}\) is the return of foreign currency expressed in NZD terms. Do not simply subtract percentage changes.

Normalised charts should compute:

\[
Index_t=100 \times \frac{TR_t}{TR_{start}}
\]

and align securities on a chosen common observation calendar using explicit missing-data rules. Do not silently forward-fill stale fund NAVs into returns.

For portfolios, simple weighted component returns are acceptable only for model analysis with stable weights. **Time-weighted return (TWR)** should chain subperiod returns around external cashflows:

\[
TWR=\prod_{j=1}^{m}(1+r_j)-1
\]

Money-weighted return requires solving an IRR/XIRR-style equation from dated cashflows and terminal value. Accurate client reporting therefore requires holdings, transactions, dates, quantities, fees, distributions, taxes where applicable, cash movements and valuation data—not market prices alone.

Representative calculation tests should include:

| Test | Expected result |
|---|---|
| Price 100 → 110, no dividend | +10.0% |
| Price 100 → 108 plus $2 distribution reinvestment-equivalent | +10.0% total return under simple one-period model |
| 2-for-1 split, 100 → 50 with units doubled | 0% economic return before other movement |
| Local asset +10%, FX against NZD +5% | \(1.10×1.05-1=15.5\%\) NZD return |
| Peak 120, later trough 90 | −25% drawdown |
| Normalised comparison at start | all series exactly 100 |
| Missing fund NAV on weekend | no fabricated investment return |
| Cash deposit into portfolio | must not be treated as investment gain in TWR |

### Desktop UX and wireframes

**Standard 1920×1080**

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ FS Market Intelligence  [Search ⌘K] [Watchlist▼] [Layout▼]  Data: 16:42   │
├──────────────┬───────────────────────────────────────────────┬─────────────┤
│ WATCHLIST    │ CHART A                                       │ DETAILS     │
│ FPH  +1.2%   │ Candles | SMA50 | SMA200 | RSI                │ Price       │
│ AIA  -0.3%   │                                               │ Returns     │
│ MEL  +0.4%   │                                               │ Signals     │
│ MSFT +0.8%   ├───────────────────────────────────────────────┤ Benchmark   │
│ VOO  +0.5%   │ RSI / MACD pane                               │ Quality     │
│ ...          │                                               │ Alerts      │
├──────────────┼───────────────────────────────────────────────┴─────────────┤
│ ALERTS       │ Comparison / performance table                             │
└──────────────┴─────────────────────────────────────────────────────────────┘
```

**Ultrawide 3440×1440**

```text
┌──────────────┬──────────────────────┬──────────────────────┬──────────────┐
│ WATCHLIST    │ CHART 1              │ CHART 2              │ ANALYTICS    │
│ groups       │ Daily                │ Weekly               │ RSI/MACD     │
│ ranking      │ synced symbol        │ synced symbol        │ patterns     │
│ signals      ├──────────────────────┼──────────────────────┤ benchmark    │
│              │ CHART 3              │ CHART 4              │ fundamentals │
│              │ relative strength    │ normalised return    │ alerts       │
└──────────────┴──────────────────────┴──────────────────────┴──────────────┘
```

**Two-monitor workstation**

```text
MONITOR 1 — Technical workspace          MONITOR 2 — Intelligence
┌──────────────────────────────┐         ┌──────────────────────────────┐
│ 2×2 linked charts            │         │ Screener / ranked watchlist │
│ drawings + indicators        │         │ Model portfolio             │
│ symbol/timeframe hotkeys     │         │ Managed funds               │
│ full-screen selected chart   │         │ Alerts / news links         │
└──────────────────────────────┘         └──────────────────────────────┘
```

Keyboard-centric controls should include `Ctrl+K` symbol search, `1/2/4/6/8` layout shortcuts, `D/W/M` timeframe shortcuts, arrow keys for next/previous watchlist symbol, `B` benchmark overlay and `A` create alert. User-created layouts, indicator presets and panel widths should persist per adviser.

### Recommended architecture and Windows deployment

The strongest architecture is:

**Frontend:** React + TypeScript + Vite  
**Backend:** Python 3.13 + FastAPI  
**Analytics:** NumPy/Pandas + TA-Lib + SciPy  
**Primary DB:** SQLite initially, with WAL mode  
**Analytical files:** Parquet for large historical datasets; DuckDB for bulk analytics/screening  
**Charts:** TradingView Lightweight Charts + ECharts/Plotly for non-OHLC visualisation  
**Scheduler:** APScheduler or a small Windows background service  
**Packaging:** browser-based UI served from a local backend first; optional Tauri shell later  
**Testing:** pytest + Playwright + Vitest  
**Secrets:** Windows Credential Manager / DPAPI-backed secret store, never plaintext `.env` in production.

The proposed architecture is:

```text
                         ┌────────────────────────────┐
                         │ React / TypeScript UI      │
                         │ Charts • Screener • Alerts │
                         └─────────────┬──────────────┘
                                       │ localhost HTTPS/HTTP
                         ┌─────────────▼──────────────┐
                         │ FastAPI application        │
                         ├────────────────────────────┤
                         │ Investment master service  │
                         │ Performance engine         │
                         │ TA / pattern engine        │
                         │ Screening service          │
                         │ Portfolio engine           │
                         │ Alert engine               │
                         └─────────────┬──────────────┘
                                       │
          ┌────────────────────────────┼──────────────────────────────┐
          │                            │                              │
┌─────────▼─────────┐       ┌──────────▼──────────┐       ┌──────────▼──────────┐
│ Provider adapters │       │ SQLite metadata      │       │ Parquet/DuckDB      │
│ EOD/FX/funds      │       │ users/settings/maps │       │ OHLCV/metrics       │
└─────────┬─────────┘       └─────────────────────┘       └─────────────────────┘
          │
┌─────────▼──────────────────────────────────────────────────────────┐
│ Licensed market data • fund files • Apex/NZXWT authorised import │
└────────────────────────────────────────────────────────────────────┘
```

For one to two users, separate local installs are acceptable. For five or more advisers, the better end state is **one office-hosted backend/cache plus browser clients**, provided vendor licensing permits shared internal display/cache. This eliminates duplicate API downloads and produces a single master investment map. It also makes alerts operate independently of an individual adviser's PC, as long as the office host remains powered on.

Do not begin with Electron: it adds a Chromium runtime and update/security burden with little benefit when a localhost web application already solves the problem. Tauri is a better future wrapper if the business wants a desktop executable. Streamlit is appropriate for prototypes but less suitable for a dense multi-chart professional workstation. PostgreSQL is unnecessary for the first local deployment; migrate only if concurrency, client records or server scale justify it.

### Investment master database

Core schema:

```text
investment
- id UUID PK
- fs_name
- type                 SHARE|ETF|FUND|INDEX|FX
- asset_class
- sub_asset_class
- style
- manager
- currency
- hedging_status
- benchmark_investment_id
- approved_status
- active
- created_at
- updated_at

identifier
- id
- investment_id FK
- scheme               TICKER|MIC|ISIN|SEDOL|CUSIP|APEX|NZXWT|PROVIDER
- provider
- value
- exchange
- valid_from
- valid_to
- is_primary

price_observation
- investment_id
- timestamp
- interval
- open
- high
- low
- close
- adjusted_close
- volume
- currency
- source
- quality_status
- ingested_at
PRIMARY KEY (investment_id,timestamp,interval,source)

corporate_action
- investment_id
- action_type
- ex_date
- amount
- ratio
- currency
- source

fund_nav
- investment_id
- valuation_date
- nav
- distribution
- source
- source_document
- quality_status

watchlist / watchlist_item
layout / layout_panel
alert_rule / alert_event
portfolio / holding / transaction / valuation
provider_mapping
data_quality_issue
audit_log
```

ISIN should be the strongest cross-system identifier where available, but it cannot alone distinguish every listing/trading currency. The mapping key should be **instrument + share class + listing venue + currency**. Ticker symbols should be versioned because they change. Imports should flag fuzzy-name matches for review rather than automatically merge them.

### API consumption calculations

With local/shared caching, the number of advisers should **not** multiply market-data requests. Five advisers looking at the same 500-security universe should still generate one central refresh cycle. Only a per-workstation deployment without cache sharing multiplies calls.

For a simple provider where one symbol quote = one unit/request, approximate refresh volumes are:

| Instruments | EOD: 1 update/day | Hourly, 8 market-hours | 20-min, 8 hours | 20-min × 5 advisers without shared cache |
|---:|---:|---:|---:|---:|
| 50 | 50/day | 400/day | 1,200/day | 6,000/day |
| 100 | 100 | 800 | 2,400 | 12,000 |
| 250 | 250 | 2,000 | 6,000 | 30,000 |
| 500 | 500 | 4,000 | 12,000 | 60,000 |
| 1,000 | 1,000 | 8,000 | 24,000 | 120,000 |

At 22 trading days/month, 1,000 instruments refreshed every 20 minutes is approximately **528,000 symbol-updates/month**. With a shared cache this is independent of whether 1, 5 or 10 advisers use the dashboard.

Twelve Data's standard endpoints consume credits per symbol even when symbols are batched, so batching lowers HTTP overhead but not credit cost. citeturn861117search4turn861117search5 EODHD paid core plans publish a 100,000-call/day allowance; ordinary EOD requests cost 1 call, intraday requests 5 and whole-exchange bulk EOD requests 100. citeturn861117search0turn861117search8 This means a local 1,000-symbol EOD universe is technically inexpensive in call terms, while 20-minute intraday polling can become expensive if each symbol is requested separately. Use latest-price batch/bulk endpoints whenever vendor terms allow.

Marketstack counts each symbol as an API request even when multiple symbols are submitted in a single HTTP call. Its Basic plan includes 10,000/month, Professional 100,000/month and Business 500,000/month. citeturn868481search7turn861117search7 Thus, at 500 instruments, EOD-only is about 11,000 symbol-lookups/month and already slightly exceeds Basic if performed every trading day; 20-minute polling is far beyond Basic.

The optimiser should:

- refresh only markets currently open;
- fetch EOD once after a configurable exchange close buffer;
- cache history indefinitely where licence permits;
- append only bars newer than `last_timestamp`;
- derive weekly/monthly bars locally from daily data;
- derive indicators locally;
- prevent duplicate in-flight provider calls;
- exponentially back off on 429/5xx;
- mark missing/stale data instead of silently substituting;
- use a provider-calendar table rather than polling weekends/holidays;
- use bulk exchange downloads where economics and licensing favour them.

### Security, NZ compliance and licensing

The Privacy Act becomes materially relevant when client holdings, names, account identifiers or transaction histories are imported. Privacy Principle 5 requires reasonable safeguards against loss, unauthorised access, modification or disclosure; serious privacy breaches may require notification. citeturn565150search5turn565150search6

The FMA states that financial advice providers using technology systems critical to their advice service must maintain information security and business continuity, and it publishes cyber-resilience guidance for FAPs. citeturn565150search0turn565150search1 The FMA's 2026 operational resilience guidance recommends governance, identification of critical systems, regular testing, incident planning and recognised frameworks such as NIST CSF. citeturn565150search4

Recommended separation:

```text
PUBLIC-MARKET DOMAIN
prices, indicators, fund metadata, watchlists, models
        │
        │ controlled interface
        ▼
CONFIDENTIAL-PORTFOLIO DOMAIN
client IDs, holdings, transactions, valuations
```

Phase 1–3 should contain **no confidential client data**. Phase 4 should introduce role-based access, audit logging, encrypted backups, database encryption or encrypted volume, Windows account integration where practical, automatic session locking and data-retention rules.

API keys belong in OS-protected secret storage. Apex client secrets require particular care because Apex explicitly describes them as confidential credentials. citeturn292234search6 Backups should be encrypted and restore-tested. Dependency lockfiles, automated vulnerability scanning, signed release packages and an update rollback mechanism are recommended.

Local hosting does **not** remove market-data licensing obligations. NZX states licensing depends on how the data is accessed, used and distributed and distinguishes display, non-display and derived uses. citeturn296742search6

## Commercial alternatives, options, budgets, TCO and decision matrix

### Existing commercial platform comparison

| Product | Strength | Main mismatch for FS | Professional pricing signal |
|---|---|---|---|
| **TradingView** | Best technical-analysis UX; multi-chart, alerts, Pine, drawings | Does not solve custom fund/custodial/master-data integration; no market-data API | Existing subscription may remain useful |
| **Koyfin** | Strong global research, dashboards, screener, portfolios | Adviser plans exceed budget; NZ managed-fund fit needs testing | Advisor Core US$209/mo; Pro US$299/mo. citeturn402360search0 |
| **Sharesight** | Excellent performance/portfolio/tax tracking, NZ market familiarity | Not a TradingView-grade TA workstation or broad technical screener | Adviser/business pricing up to NZ$13.50 per portfolio per month. citeturn402360search1 |
| **Stock Rover** | Strong screening/fundamental/portfolio analysis | Primarily North-American investment focus; professional tier costly | Ultimate Pro regular US$149/mo. citeturn402360search2 |
| **ProRealTime** | Sophisticated technical analysis, desktop | Professional pricing dramatically above target | Professional Premium US$312/mo before market add-ons. citeturn402360search6 |
| **AmiBroker** | Powerful local technical/screening/backtesting engine | Requires external data and custom integration; less modern collaborative UX | US$299 Standard / US$399 Professional one-off. citeturn402360search4 |
| **TC2000** | Excellent charting/scanning for US market | Geographic coverage mismatch | US$24.99–99.99/mo plans. citeturn402360search5 |
| **Morningstar professional products** | Managed funds, research, portfolio analytics | Price is quote-based and likely materially above target | Quote. citeturn918975search2 |
| **MetaStock / YCharts / Stock Rover pro-class tools** | Mature research systems | Cost/coverage/custom integration generally mismatched | Commercial quote or above-target |
| **Finviz / Investing.com** | Useful web screeners/market views | Not an integrated NZ advisory master/portfolio system | Component only |
| **Open-source dashboards** | Low licence cost | Significant build/maintenance burden | Development cost dominates |

Sharesight is especially complementary rather than competitive: it can remain the better tool for tax/performance reporting while the custom FS app focuses on research, monitoring, model portfolios and technical analysis.

### Proposed implementation options

**Option A — TradingView widget dashboard.** About **45–80 hours**. Cheapest build, good visual results, but limited coordination, no owned data layer, weak custom screening and questionable internal commercial rights unless confirmed. It reduces screen switching but does not solve the core integration problem.

**Option B — Fully custom.** About **300–520 hours** through a mature research platform. Maximum control and ability to combine managed funds, model portfolios and custodial information. Highest engineering and UX risk.

**Option C — Hybrid.** About **180–300 hours** through a strong Phase 2–3 implementation. Custom master data, performance, screening, alerts and portfolios; Lightweight Charts/custom chart stack; optional TradingView links/widgets where permitted. This captures most high-value functionality without attempting to reproduce TradingView wholesale.

**Option D — Buy/configure.** About **20–60 implementation hours** plus licence costs. Lowest engineering burden, but no product identified simultaneously meets the NZ managed-fund, adviser-professional, sophisticated TA, custodian integration and sub-NZ$50/month requirements.

### Weighted decision matrix

Weights reflect the brief's priorities.

| Criterion | Weight | A TV widgets | B custom | C hybrid | D commercial |
|---|---:|---:|---:|---:|---:|
| Commercial/licensing certainty | 20% | 2 | 4 | 4 | 5 |
| Data/asset coverage | 18% | 3 | 5 | 5 | 3 |
| Technical analysis | 18% | 4 | 4 | 5 | 5 |
| Adviser usability | 14% | 4 | 4 | 5 | 4 |
| Recurring cost | 12% | 5 | 4 | 4 | 1 |
| Integration/customisation | 10% | 2 | 5 | 5 | 2 |
| Maintenance burden | 5% | 5 | 2 | 3 | 5 |
| Scalability | 3% | 3 | 5 | 5 | 4 |
| **Weighted score / 5** | **100%** | **3.35** | **4.18** | **4.64** | **3.56** |

These scores are analytical estimates. **Option C ranks first** because it avoids dependence on TradingView data rights while retaining the ability to use TradingView where it genuinely adds value.

### Budget bands

Using the current RBNZ rate as a conversion reference, not an accounting FX rate: citeturn893691search0

| Monthly budget | Realistic result |
|---:|---|
| **NZ$0** | Open-source charting/TA, manual CSV imports, public disclosure/fund documents; no production-grade licensed commercial market feed should be assumed. |
| **NZ$25** | Marketstack Basic is nominally within this band and marked commercial, but NZX/ASX exact rights/quality must be verified. citeturn868481search7 |
| **NZ$50** | Potentially enough for an EOD commercial quote **if** a vendor agrees to approximately self-serve pricing; this is currently **unconfirmed**. EODHD self-serve EOD price converts to ~NZ$37, but its commercial terms require separate licensing. citeturn589494view0turn589494view1 |
| **NZ$100** | Tiingo's US$50 internal-commercial plan is ~NZ$92 and therefore a credible legally explicit tier, subject to NZX/ASX coverage testing. citeturn868481search0turn868481search1 |
| **NZ$250** | Allows multiple data feeds/add-ons or a modest professional platform, but not high-end enterprise terminals/Morningstar-class enterprise data by assumption. |

The most credible current conclusion is: **NZ$50/month is an objective to test in Phase 0, not a confirmed budget. NZ$90–150/month is a more defensible provisional commercial-data allowance until quotes prove otherwise.**

### One- and three-year TCO and ROI

Assumptions for internal comparison only:

- developer loaded internal value: **NZ$80/hour**;
- maintenance: A 2 h/month, B 8 h/month, C 5 h/month, D 1 h/month;
- recurring software/data: A NZ$50/month placeholder, B NZ$100, C NZ$100, D NZ$400;
- no client-data security uplift in first year;
- option effort midpoint: A 60 h, B 410 h, C 240 h, D 40 h.

| Option | Initial dev | Year-1 recurring+maintenance | 1-year TCO | 3-year TCO |
|---|---:|---:|---:|---:|
| A | NZ$4,800 | ~NZ$2,520 | **NZ$7,320** | **~NZ$12,360** |
| B | NZ$32,800 | ~NZ$8,880 | **NZ$41,680** | **~NZ$59,440** |
| C | NZ$19,200 | ~NZ$6,000 | **NZ$25,200** | **~NZ$37,200** |
| D | NZ$3,200 | ~NZ$5,760 | **NZ$8,960** | **~NZ$20,480** |

These TCO figures are scenario estimates and deliberately exclude any undisclosed vendor licence quote.

For adviser time saving:

\[
AnnualValue = Advisers \times MinutesSavedPerDay/60 \times WorkingDays \times HourlyValue
\]

At **230 working days/year** and **NZ$100/hour loaded adviser value**:

| Advisers | 10 min/day | 20 min/day | 30 min/day |
|---:|---:|---:|---:|
| 1 | NZ$3,833 | NZ$7,667 | NZ$11,500 |
| 5 | NZ$19,167 | NZ$38,333 | NZ$57,500 |
| 10 | NZ$38,333 | NZ$76,667 | NZ$115,000 |

At five advisers saving 20 minutes/day, a NZ$25,200 first-year hybrid cost has a nominal first-year benefit/cost ratio of about **1.52×** before considering qualitative benefits. The ROI case is therefore reasonable if the platform actually replaces repetitive screen-switching/research work rather than merely adding another dashboard.

## MVP, roadmap and go/no-go criteria

### Recommended minimum viable product

The MVP should be deliberately narrower than the full brief:

1. central investment master;
2. one licensed EOD provider adapter;
3. watchlists and approved investment groups;
4. 1/2/4 linked chart workspace;
5. candlestick, volume, SMA/EMA, RSI, MACD and Bollinger;
6. normalised performance comparison;
7. NZD currency conversion;
8. data-quality/stale-data indicators;
9. basic price and technical alerts;
10. authorised CSV import/export;
11. direct links to TradingView;
12. no client-identifying data.

This version is valuable before pattern recognition, full fundamentals or custody APIs exist.

### Phased roadmap

| Phase | Deliverables | Hours | Acceptance / go-no-go |
|---|---|---:|---|
| **Phase 0 — feasibility** | Vendor quotes; rights matrix; test NZX/ASX/US/LSE/Europe/FX; 30-symbol history test; chart PoC; managed-fund source test | **35–60 h** | Go only if a provider gives written commercial/internal rights, acceptable NZX/ASX quality and history. |
| **Phase 1 — working MVP** | Master DB, provider adapter, caching, watchlists, multi-chart, comparison, initial TA, import/export | **110–180 h** | Adviser can complete daily monitoring workflow without spreadsheets or repeated external switching for core universe. |
| **Phase 2 — technical platform** | Saved layouts, drawing basics, advanced indicators, screener, alerts, pattern detector v1 | **90–150 h** | 250-instrument screen runs locally in <5 s after cached update; alerts reproducible in tests; zero silent stale-data triggers. |
| **Phase 3 — intelligence** | Managed funds, benchmarks, FX-adjusted return, model portfolios, risk analytics, master reconciliation | **100–160 h** | Fund and listed-security comparisons reconcile to reference calculations within specified tolerances. |
| **Phase 4 — custody/client** | Apex/NZXWT authorised integration, transaction performance, secure client domain, audit controls | **120–250 h** | Vendor-authorised access, privacy/security review, transaction reconciliation and access-control tests pass. |

**Total through Phase 3:** about **335–550 hours**.  
**Including Phase 4:** about **455–800 hours**.

The go/no-go decision after Phase 0 should be strict. Do not proceed with a large custom build if either (a) NZX/ASX professional data exceeds the acceptable budget by an order of magnitude, (b) no provider will permit central caching/internal display, or (c) an existing commercial solution proves able to satisfy >80% of weighted requirements at lower three-year TCO.

## Codex-ready implementation specification, vendor questions, risks and conclusions

### Repository structure

```text
fs-market-intelligence/
├─ apps/
│  ├─ web/                       # React + TS + Vite
│  │  ├─ src/components/
│  │  ├─ src/features/charts/
│  │  ├─ src/features/watchlists/
│  │  ├─ src/features/screener/
│  │  ├─ src/features/portfolios/
│  │  └─ src/features/alerts/
│  └─ api/                       # FastAPI
│     ├─ app/main.py
│     ├─ app/api/
│     ├─ app/domain/
│     ├─ app/services/
│     ├─ app/providers/
│     ├─ app/analytics/
│     ├─ app/patterns/
│     └─ app/jobs/
├─ packages/
│  ├─ schemas/                   # OpenAPI/JSON schemas
│  └─ calculation-fixtures/      # golden test vectors
├─ migrations/
├─ tests/
│  ├─ unit/
│  ├─ integration/
│  ├─ contract/
│  └─ e2e/
├─ scripts/
├─ docs/
│  ├─ data-licensing/
│  ├─ provider-mappings/
│  └─ architecture/
├─ config/
│  └─ defaults.example.toml
└─ pyproject.toml
```

### Provider adapter interface

```python
class MarketDataProvider(Protocol):
    name: str

    async def search(self, query: str) -> list[ProviderInstrument]: ...
    async def resolve(self, mapping: ProviderMapping) -> ProviderInstrument: ...

    async def get_quote(
        self, instrument: ProviderInstrument
    ) -> Quote: ...

    async def get_bars(
        self,
        instrument: ProviderInstrument,
        interval: BarInterval,
        start: datetime,
        end: datetime,
    ) -> list[Bar]: ...

    async def get_corporate_actions(
        self,
        instrument: ProviderInstrument,
        start: date,
        end: date,
    ) -> list[CorporateAction]: ...

    async def get_fx(
        self, base: str, quote: str, start: date, end: date
    ) -> list[FxRate]: ...

    def capabilities(self) -> ProviderCapabilities: ...
```

Every response should carry:

```python
source
retrieved_at
source_timestamp
licence_class
is_adjusted
is_delayed
quality_flags
```

### API endpoints

```text
GET  /api/investments
POST /api/investments/import
GET  /api/investments/{id}
GET  /api/investments/{id}/bars
GET  /api/investments/{id}/metrics

GET  /api/watchlists
POST /api/watchlists
PUT  /api/watchlists/{id}

POST /api/compare
POST /api/screen
GET  /api/patterns
POST /api/patterns/recalculate

GET  /api/alerts
POST /api/alerts
GET  /api/alerts/events

GET  /api/funds/{id}/nav
POST /api/funds/import

GET  /api/portfolios
POST /api/portfolios/import
GET  /api/portfolios/{id}/performance

GET  /api/data-quality/issues
POST /api/admin/providers/{name}/refresh
```

### Historical retrieval workflow

```text
1. UI requests 5 years daily bars for FPH.
2. API resolves FS investment ID → provider symbol mapping.
3. Cache checks newest/oldest stored timestamp.
4. Only missing range is requested from licensed provider.
5. Provider response is schema-validated.
6. Split/dividend adjustments are recorded separately.
7. Bars are persisted.
8. Derived weekly/monthly series generated locally.
9. TA metrics recalculated only for affected tail window.
10. Response includes freshness + source + quality status.
```

### Comparison workflow

```text
selected securities
      ↓
load total-return-ready series
      ↓
convert each to NZD (optional)
      ↓
align valuation dates
      ↓
normalise = 100
      ↓
calculate return/risk table
      ↓
render chart + reconciliation metadata
```

### Pattern engine pseudocode

```python
def detect_cup_handle(series, cfg):
    close = smooth(series.close, cfg.smoothing)
    peaks = find_significant_peaks(close, cfg.prominence)
    troughs = find_significant_troughs(close, cfg.prominence)

    candidates = []

    for left_rim, trough, right_rim in ordered_triplets(peaks, troughs):
        if not prior_uptrend(close, left_rim, cfg):
            continue

        depth = 1 - close[trough] / min(close[left_rim], close[right_rim])
        if not cfg.min_cup_depth <= depth <= cfg.max_cup_depth:
            continue

        if not rim_similarity(close[left_rim], close[right_rim], cfg):
            continue

        if not sufficiently_rounded(close[left_rim:right_rim], cfg):
            continue

        handle = find_handle(close, right_rim, cfg)
        if not handle:
            continue

        breakout = find_breakout(close, handle, resistance=close[right_rim], cfg=cfg)

        score = score_candidate(
            trend=prior_trend_score(...),
            rim=rim_score(...),
            depth=depth_score(...),
            roundness=roundness_score(...),
            handle=handle_score(...),
            breakout=breakout_score(...),
            volume=volume_score(...)
        )

        candidates.append(
            Pattern(type="cup_handle",
                    score=score,
                    anchors=[left_rim, trough, right_rim, *handle.anchors],
                    rules=explain_rules(...),
                    breakout=breakout)
        )

    return non_overlapping_best(candidates)
```

### Alert engine

```text
scheduler tick
   ↓
identify due instruments / market
   ↓
refresh only required data
   ↓
reject stale/invalid observations
   ↓
update indicators
   ↓
evaluate alert rules
   ↓
deduplicate by rule+bar
   ↓
persist event
   ├─ in-app
   ├─ Windows toast
   ├─ email
   └─ Teams webhook
```

A rule must never fire from stale/missing data unless explicitly configured. Store both the input bar timestamp and data-source timestamp in the alert event.

If the dashboard machine is powered off, a local alert scheduler cannot operate. Persistent monitoring therefore requires an always-on office host or an authorised cloud process.

### Automated tests

The minimum automated suite should include:

- provider contract tests using recorded sanctioned fixtures;
- split/dividend adjustment golden tests;
- NZD FX conversion tests;
- time-zone/DST tests for NZX/ASX/US/LSE;
- weekend/holiday tests;
- stale-data suppression tests;
- watchlist reconciliation tests;
- duplicate symbol/ISIN tests;
- TWR/MWR and benchmark-return fixtures;
- pattern detector positive/negative synthetic fixtures;
- API rate-limit/backoff tests;
- migration tests;
- Playwright tests for four-chart sync;
- installer upgrade/rollback tests;
- backup restore test.

### Questions to send providers

**Market-data providers**

1. Is Financial Strategies, as a New Zealand financial advice business, classified as professional/commercial?
2. What price applies to 5–10 advisers viewing data internally?
3. Is pricing per organisation, user, device or simultaneous connection?
4. Does the licence permit a central local cache?
5. How long may historical observations be retained after subscription expiry?
6. May derived indicators, returns and pattern results be stored indefinitely?
7. Is internal browser display across the office permitted?
8. Are NZX, ASX, LSE, Euronext/Xetra and US EOD prices included?
9. Which of those require separate professional/display/non-display fees?
10. Is 15/20-minute delayed data cheaper or differently licensed than real time?
11. Are adjusted OHLC, dividends and splits available for NZX/ASX?
12. Which benchmark/index families require separate licences?
13. Please confirm availability for every representative symbol in the attached test universe.
14. Are NZ managed funds such as the five listed examples available?
15. What SLA/data correction process applies to erroneous prices?
16. Is failover/redundant access permitted?
17. Can we use a shared service account or must each adviser be individually entitled?

**TradingView**

1. Can Advanced Charts be licensed for a private internal application used by 5–10 advisers?
2. What fees and attribution apply?
3. May library assets be packaged with an internal Windows installer?
4. May chart settings/drawings be persisted in our own database?
5. Are multiple chart instances and linked symbol/timeframe controls permitted?
6. May Pine logic owned by us be reimplemented externally?
7. Are widgets permitted on an authenticated intranet used professionally?

**Apex**

1. Which Artios/Wealth Administration API scopes are available to Financial Strategies?
2. Is there a read-only client credential?
3. Can the API return holdings, quantities, market values, cash, asset allocation, transactions and historical valuations?
4. Is portfolio performance available or must it be calculated locally?
5. Is there bulk retrieval across adviser clients?
6. What rate limits and sandbox environments apply?
7. Are ISINs and stable internal security IDs returned?
8. May data be cached locally, and for how long?
9. What commercial/integration fees apply?
10. Can OAuth client credentials be restricted by IP/network/read-only scope?

**NZX Wealth Technologies**

1. Does Financial Strategies have access to the documented “extensive API integration capabilities” described publicly? citeturn918975search5
2. Are there REST APIs for holdings, quantities, transactions, cash and valuations?
3. Is management-reporting data export available automatically?
4. Can scheduled CSV/SFTP/API extracts be authorised?
5. What stable security identifiers are present?
6. What authentication model and scopes apply?
7. What integration fees apply?
8. Can a read-only service integration be established without storing adviser portal credentials?

### Key risks and mitigations

| Risk | Severity | Mitigation |
|---|---|---|
| Commercial data rights exceed budget | High | Phase 0 written quotes before engineering commitment |
| NZX/ASX price quality insufficient | High | 30-session representative reconciliation |
| Index licences overlooked | High | Treat indices as separate entitlement class |
| TradingView private-use licence incompatible | High | Default to Lightweight Charts; seek written TV agreement |
| Managed-fund automation inconsistent | Medium | Direct manager files + Disclose + manual fallback |
| Pattern false positives | Medium | Explainable rules, configurable thresholds, no predictive claims |
| Provider outage/change | Medium | Adapter abstraction, cached last-good data, optional failover |
| Corporate-action errors corrupt returns | High | Separate action ledger + reconciliation tests |
| Client privacy exposure in Phase 4 | High | Separate data domain, RBAC, encryption, audit, privacy review |
| Adviser trusts stale prices | High | prominent timestamp/quality/staleness status |
| Scope expansion into “rebuild TradingView” | High | explicit MVP acceptance criteria |
| AI-generated code defects | Medium | code review, test coverage, dependency scanning |
| Multiple advisers create duplicate downloads | Medium | central cache/office backend, subject to licence |
| Ticker/ISIN mapping error | High | identifier history, manual merge review, source-specific mappings |

### Final build-versus-buy recommendation

**Build a focused hybrid internal platform, but only after Phase 0 confirms professional data rights.** Do not build a complete TradingView replacement, and do not make TradingView widgets the application's architectural foundation.

The best practical value comes from owning the pieces that are unique to Financial Strategies: the investment master, approved universe, NZ fund mappings, linked research workspace, cross-asset performance, screening, technical-signal logic, model portfolios, alerts and authorised Apex/NZX Wealth imports. Keep TradingView available for the adviser when its superior drawing/Pine ecosystem is useful.

A pure commercial replacement currently looks less attractive because the adviser-grade products either cost materially more than the stated budget or do not combine NZ managed funds, custodial integration and sophisticated technical analysis. Koyfin Advisor starts at US$209/month, ProRealTime professional at US$312/month, and Stock Rover's adviser tier is also materially above the FS recurring target. citeturn402360search0turn402360search6turn402360search2

**Can this platform realistically be built?**  
Yes. A useful MVP is straightforward, and a substantial Phase 1–3 platform is achievable with a competent internal developer.

**Can it operate within NZ$50/month for commercial use?**  
**Possibly, but not yet verified.** A low-cost EOD feed may fit, but EODHD and Twelve Data both require commercial/professional licensing clarification. Treat NZ$50 as a Phase 0 test threshold. A provisional **NZ$90–150/month** allowance is more realistic until a written sub-NZ$50 quote is obtained. citeturn589494view0turn296742search3turn868481search0

**Which data providers should be used?**  
Request commercial quotes and instrument tests from **EODHD, Twelve Data, Marketstack and Tiingo**. Select one as the primary listed-market/FX feed. Use **direct fund-manager data + Disclose** for NZ managed funds initially; quote Morningstar only if consolidation value justifies the cost. citeturn918975search6turn918975search2

**Which charting technology should be used?**  
**TradingView Lightweight Charts** for the main technical charts, with TA-Lib for indicators and ECharts/Plotly for analytical visualisations. Use Advanced Charts only if TradingView provides explicit private/internal commercial terms. citeturn301923search4turn469404search8turn301923search1

**How much of TradingView can realistically be replicated?**  
Roughly **70–85% of the functionality Financial Strategies actually needs**—multi-chart viewing, linked timeframes, indicators, comparisons, screening, alerts and saved layouts—can be replicated. Reproducing the full drawing toolkit, Pine ecosystem, every chart type, mature layout behaviour and TradingView's breadth of data/screening is not economically sensible.

**How should NZ managed-fund data be obtained?**  
Authorised manager files/APIs first, Disclose for standardised disclosure data, Morningstar as a paid consolidation option, and controlled manual import where no feed exists. Harbour, Milford, Mercer and Simplicity all currently publish relevant fund information directly. citeturn343776search5turn343776search6turn343776search9turn343776search31

**Can Apex and NZX Wealth be integrated through authorised methods?**  
**Apex: yes, clearly feasible**, because official API documentation exists and includes portfolio/investment access using OAuth/OpenID Connect. **NZX Wealth: likely, but vendor confirmation is required**; public material confirms extensive API/data-extract capabilities but does not expose the client endpoint contract. citeturn292234search0turn292234search6turn918975search5

**What should be built first?**  
Investment master → licensed EOD adapter/cache → watchlists → linked multi-chart workspace → performance comparison → basic indicators → data-quality controls → alerts. That sequence validates the entire platform architecture before specialised features.

**How many development hours should be expected?**  
Phase 0: **35–60 h**. MVP: another **110–180 h**. Phase 2–3: another **190–310 h**. A robust non-client platform is therefore approximately **335–550 h total**. Custodial/client integration can take total project effort to **455–800 h**.

**What should not be attempted initially?**  
Do not rebuild Pine Script, reproduce TradingView's full drawing system, ingest every global security, build machine-learning pattern predictions, store custodial usernames/passwords, scrape protected sites, depend on unofficial TradingView APIs, automate trade execution, or import confidential client data before the market-research platform has proven reliable. The initial product should be a **research and monitoring workstation with excellent data provenance and workflow efficiency**, not a trading terminal or client reporting system.