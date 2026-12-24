# India fund desk

A research desk for people who run or follow Indian equity funds. Pick any scheme, and every page follows it: its holdings, its own benchmark, its rivals, the companies it owns and what moves them.

![Home page](docs/home.png)

| A fund as a map | A company file |
|---|---|
| ![Fund holdings sized by weight and coloured by move](docs/fund.png) | ![Price chart with averages and levels](docs/company.png) |

![Fund houses](docs/houses.png)

## What it answers

- **My fund.** Am I ahead of my benchmark, and which holdings did it? Where is my risk, and what would a hedge held for a quarter have done?
- **A trade.** The case for and against, what the closest rivals did, and what the trade does to the fund's limits.
- **A company.** Price and chart levels, ten years of statements, who owns it, brokers' published targets (always marked as estimates), and what management said on calls.
- **Rivals.** Each fund house's portfolios month by month, who holds the same things, and how often a scheme beat its benchmark.
- **The market.** World markets, sectors, the supply chain between Indian industries, and what tends to move together.

It covers the NIFTY 500 companies and about 850 schemes from some 50 fund houses. For a few houses only returns are readable, not portfolios. A model runs in the background, and the lists of what to check next follow it.

## Run it

Python 3.12 or newer (tested on 3.14).

    git clone https://github.com/vedanttri28-dot/india-equity-desk-client
    cd india-equity-desk-client
    pip install -r requirements.txt
    streamlit run streamlit_app.py

The first start unpacks the figures into `data/`: about 1.2 GB on disk, and a minute or two.

## How it works

- `web/` is the page itself: plain HTML, CSS and JavaScript with [Alpine](https://alpinejs.dev), no build step.
- `dashboard/` answers the page's questions in Python, from a read-only SQLite database.
- `db/` holds that database, compressed and split into parts.
- `streamlit_app.py` puts the page inside Streamlit and passes questions and answers between the two. `web/bridge.js` is the other half.

Portfolios, notes and followed funds that you type stay in your own browser.

## Where the figures come from

| Figures | Source |
|---|---|
| Portfolios | Each fund house's public monthly portfolio file |
| Scheme benchmarks, returns, NAVs | AMFI |
| Results, announcements, ownership, large deals | NSE filings |
| Daily prices | Yahoo Finance, checked against NSE's daily files |
| Restated ratios and ten-year statements | Screener.in |
| Links between industries | MoSPI Supply and Use Tables, 2023-24 |
| Rates, currencies, commodities | RBI, ECB, Yahoo Finance |

The figures belong to those sources and keep their terms. Check them before you reuse the data, above all for anything commercial.

## Read this before you use a number

- This is a dated copy, not a live feed. The date of the newest price is at the top left of every page.
- Fund portfolios are published once a month, with a delay. A holding may have changed since.
- Figures read by a program can be wrong. Pages say which ones are filed, estimated or not checked.
- It is research information only. It is not investment advice, not an offer to buy or sell, and not connected to or endorsed by any fund house, broker or exchange named in it.
