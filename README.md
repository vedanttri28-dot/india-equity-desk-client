# India fund desk

A research desk for the managers of Indian equity funds, set up first for transport and logistics funds. It looks for what managements, suppliers and rivals have said that the market has not put together yet, and shows the page each figure comes from.

![Today](docs/home.png)

| Rivals, month by month | A driver and who it touches |
|---|---|
| ![Transport funds against each other](docs/rivals.png) | ![Oil: history, gainers and losers](docs/driver.png) |

![A share: what happened and why](docs/share.png)

## What it answers

- **My day.** Before the open, during the session and after the close: what moved and why, votes to cast, results ahead.
- **My fund.** Any fund, manager or house beside its own benchmark, or a list you type yourself.
- **Decide.** Buy, wait or sell for every company, from six questions with the evidence shown. Gaps between what companies said and what has happened since, with quotes and page numbers.
- **Companies.** What happened, charts from one quarter to thirty years, statements, owners, calls.
- **Rivals.** Only funds of the same category: the whole fund, then the sector, then the share, for every month on file.
- **Market.** Oil, metals, the rupee, war, rules and rain: who gains, who loses, and what past moves of this size did.
- **Library.** Type any word to get articles, filings, and the pages of earnings calls and annual reports that use it.

## Run it

Python 3.12 or newer (tested on 3.14).

    git clone https://github.com/vedanttri28-dot/india-equity-desk-client
    cd india-equity-desk-client
    pip install -r requirements.txt
    streamlit run streamlit_app.py

The first start unpacks the figures into `data/`: about 1.2 GB on disk, and a minute or two.

## How it works

- `web/` is the page itself: plain HTML, CSS and JavaScript with Alpine, no build step.
- `dashboard/` answers the page's questions in Python, from a read-only SQLite database.
- `db/` holds that database, compressed and split into parts.
- `streamlit_app.py` puts the page inside Streamlit and passes questions and answers between the two. `web/bridge.js` is the other half.

With logins in the app's Secrets, nobody sees anything before signing in and each person's lists are kept apart on the server. Without them the app is open and what you type stays in your own browser.

## Where the figures come from

| Figures | Source |
|---|---|
| Portfolios | Each fund house's public monthly portfolio file |
| Scheme benchmarks, returns, NAVs | AMFI |
| Results, announcements, ownership, large deals | NSE filings |
| Daily prices | Yahoo Finance, checked against NSE's daily files |
| Restated ratios and ten-year statements | Screener.in |
| Rates, currencies, commodities | RBI, ECB, Yahoo Finance |

The figures belong to those sources and keep their terms. Check them before you reuse the data, above all for anything commercial.

## Read this before you use a number

- This is a dated copy, not a live feed. Each page says which day its prices are from.
- Fund portfolios are published once a month, with a delay. A holding may have changed since.
- Figures read by a program can be wrong. Pages say which ones are filed, estimated or not checked.
- It is research information only. It is not investment advice, not an offer to buy or sell, and not connected to or endorsed by any fund house, broker or exchange named in it.
