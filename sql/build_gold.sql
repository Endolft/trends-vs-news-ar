-- Gold tables for one Argentine day, built from silver. Run by build_gold.py, which
-- deletes the day first and runs both statements in one transaction.
--
-- Table names between braces become the quoted "schema"."table", and the day goes in
-- as a parameter. Python reads every brace and psycopg2 every percent sign, so
-- neither can appear anywhere else, not even here. Semicolons only end a statement.
--
-- Terms, queries and titles are normalized the same way: lowercase, no accents, and
-- every run of characters other than a-z and 0-9 turned into one space.


-- One row per Google trends term. The SerpApi columns come from the query with the
-- same normalized text, and stay empty when SerpApi has no complete data that day:
-- no rows, or the first day in silver, which is always partial.
INSERT INTO {gold_daily_trends}
    (date, term, trend_rank, in_serpapi, active, search_volume, increase_percentage,
     categories, start_utc, end_utc)
WITH trends AS (
    SELECT
        refresh_date AS date,
        term,
        mejor_puesto AS trend_rank,
        TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(term), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) AS norm_term
    FROM {silver_google_trends}
    WHERE refresh_date = %(day)s
),
serpapi AS (
    SELECT
        active, search_volume, increase_percentage, categories, start_utc, end_utc,
        query,
        TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(query), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) AS norm_query
    FROM {silver_serpapi_trends}
    WHERE date = %(day)s
),
-- A query can appear more than once in a day. Keeping one per normalized text
-- means the join below never adds rows.
serpapi_one AS (
    SELECT *
    FROM (
        SELECT
            serpapi.*,
            ROW_NUMBER() OVER (
                PARTITION BY norm_query
                ORDER BY search_volume DESC NULLS LAST, start_utc DESC, query
            ) AS pick
        FROM serpapi
    )
    WHERE pick = 1
),
serpapi_status AS (
    SELECT
        COUNT(CASE WHEN date = %(day)s THEN 1 END) > 0
        AND MIN(date) < %(day)s AS complete
    FROM {silver_serpapi_trends}
)
SELECT
    t.date,
    t.term,
    t.trend_rank,
    CASE WHEN st.complete THEN s.norm_query IS NOT NULL END AS in_serpapi,
    s.active,
    s.search_volume,
    s.increase_percentage,
    s.categories,
    s.start_utc,
    s.end_utc
FROM trends AS t
CROSS JOIN serpapi_status AS st
LEFT JOIN serpapi_one AS s
    ON st.complete
    AND t.norm_term <> ''
    AND s.norm_query = t.norm_term;


-- One row per term, outlet and day, with zeros: every term of the day against every
-- outlet with news that day. A title is about a term when it contains the whole term
-- as separate words.
INSERT INTO {gold_trend_coverage}
    (date, term, outlet, trend_rank, notes_about_term, total_outlet_notes_day)
WITH trends AS (
    SELECT
        refresh_date AS date,
        term,
        mejor_puesto AS trend_rank,
        TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(term), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) AS norm_term
    FROM {silver_google_trends}
    WHERE refresh_date = %(day)s
),
-- Each title is normalized once, with a space on each side so a term at the start
-- or the end still matches as a whole word.
news AS (
    SELECT
        outlet,
        ' ' || TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(title), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) || ' ' AS padded_title
    FROM {silver_news}
    WHERE date = %(day)s
),
outlets AS (
    SELECT outlet, COUNT(*) AS total_notes
    FROM news
    GROUP BY outlet
),
matches AS (
    SELECT t.term, n.outlet, COUNT(*) AS notes
    FROM trends AS t
    JOIN news AS n
        ON t.norm_term <> ''
        AND STRPOS(n.padded_title, ' ' || t.norm_term || ' ') > 0
    GROUP BY t.term, n.outlet
)
SELECT
    t.date,
    t.term,
    o.outlet,
    t.trend_rank,
    COALESCE(m.notes, 0) AS notes_about_term,
    o.total_notes AS total_outlet_notes_day
FROM trends AS t
CROSS JOIN outlets AS o
LEFT JOIN matches AS m
    ON m.term = t.term
    AND m.outlet = o.outlet;
