# BTC Miner Context

[Open the dashboard](https://aikeluargalee-tech.github.io/btc-miner-context/) · [Check the latest run](https://github.com/aikeluargalee-tech/btc-miner-context/actions/workflows/publish.yml) · [Build health](https://aikeluargalee-tech.github.io/btc-miner-context/miner_context.json)

A personal research dashboard for Bitcoin miner economics, wallet activity, company disclosures and Binance BTC/USDT spot conditions. The Python collector has no third-party runtime dependencies. There are no exchange credentials, trading functions or price targets.

## Reading the page

1. Check the build time, the UTC date for mining data and the closing time of the price window. A stale build loses its assessment. The last figures remain visible for reference.
2. Review whether the value of newly issued BTC, revenue per unit of computing power and network hashrate are low relative to their own histories. These measures share inputs and should be read together.
3. Compare tagged wallet outflows with the previous 30 days. Check reserve changes over seven and 30 days. Pool payouts, custody changes and relabeling can all move these numbers.
4. Switch the transfer profile between MYT and UTC. Compare weekly peaks and the four-hour price observations. No source here identifies when a miner executed an exchange trade.
5. Use the issuer links to verify sales. Bitcoin sold from inventory can exceed production. Option exercises, basis trades, collateral movements and loan settlements have different implications for spot supply.

## Measures and limits

| Measure | Calculation |
|---|---|
| Puell Multiple | USD issuance divided by the trailing 365-day average inclusive of the observation. Excludes fees. A 0.50 reading describes low issuance value. It cannot establish a bottom. |
| Estimated hashprice | Daily (issuance BTC + fees BTC) × USD price / average network PH/s. Gross income before power, equipment and financing costs. |
| Hashrate | Coin Metrics TH/s converted to EH/s, comparing the 30-day and 60-day means. |
| Difficulty | Latest complete adjustment compared with the previous adjustment, checked against block heights and the reported factor. |
| Wallet activity | Heuristic miner and pool labels. Net change equals inflow less outflow. Outflow ratio uses the previous 30 complete days, excluding the focal day. Destinations and executions are unknown. |
| Spot | Only fully closed Binance hourly bars, aligned to the most recent 4h UTC boundary. Taker delta equals twice taker buy volume less total volume in BTC. The reference low covers seven days preceding the latest 24 hours. |
| Sales | Selected historical disclosures. Blanks are unknown. Unsplit is the amount without a separate method breakdown. No extrapolation to the whole industry. |

The overview describes revenue pressure when the seven-day mean Puell is below one and seven-day mean hashprice is below its 30-day mean. It mentions lower hashrate if the 30-day average is below the 60-day average. When all comparisons meet or exceed the reference the overview reports stable conditions. Otherwise it reports a mixed picture. The logic is descriptive and has no calibrated probability of a price move.

### Hourly study

The window uses 28 complete UTC days for the clock and four successive seven-day blocks for the weekly peaks. Each of 8,064 five-minute buckets must be present exactly once. Each daily sum must reconcile with the daily series. MYT is UTC+8.

The first week initializes the baseline. A large transfer hour is at least twice the previous seven same-hour median and at least the nearest-rank 90th percentile over the preceding 168 hours. Zero baselines are skipped. These are research choices. They are independent of future returns.

For an event hour starting at t, the return runs from the open at t+1 hour to the close at t+5 hours. Only completed windows inside the sample qualify. Take the first event and skip other events whose returns would overlap. For each event, compute the median of all nonqualifying eligible hours with the same clock hour across the sample. Display the median of these comparison medians only with full matching. Control windows may overlap or be reused. This short retrospective study cannot establish causation, trade execution, independence, statistical significance or out-of-sample performance.

## Local use

Python 3.11 or newer, with internet access for collection.

~~~sh
python -m unittest discover -v
python miner.py
python -m http.server 8000 --directory public --bind 127.0.0.1
~~~

Open [the local page](http://127.0.0.1:8000/) or open the generated HTML directly. Run the collector again to refresh. Tests use synthetic inputs. An optional browser smoke test runs with an existing Chrome installation via `python check_layout.py`.

## Automation and data quality

GitHub Pages uses **GitHub Actions** as its source. The workflow runs on pushes to main, manual dispatch and at minute 37 every four hours UTC. This is 00:37, 04:37, 08:37, 12:37, 16:37 and 20:37 in Malaysia. [Scheduled runs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) can run late or be skipped. On an inactive public repository GitHub may disable schedules after 60 days. Check Actions if the page expires.

- The site publishes only the generated HTML and a health record. No raw feeds or daily commits. The health JSON contains availability, UTC times, and validation errors. Current confirmed sales remain null. Check status and expiry before using it.
- The combined assessment needs current network, difficulty, wallet and spot inputs. A missing source suppresses the dependent assessment or panel. A source outage can publish a visibly incomplete page. A failed code or browser test prevents deployment.
- The browser checks expiry on load, when the page becomes visible and every 30 seconds. The cutoff is the earliest of six hours after collection, six hours after the spot close and 30 hours after the mining day ends. A future build time beyond five minutes also invalidates the summary. Reload to see a newer deployment.
- The filing watch checks the public [Aries filing index](https://landingpage.aries.com/us/en/stocks/CLSK/filings) for the latest 8-K, 10-K, 10-Q, 6-K, 20-F or selected amendments by issuer. It validates the issuer CIK, SEC domain, accession, form and date before constructing an EDGAR link. The index can lag. To query SEC submissions first, set the optional Actions secret `SEC_USER_AGENT` to an identifying contact in the [SEC recommended format](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data). If direct access fails, the index remains available. The chosen source appears on each result. The secret value is never published.
- Review the original report before editing `sales.json`. Record the exact date range and public release date. Use null for undisclosed categories. Do not count collateral or loans as sales. Different periods may overlap. This file is curated by hand and the SEC watch never marks new filings as sales automatically.

## Data credits

- [Coin Metrics Community](https://community.coinmetrics.io/) for daily BTC issuance, fees, price, hashrate and block count.
- [mempool.space](https://mempool.space/mining) for difficulty history.
- [Data: Kote Charts — kotecharts.com](https://kotecharts.com/c/miner-flows) for miner and pool wallet estimates through the [MCP service](https://kotecharts.com/mcp). The underlying data is subject to the [Kote Charts non-commercial terms](https://kotecharts.com/license). No raw history is mirrored. Commercial uses require separate permission.
- [Binance public spot market data](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints) for BTCUSDT hourly bars.
- [SEC EDGAR](https://www.sec.gov/edgar/search/) and issuer reports linked individually in the sales table.

This dashboard is intended for personal, non-commercial research. Data providers retain their respective rights.
