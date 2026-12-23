# Design decisions

A short record of the main decisions in the project and why they were made.
Figures come from tests run between 8 and 17 December 2026.

## 1. News comes from GDELT, through BigQuery

- **Context:** the project needs Argentine news without choosing topics in advance, so it
  can be compared with what people search for.
- **Decision:** use GDELT, a public database that records news from around the world, and
  keep only the outlets it classifies as Argentine.
- **Why:** in a test on a single day (7 December) it returned 5,076 articles from 127
  outlets across the country. It also has full history and does not force filtering by
  topic.
- **Alternatives tested and discarded:**
  - A news search service (SerpApi's Google News): dates only work if a search term is
    given, and that term decides the topic. Filtering by outlet ignored the date, and
    searching by date alone returned nothing. It also returns at most 100 results per
    search, and the free plan allows 250 searches per month.
  - GDELT's own search service: it rejected the first request for exceeding its usage
    limit, and it only covers the last 3 months.
  - A fixed list of 6 large newspapers: too narrow and chosen by hand.
- **Consequences:**
  - These are the articles GDELT managed to capture, not everything that was published,
    and its list of outlets may be incomplete.
  - Titles come with encoding errors (for example `&#xE1;` instead of `á`), which are
    fixed when the data is cleaned.

## 2. Trends come from two sources, stored separately

- **Context:** the project needs a daily list of what Argentines search for, with enough
  history to compare weeks and without choosing topics in advance.
- **Decision:**
  - **SerpApi** provides the current trends: about 140 start each day, each with its start
    time, search volume and category. It only looks back 7 days.
  - **Google's public trends dataset** provides the history: about 25 searches per day
    (21 to 36 distinct terms in practice), with no volume or category, and only for the
    last several weeks. Each day has to be saved before it expires.
- **Why:** neither source alone covers both the history and the detail.
- **Alternatives:** Google Trends by term. Its values are relative (0 to 100) and change
  with the requested range, which makes it impossible to load data day by day.
- **Consequences:**
  - The two sources cannot be compared row by row, so they are stored separately and
    never mixed.
  - A SerpApi day has more rows than trends that start on it (164 to 252 between 6 and
    16 December), because trends still alive from earlier days also count (see 5).
  - Open question: `mejor_puesto` can repeat between different terms of the same day
    (2 of 41 days so far). It is not yet clear why.

## 3. Raw data is never modified, and every download can be safely repeated

- **Context:** part of the data cannot be downloaded again after a few days. In addition,
  exporting from the BigQuery web console silently lost rows: a 33-day export had 35,947
  lines, against about 6,000 per day in a short export, and a whole day was missing.
- **Decision:**
  - Data moves through layers: downloads land in `data/raw` → copied unmodified to
    the raw tables in Redshift, which the pipeline reads → clean, one file per source
    and day (`staging`) → silver and gold in the warehouse (see 8).
  - News is downloaded with a script in 5-day chunks, with a cost limit per query. If a
    chunk already exists it is skipped, so an interrupted run resumes where it left off.
  - News days are Argentine days, and a day is only downloaded once it has ended (see 4).
  - SerpApi downloads are never overwritten: the daily run and the catch-up runs save
    separate files, and all of them are joined before cleaning. If a run is missed, a
    later run with `hours=168` fills the gap.
- **Why:** if the cleaning has a bug, it is repeated from the raw data. Running the same
  day twice never duplicates data or spends a search.
- **Consequences:**
  - Downloading the news history stayed within Google's monthly free usage.
  - If the pipeline stops for more than 7 days, the SerpApi data for those days is lost.
  - The raw files are not in Git. The raw tables in Redshift hold a copy of every raw
    file, which matters for SerpApi: its history cannot be downloaded again after 7
    days (see 8).
  - To build one day, `transform --day` reads all the raw tables, so a day and the
    history are built the same way. In Airflow, `stage_day` takes about 10 seconds
    reading the raw tables (9.6 to 11.0 seconds on 19 December), against 1 to 3
    seconds when it read the files. A possible improvement, not made: read only the
    files that cover that day.

## 4. The pipeline runs daily, after the Argentine day ends

- **Context:** SerpApi takes no date: it only returns the trends of the last 4, 24, 48 or
  168 hours, counted back from the request. GDELT stores times in UTC, so an Argentine day
  spans two UTC days and ends at 03:00 UTC of the next one.
- **Decision:**
  - The daily run starts at 00:00 Argentina time and processes the day that just ended.
  - SerpApi is requested with `hours=24` in the daily run, and with `hours=168` in
    manual or catch-up runs.
  - The news task waits, with retries, until BigQuery has the news up to 03:00 UTC.
  - The Google trends task also downloads the day that just ended, and retries until
    that day is in BigQuery. Both tasks retry 6 times, every 15 minutes.
  - The staging of a day fails if a source has no rows for it. The DAG turns red that
    same day, and nothing half-done is loaded into the warehouse.
- **Why:** at 00:00 the last 24 hours are exactly the day that just ended, and a day is
  only processed once it is complete.
- **Consequences:**
  - A run that starts late leaves out the first minutes of the day, which only a catch-up
    run with `hours=168` recovers.
  - The news of a day are ready a few minutes after midnight, not at 00:00: GDELT loads
    its data every 15 minutes, and in the tests it arrived about a minute later.
  - The Google trends of a day appear in BigQuery shortly after midnight: in two checks,
    at 00:43 on 14 December and at 00:27 on 17 December. Two checks do not make a rule,
    which is what the retries are for.

## 5. A SerpApi trend counts on every day it was alive

- **Context:** each trend has a start and, once it is over, an end. Many last more than
  one day. A download only lists the trends of its window, with their figures at the
  time of the download.
- **Decision:**
  - A trend belongs to a day if it started before the day ended and had not ended
    before the day started. Active trends have no end yet. It gets one row per day.
  - A download only fills the Argentine days that ended inside its window.
  - When two downloads cover the same day, the newest one is kept. Order comes from the
    download time in the JSON, not from the file name.
  - Each day is saved to its own file in `data/staging/serpapi/`.
- **Why:** a trend that goes past midnight was part of what people searched on both
  days. Counting it only on its start day would hide it from the second one.
- **Consequences:**
  - `search_volume`, `active` and `end` are those at the time of the download, not those
    of the day. In a 168-hour download, an old day can show a volume reached days later.
  - The first day of a window is partial when the window does not start at 00:00. The
    168-hour download of 12 December at 20:04 (Argentina) covers 5 December only from
    20:04 on. Nothing in the data marks that day as partial yet. It is kept because it
    may be the only data for that day, and a test checks that it does not remove trends
    from a complete download of the same day. In the daily run, the gap is only the
    first seconds of the day.

## 6. The silver tables in Redshift

- **Context:** the staging has to reach the warehouse, a Redshift that only accepts
  SQL connections: there is no S3 bucket or IAM role to load files from.
- **Decision:**
  - Three tables: `silver_news`, `silver_google_trends` and `silver_serpapi_trends`.
    Timestamps are UTC; the day columns (`date`, `refresh_date`, `start_date`) are the
    Argentine day. The local-time columns of the staging are not stored.
  - `categories` is stored as JSON text. `end_utc` and `duration_minutes` stay empty
    while a trend is active. Every table has `loaded_at`, filled by Redshift.
  - `VARCHAR` lengths count bytes, not characters. They come from the longest values
    in the staging from 6 November to 16 December, with margin: title 1,643 bytes →
    4,096; url 255 → 1,024; query 103, term 67 and outlet 26 → 256; categories 66 →
    1,024. A longer value makes the load fail instead of being cut.
  - Each table is sorted by its day column (`SORTKEY`), since loads and queries go by
    day.
  - Rows go in with `INSERT`, in batches of 1,000. `COPY` would be faster, but it reads
    from S3.
  - Each run deletes its days and inserts them again, in a single transaction.
  - The DAG creates the tables before downloading anything.
  - Silver has no SQL file. It is built in Python and loaded as it is; the only SQL is
    the `DELETE` and the `INSERT`. The SQL transformations start at gold.
- **Why:** Redshift does not enforce primary keys, so deleting the day first is what
  keeps a day from being loaded twice. With one transaction, a failed load leaves the
  tables as they were.
- **Consequences:**
  - `CREATE TABLE IF NOT EXISTS` does not change an existing table: a new column or
    type has to be changed by hand. Replacing `in_serpapi` with `term_source` in
    `gold_trend_coverage` (see 7) needs a manual `DROP TABLE` of that table before
    `create_tables` and a rebuild of every day with `build_gold`.
  - If Redshift is down, `create_tables` fails and nothing is downloaded that day.
    Recovery is manual: `fetch_serpapi --hours 168` within 7 days, then `load_raw`
    before `transform`; news and trends can be downloaded again at any time.

## 7. The gold tables are built inside Redshift with SQL

- **Context:** the comparison needs, for each day, the trends with their detail, and
  how much each outlet wrote about each trend. Silver is already in Redshift.
- **Decision:**
  - Two tables, built by `sql/build_gold.sql` one day at a time. Each run deletes its
    days from both and builds them again, in one transaction, as in silver.
  - `gold_trend_coverage` is wide. Grain: one row per term, outlet and day, including
    zeros. The outlets are those with at least one article that day in
    `silver_news`.
  - The terms of a day depend on whether SerpApi has complete data that day: rows for
    the day, and not the first day in silver, which is always partial (see 5). The
    rule does not depend on a date written in the code.
    - With complete SerpApi data, the terms are all the SerpApi queries of the day,
      and `term` is the query text. BigQuery does not decide which terms enter: it
      only gives `trend_rank` when its term has the same normalized text, and the
      rank is empty otherwise.
    - Without it (before 5 December, and the partial 5 December), the terms are the
      Google trends terms of the day, with their rank, and the SerpApi columns are
      empty.
  - `term_source` says which list a row comes from: `serpapi` or `bigquery`.
  - Each coverage row has the term's columns (`trend_rank`, and from SerpApi `active`,
    `search_volume`, `increase_percentage`, `categories`, `start_utc`, `end_utc` and
    `duration_minutes`), the articles of the outlet about the term
    (`notes_about_term`) and the outlet's total articles that day
    (`total_outlet_notes_day`).
  - `gold_outlet_daily`. Grain: one row per outlet and day, for the outlets with news
    that day. `total_notes` is the outlet's articles that day, the same number as
    `total_outlet_notes_day` in the coverage table. `notes_with_trend` is the number
    of distinct articles (by url) whose title contains at least one term of the day;
    an article that matches two terms counts once, and an outlet with no matches
    gets 0.
  - A SerpApi query can appear more than once in a day, so only one is kept per
    normalized text: highest volume first, then the latest start, then the query
    (`ROW_NUMBER()` in the SQL; an empty volume goes last). The rank comes in through
    a `LEFT JOIN` on the normalized text, keeping the best rank when two Google terms
    normalize the same. The join never adds rows: there is one row per day, term and
    outlet, and the result is always the same.
  - `gold_outlet_daily` takes its terms from the coverage rows of the day, built just
    before in the same transaction, so both tables always use the same term list.
  - A title is about a term when it contains the whole term as separate words. Both
    are normalized the same way: lowercase, accents removed (`áéíóúüñàâãçèêìòôõù`),
    and every other character turned into a space. A term that is left empty matches
    nothing.
  - Same day only: the news of a day are compared with the trends of that day.
  - Gold is stored as tables, not views. Each day is computed once, when it is built,
    and every reader gets the same stored result. The cost is that a day can be out
    of date until it is built again, which is fine for a daily pipeline.
- **Why:**
  - The data is already in Redshift, and gold only needs joins and counts.
  - The table is wide so the main questions need no joins: how many outlets covered
    a term (rows with `notes_about_term` above zero), and how coverage relates to
    the rank, volume, duration or category of the term.
  - `gold_outlet_daily` answers which share of an outlet's articles follows the
    trends of the day (`notes_with_trend` / `total_notes`). It cannot come from the
    coverage table, because there an article about two terms counts twice.
  - SerpApi defines the terms when it can because it lists many more trends per day
    (about 140 start each day, against 21 to 36 Google terms, see 2), with volume,
    category and duration. Taking only the Google terms threw away every SerpApi
    trend that Google does not list.
  - The Google trends list is still used before that because it has the longest
    history, and it adds its rank when a term is in both.
  - The two trend sources mostly share their terms: from 6 to 11 December, 129 of
    143 Google trends terms appear in SerpApi when compared in lowercase only, and
    130 with the full normalization. From 6 to 16 December, 245 of 275 Google
    term-days (89%) were found in SerpApi, so most Google terms keep a row.
  - An outlet that wrote nothing about a trend is a result. Without a row with zero,
    it could not be told apart from missing data. The total lets outlets of different
    sizes be compared.
  - Whole words keep "paro" from matching "parodia".
- **Consequences:**
  - The term columns (rank, volume, increase, categories, times, duration) repeat on
    every outlet row of the term. They must not be summed across outlets: take them
    once per term and day.
  - An outlet only appears on a day if GDELT captured at least one of its articles
    that day. A zero can also mean that GDELT missed the outlet's articles about the
    term.
  - An article about two terms counts for both in `notes_about_term`, so the sum
    over the terms of a day can be larger than the outlet's total. Use
    `notes_with_trend` to count articles once.
  - The two periods use different term universes: up to 5 December the Google
    terms, from 6 December the SerpApi ones, which are more and include smaller
    trends. Shares and counts before and after the change are not directly
    comparable; filter by `term_source` for a like-for-like series.
  - From 6 December, a Google term that SerpApi does not list has no row (30 of 275
    term-days from 6 to 16 December), and a SerpApi term that Google does not list
    has an empty `trend_rank`.
  - The SerpApi columns only have data from 6 December 2026. Before that day they
    are empty.
  - Football matches are written with a hyphen in the trends ("arsenal - bournemouth"),
    while titles usually say "vs" or name one team, so they rarely match.
  - Terms are taken as they come from SerpApi, and they are not filtered. Some are
    ordinary words: "a" matched 1,214 articles on 6 December and "como" matched 372
    on 9 December, because the match is by whole word in the title. This is why 6
    December shows 38.4% of articles with a trend, far above the rest of the series
    (11.9% to 23.0%). Other common words, such as "paso" or "casa", can also match
    articles that are about something else. The counts of those days are too high;
    a semantic filter, for example with a language model, would fix it and is left
    as future work.
  - Broad terms such as "discapacidad", "chile" or "el niño" also match titles that
    are about something else, so their counts are too high. Terms written another way
    in the titles (plurals, nicknames) are missed.
  - `trend_rank` comes from `mejor_puesto`, which can tie between terms of the same
    day, and a day can have up to 36 Google terms (see 2).
  - News about a trend published the next day is not counted.
  - `mejor_puesto` and `regiones` keep their Spanish names in silver: they are the
    names given in the download query, kept through raw and staging. Renaming them
    means recreating the silver tables, since `CREATE TABLE IF NOT EXISTS` does not
    change existing ones. Gold uses English names.

## 8. The raw layer in Redshift

- **Context:** the raw files only lived on one machine, outside Git. The warehouse
  should also hold the data exactly as it was received.
- **Decision:**
  - Three tables: `raw_news`, `raw_google_trends` and `raw_serpapi`. They hold the
    files unmodified, plus `source_file` (the file name, never a path) and
    `loaded_at`. Titles keep their HTML entities undecoded (`&#xF3;` instead of `ó`),
    dates stay as text and empty fields are NULL.
  - SerpApi goes in as one row per file, with the whole JSON in a `SUPER` column.
  - A file is loaded if its name is not in its table yet. The tables are sorted by
    `source_file`. A run loads every pending file in one transaction; `--before`
    limits it to older files.
  - The raw tables are the source of the pipeline: `transform` reads them, not
    `data/raw`. `data/raw` is the landing zone where the downloads are written
    before `load_raw` copies them.
  - In the DAG, `load_raw` runs after the downloads and before `stage_day`.
- **Why:**
  - The raw tables hold a copy of every raw file. The SerpApi history cannot be
    downloaded again after 7 days, and the files are not in Git.
  - Raw files never change once written, so the name is enough to know a file is
    loaded, and a missed day is picked up by the next run.
  - The SerpApi JSON is nested (categories, related queries), and `SUPER` keeps it
    whole and still lets SQL read it.
- **Consequences:**
  - The same news or trend can appear in two files whose dates overlap. Raw keeps
    both; staging removes the duplicates.
  - The news files are cut in two ways. The early ones, up to 11 December, and the
    12–13 December file start at 00:00 UTC and cover UTC days. The daily ones cover
    Argentine days, from 03:00 UTC to 02:45 UTC of the next day. Staging assigns the
    Argentine day after reading all the raw data, so the cut does not matter. Raw
    also has news of 5 November (Argentine day), which staging drops.
  - A file replaced by hand is not loaded again. Its rows have to be deleted first.
  - When the same trend is in two files with different values, staging keeps the
    one from the file that covers fewer days, then the one with the latest name. The
    download time of a CSV is not stored; with the current data this rule keeps the
    newest download (12 and 13 December, downloaded again on 17 December), and the
    staging is the same as when it was built from the files.
  - `transform` now needs Redshift. If Redshift is down, no staging is built.
  - SerpApi files from 87 KB to 794 KB load without problems, and reading them back
    gives the same JSON. The 65,535-byte limit of Redshift applies to each text
    value inside the JSON, not to the whole document.
  - The first `load_raw` run in Airflow took 41 seconds; runs with one day or
    nothing pending take 2 to 3 seconds.
  - Two `load_raw` runs at the same time are not protected: both can see a file as
    pending and load it twice. In the DAG, `max_active_runs=1` prevents it; a manual
    run while the DAG is running does not.
- **What each layer does:**

  | From → to          | Done by            | What changes                                                                                                  |
  | ------------------ | ------------------ | ------------------------------------------------------------------------------------------------------------- |
  | files → raw tables | `load_raw`         | Empty fields become NULL; SerpApi JSON becomes `SUPER`. Adds `source_file` and `loaded_at`.                   |
  | raw → staging      | `transform`        | Duplicates removed, titles decoded, Argentine days, one row per day a SerpApi trend was alive, types checked. |
  | staging → silver   | `load`             | Timestamps in UTC, `categories` as JSON text, local-time columns left out.                                    |
  | silver → gold      | `build_gold` (SQL) | One row per term, outlet and day with the term's SerpApi detail, and one per outlet and day.                  |

## 9. How Airflow runs the pipeline

- **Decision:**
  - Every task is a `BashOperator` that runs a module with the project's own virtual
    environment (`/opt/project/.venv`), separate from Airflow's.
  - Credentials come from `.env` through `env_file` in `docker-compose.yml`; the
    Google service-account file is mounted read-only.
  - `catchup=False` and `max_active_runs=1`: only the latest missed run is created,
    and runs never overlap.
  - `start_date` is 6 December 2026, the first day with all three sources.
  - `create_tables` runs first. If Redshift is down, nothing is downloaded that day
    (see 6).
  - The SerpApi window comes from the Airflow Variable `serpapi_hours`, 24 if it is
    not set. It is read when the task runs (a Jinja template), not when the DAG
    file is parsed, so changing it needs no restart and costs no database query
    on every parse.
  - Retries: 3, every 5 minutes, by default; 6, every 15 minutes, for `fetch_news`
    and `fetch_trends`, which wait for BigQuery (see 4).
  - The web login (`airflow` / `airflow`) is a local default, and the port is bound
    to `127.0.0.1`, so only this computer can reach it.
- **Why:** each task runs the same command as a manual run, so a day can be
  recovered by hand step by step, and Airflow's own packages never mix with the
  project's.

## 10. The layers: load the raw data first, then transform it

| Layer         | Where                    | Written by                                       | Why it exists                                                                                                                          |
| ------------- | ------------------------ | ------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------- |
| Landing files | `data/raw/`              | `fetch_serpapi`, `fetch_news`, `fetch_trends_bq` | A download costs SerpApi quota or BigQuery bytes. If a load fails, the file is kept and the load is retried without downloading again. |
| Raw tables    | Redshift `raw_*`         | `load_raw`                                       | The files, unmodified, in the warehouse. The pipeline reads them (see 8).                                                              |
| Staging       | `data/staging/`, Parquet | `transform`                                      | Clean data, one file per source and day, typed and checked against `schemas.py`.                                                       |
| Silver        | Redshift `silver_*`      | `load`                                           | The staging in the warehouse, day by day (see 6).                                                                                      |
| Gold          | Redshift `gold_*`        | `build_gold` (SQL)                               | The tables the comparison is made from (see 7).                                                                                        |

- The raw data is loaded into Redshift first and transformed afterwards: layered ELT.
- From raw to silver the transformation is Python (pandas) with a Parquet file in
  between: `transform` reads the raw tables, cleans them and writes the staging, and
  `load` writes it into silver. It runs outside the warehouse because parsing, typing
  and checking are simpler in pandas.
- From silver to gold the transformation is SQL that runs inside Redshift on data
  already loaded: pure ELT.

## 11. What the data can and cannot say

- Trends measure what people **search for**, not what they read.
- News is what GDELT captured from the listed outlets, not everything published.
- Matching a trend with a headline by text will leave some cases out.
- The comparison is by day. GDELT's time is when it detected the article, not when it was
  published, and a trend may appear with a one-day difference. The week in which the two
  trend sources overlap is used to check this.
