# trends-vs-news-ar

Data pipeline that compares what people in Argentina search for on Google with
what Argentine news sites publish.

## Question

How closely do Argentine news outlets follow what people are searching for?

## Sources

- SerpApi (Google Trends, Trending Now): daily trending searches.
- BigQuery: Google Trends history and GDELT news.

## How to run it

You need [uv](https://docs.astral.sh/uv/), a SerpApi key, a Google Cloud service
account with BigQuery access and a Redshift user that can create tables in its schema.

1. Install the dependencies: `uv sync`
2. Copy `.env.example` to `.env` and fill in the values (SerpApi, BigQuery and Redshift).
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
   they wait until about 01:30. In two checks the previous day was already in
   BigQuery at 00:43 (14 Dec) and at 00:27 (17 Dec).

4. Create the tables and load the raw files into Redshift. `data/raw/` is only where
   the downloads land; the raw tables are what the rest of the pipeline reads. Files
   already loaded are skipped, so it can run any number of times:

   ```bash
   uv run --env-file .env python -m trends_vs_news_ar.warehouse                       # create the tables
   uv run --env-file .env python -m trends_vs_news_ar.load_raw                        # every pending file
   uv run --env-file .env python -m trends_vs_news_ar.load_raw --before 2026-12-01    # only older files
   uv run --env-file .env python -m trends_vs_news_ar.load_raw --only 2026-12-19.json # one file
   ```

   The date of a CSV is the end date in its name; the date of a SerpApi file is the
   date in its name.

5. Clean the raw tables and save the result in
   `data/staging/<source>/date=YYYY-MM-DD.parquet`, one file per source and day:

   ```bash
   # One day. The DAG runs this after load_raw.
   uv run --env-file .env python -m trends_vs_news_ar.transform --day 2026-12-16

   # Several days at once.
   uv run --env-file .env python -m trends_vs_news_ar.transform --from 2026-12-06 --to 2026-12-16
   ```

   It stops without writing anything if a source has no rows for one of the days, or
   if a table does not have the columns and types in `schemas.py`.

6. Load the staging into the silver tables in Redshift. Each day is deleted and
   inserted again, so it can be loaded twice:

   ```bash
   uv run --env-file .env python -m trends_vs_news_ar.load --day 2026-12-16
   uv run --env-file .env python -m trends_vs_news_ar.load --from 2026-11-06 --to 2026-12-16
   ```

   With `--day` it fails if a staging file is missing; with `--from`/`--to` it loads
   the days it finds.

7. Build the gold tables from silver, in Redshift. Each day is deleted and built again:

   ```bash
   uv run --env-file .env python -m trends_vs_news_ar.build_gold --day 2026-12-16
   uv run --env-file .env python -m trends_vs_news_ar.build_gold --from 2026-11-06 --to 2026-12-16
   ```

   With `--day` it fails if silver has no news or trends rows for that day; with
   `--from`/`--to` it skips those days and prints them. The SQL is in
   `sql/build_gold.sql`.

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

## How the data flows

| Layer   | Where                                                                    | What it holds                                       |
| ------- | ------------------------------------------------------------------------ | --------------------------------------------------- |
| landing | `data/raw/` (files, not in Git)                                          | What each source returned, as downloaded            |
| raw     | Redshift: `raw_news`, `raw_google_trends`, `raw_serpapi`                 | The same files, unmodified; the pipeline reads them |
| staging | `data/staging/<source>/date=YYYY-MM-DD.parquet`                          | Clean data, one file per source and day             |
| silver  | Redshift: `silver_news`, `silver_google_trends`, `silver_serpapi_trends` | The staging, loaded day by day                      |

## Run it with Docker (Airflow)

1. Create `.env` as in the steps above. `GOOGLE_APPLICATION_CREDENTIALS` must be the path
   of the service-account JSON on your machine; it is mounted read-only into the container.
2. Start everything: `docker compose up --build -d`
3. Open Airflow at http://localhost:8080 and unpause the
   `daily_ingest` DAG.
4. Stop it with `docker compose down`. Do not add `-v`: it deletes the volume with
   Airflow's metadata.

Rebuild with `--build` after changing anything in `src/`: the code is copied into the
image, while `dags/` is mounted and picked up right away.

### The `daily_ingest` DAG

It runs every day at 00:00 (Argentina time) and processes the day that just ended.
Airflow has to be up at that time.

```
create_tables >> [fetch_serpapi, fetch_news, fetch_trends] >> load_raw >> stage_day >> load_day >> build_gold
```

| Task                         | What it does                                                  |
| ---------------------------- | ------------------------------------------------------------- |
| `create_tables`              | Creates the raw, silver and gold tables if they do not exist  |
| `fetch_serpapi`              | Downloads the last 24 hours of trending searches              |
| `fetch_news`, `fetch_trends` | Download that day from BigQuery (6 retries, 15 minutes apart) |
| `load_raw`                   | Loads the raw files not yet in Redshift, as they are          |
| `stage_day`                  | Cleans the day from the raw tables and writes its staging     |
| `load_day`                   | Deletes that day in Redshift and inserts it again             |
| `build_gold`                 | Builds that day in the gold tables from silver                |

`catchup=False` and `max_active_runs=1`: only the latest missed run is created, one
run at a time. Every task can run twice for the same day without duplicating data.
`create_tables` comes first, so if Redshift is down nothing is downloaded that day.

### Backfill and failed runs

- To process past days, use **Backfill** in the Airflow UI (earliest day: 2026-12-06,
  the DAG's `start_date`). Choose _All runs_ to run days that already have a run again.
  `fetch_serpapi` ignores the day and always downloads the last 24 hours.
- If a run fails, fix the cause and clear the failed task in the UI. SerpApi only goes
  back 7 days (`--hours 168`); news and trends can be downloaded again at any time.
  After a manual download, run `load_raw` before `transform`: the staging is built
  from the raw tables, not from `data/raw/`.

## What each file does

| File                               | What it does                                                              |
| ---------------------------------- | ------------------------------------------------------------------------- |
| `fetch_serpapi.py`                 | Downloads trending searches from SerpApi                                  |
| `fetch_news.py`                    | Downloads news from GDELT in BigQuery                                     |
| `fetch_trends_bq.py`               | Downloads the Google Trends top terms from BigQuery                       |
| `transform.py`                     | Cleans the raw data and writes the staging files                          |
| `load_raw.py`                      | Loads the raw files into Redshift, unmodified, once per file              |
| `load.py`                          | Loads staging days into Redshift (delete the day, insert it again)        |
| `warehouse.py`                     | Redshift connection, table definitions and batched inserts                |
| `build_gold.py`                    | Builds the gold tables of a day from silver, inside Redshift              |
| `sql/build_gold.sql`               | The SQL of the gold tables                                                |
| `schemas.py`                       | Columns and types of every staging table                                  |
| `paths.py`                         | Folders used by the project                                               |
| `bq.py`                            | BigQuery client and arguments shared by the fetch scripts                 |
| `storage.py`                       | Writes files through a `.tmp` file, so a crash never leaves half a file   |
| `staging.py`                       | Cleaning steps for each source and the days a SerpApi trend belongs to    |
| `initial_load.py`                  | Reads and merges all raw downloads; `transform` uses its functions        |
| `dags/daily_ingest.py`             | The Airflow DAG                                                           |
| `Dockerfile`, `docker-compose.yml` | Airflow and its database, with the project in its own virtual environment |
