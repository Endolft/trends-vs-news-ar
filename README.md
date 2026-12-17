# trends-vs-news-ar

Data pipeline that compares what people in Argentina search for on Google with
what Argentine news sites publish.

## Question

How closely do Argentine news outlets follow what people are searching for?

## Sources

- SerpApi (Google Trends, Trending Now): daily trending searches.
- BigQuery: Google Trends history and GDELT news.

## How to run it

You need [uv](https://docs.astral.sh/uv/), a SerpApi key and a Google Cloud service
account with BigQuery access.

1. Install the dependencies: `uv sync`
2. Copy `.env.example` to `.env` and fill in the three values.
3. Download the data into `data/raw/`. Days are Argentine days, and every script
   only downloads days that are already over:

   ```bash
   # Trending searches of the last 24 hours (1 SerpApi search). Run daily at 00:00.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi

   # After missed runs: the last 7 days, saved to a separate file.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi --hours 168

   # News (BigQuery). By default it goes up to yesterday.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_news --start 2026-12-01

   # Trends history (BigQuery). By default it goes up to yesterday.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_trends_bq --start 2026-12-01
   ```

   In Airflow, `fetch_news` and `fetch_trends` retry 6 times, every 15 minutes, so
   they wait until about 01:30. On 14 Dec the previous day was already in BigQuery
   at 00:43.

4. Clean the data and save it in `data/staging/<source>/date=YYYY-MM-DD.parquet`,
   one file per source and day:

   ```bash
   # One day. The DAG runs this after the downloads.
   uv run python -m trends_vs_news_ar.transform --day 2026-12-16

   # Several days at once.
   uv run python -m trends_vs_news_ar.transform --from 2026-12-06 --to 2026-12-16
   ```

   It stops without writing anything if a source has no rows for one of the days, or
   if a table does not have the columns and types in `schemas.py`.

To run the tests and the linter, as CI does:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Files already downloaded are not downloaded again. Design decisions are in
[docs/decisions.md](docs/decisions.md).

## Status

In progress.
