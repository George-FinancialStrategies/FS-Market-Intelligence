# Vendor questions

Source: `docs/research.md`, section "Questions to send providers". Send the same written
questions to every shortlisted provider (EODHD, Twelve Data, Marketstack, Tiingo) and record the
answers in [RIGHTS_MATRIX.md](RIGHTS_MATRIX.md). Do not enable a real provider in production until
its row is complete and the answers permit internal, multi-adviser, cached use.

## Market-data providers

1. Is Financial Strategies, as a New Zealand financial advice business, classified as professional/commercial?
2. What price applies to 5-10 advisers viewing data internally?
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
13. Please confirm availability for every representative symbol in the attached test universe (`config/test-universe.csv`).
14. Are NZ managed funds such as the five listed examples available?
15. What SLA/data correction process applies to erroneous prices?
16. Is failover/redundant access permitted?
17. Can we use a shared service account or must each adviser be individually entitled?

## TradingView

1. Can Advanced Charts be licensed for a private internal application used by 5-10 advisers?
2. What fees and attribution apply?
3. May library assets be packaged with an internal Windows installer?
4. May chart settings/drawings be persisted in our own database?
5. Are multiple chart instances and linked symbol/timeframe controls permitted?
6. May Pine logic owned by us be reimplemented externally?
7. Are widgets permitted on an authenticated intranet used professionally?

## Apex (Phase 4, out of MVP scope)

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

## NZX Wealth Technologies (Phase 4, out of MVP scope)

1. Does Financial Strategies have access to the publicly described "extensive API integration capabilities"?
2. Are there REST APIs for holdings, quantities, transactions, cash and valuations?
3. Is management-reporting data export available automatically?
4. Can scheduled CSV/SFTP/API extracts be authorised?
5. What stable security identifiers are present?
6. What authentication model and scopes apply?
7. What integration fees apply?
8. Can a read-only service integration be established without storing adviser portal credentials?
