# Design decisions

A short record of the main decisions in the project and why they were made.
Figures come from tests run between 8 and 12 December 2026.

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
  - **SerpApi** provides the current trends: about 140 per day, each with its start time,
    search volume and category. It only looks back 7 days.
  - **Google's public trends dataset** provides the history: only the top 25 searches of
    each day, with no volume or category, and only for the last several weeks. Each day has
    to be saved before it expires.
- **Why:** neither source alone covers both the history and the detail.
- **Alternatives:** Google Trends by term. Its values are relative (0 to 100) and change
  with the requested range, which makes it impossible to load data day by day.
- **Consequences:** the two sources cannot be compared row by row, so they are stored
  separately and never mixed.

## 3. Raw data is never modified, and every download can be safely repeated

- **Context:** part of the data cannot be downloaded again after a few days. In addition,
  exporting from the BigQuery web console silently lost rows: a 33-day export had 35,947
  lines, against about 6,000 per day in a short export, and a whole day was missing.
- **Decision:**
  - Data moves through layers: as received → clean → loaded into the warehouse.
  - News is downloaded with a script in 5-day chunks, with a cost limit per query. If a
    chunk already exists it is skipped, so an interrupted run resumes where it left off.
  - News days are Argentine days, downloaded the day after they end, after noon.
    GDELT stores times in UTC, so an Argentine day ends at 03:00 UTC of the next day;
    by noon those hours are already loaded.
  - Each SerpApi download asks for the last 7 days. A day is processed only once it has
    ended, and the downloaded files are joined before cleaning. This way, if a run is
    late, no gaps are left.
- **Why:** if the cleaning has a bug, it is repeated from the raw data. Running the same
  day twice never duplicates data or spends a search.
- **Consequences:**
  - The merged news history has 189,894 rows, within Google's monthly free usage.
  - If the pipeline stops for more than 7 days, the SerpApi data for those days is lost.
  - The raw files are not in Git, so a backup copy is kept elsewhere.

## 4. The pipeline runs daily, after the Argentine day ends

- **Context:** SerpApi takes no date: it only returns the trends of the last 4, 24, 48 or
  168 hours, counted back from the request. GDELT stores times in UTC, so an Argentine day
  spans two UTC days and ends at 03:00 UTC of the next one.
- **Decision:**
  - The daily run starts at 00:00 Argentina time and processes the day that just ended.
  - SerpApi is requested with `hours=24` in the daily run, and with `hours=168` in
    manual or catch-up runs.
  - The news task waits, with retries, until the first 3 hours (UTC) of the next day are
    loaded in BigQuery.
- **Why:** at 00:00 the last 24 hours are exactly the day that just ended, and a day is
  only processed once it is complete.
- **Consequences:**
  - A run that starts late leaves out the first minutes of the day, which only a catch-up
    run with `hours=168` recovers.
  - The news of a day are ready a few hours after midnight, not at 00:00.

## 5. What the data can and cannot say

- Trends measure what people **search for**, not what they read.
- News is what GDELT captured from the listed outlets, not everything published.
- Matching a trend with a headline by text will leave some cases out.
- The comparison is by day. GDELT's time is when it detected the article, not when it was
  published, and a trend may appear with a one-day difference. The week in which the two
  trend sources overlap is used to check this.
