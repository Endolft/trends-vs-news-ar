-- Gold tables for one Argentine day, built from silver. Run by build_gold.py, which
-- deletes the day first and runs every statement in one transaction.
--
-- Table names between braces become the quoted "schema"."table", and the day goes in
-- as a parameter. Python reads every brace and psycopg2 every percent sign, so
-- neither can appear anywhere else, not even here. Semicolons only end a statement.
--
-- Terms, queries and titles are normalized the same way: lowercase, no accents, and
-- every run of characters other than a-z and 0-9 turned into one space.


-- One row per term, outlet and day, with zeros: every term of the day against every
-- outlet with news that day. A title is about a term when it contains the whole term
-- as separate words. The term columns (rank and the SerpApi detail) repeat on every
-- outlet row of the term.
--
-- The terms of a day: all the SerpApi queries when SerpApi has complete data that
-- day, with the BigQuery rank only when the term matches. Otherwise the BigQuery
-- terms, with the SerpApi columns empty. term_source says which list a row is from.
INSERT INTO {gold_trend_coverage}
    (date, term, outlet, trend_rank, term_source, active, search_volume,
     increase_percentage, categories, start_utc, end_utc, duration_minutes,
     notes_about_term, total_outlet_notes_day)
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
-- Two BigQuery terms can normalize to the same text. Keeping the best rank per
-- normalized text means the join to SerpApi below never adds rows.
trend_ranks AS (
    SELECT norm_term, MIN(trend_rank) AS trend_rank
    FROM trends
    WHERE norm_term <> ''
    GROUP BY norm_term
),
serpapi AS (
    SELECT
        date, active, search_volume, increase_percentage, categories, start_utc,
        end_utc, duration_minutes, query,
        TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(query), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) AS norm_query
    FROM {silver_serpapi_trends}
    WHERE date = %(day)s
),
-- A query can appear more than once in a day. Keeping one per normalized text
-- means every term appears once.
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
-- SerpApi has complete data on a day with rows that is not the first day in silver,
-- which is always partial.
serpapi_status AS (
    SELECT
        COUNT(CASE WHEN date = %(day)s THEN 1 END) > 0
        AND MIN(date) < %(day)s AS complete
    FROM {silver_serpapi_trends}
),
-- One row per term of the day, from SerpApi or from BigQuery, never both.
term_detail AS (
    SELECT
        s.date,
        s.query AS term,
        s.norm_query AS norm_term,
        r.trend_rank,
        'serpapi' AS term_source,
        s.active,
        s.search_volume,
        s.increase_percentage,
        s.categories,
        s.start_utc,
        s.end_utc,
        s.duration_minutes
    FROM serpapi_one AS s
    CROSS JOIN serpapi_status AS st
    LEFT JOIN trend_ranks AS r
        ON s.norm_query <> ''
        AND r.norm_term = s.norm_query
    WHERE st.complete
    UNION ALL
    SELECT
        t.date,
        t.term,
        t.norm_term,
        t.trend_rank,
        'bigquery' AS term_source,
        NULL AS active,
        NULL AS search_volume,
        NULL AS increase_percentage,
        NULL AS categories,
        NULL AS start_utc,
        NULL AS end_utc,
        NULL AS duration_minutes
    FROM trends AS t
    CROSS JOIN serpapi_status AS st
    WHERE NOT st.complete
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
    SELECT d.term, n.outlet, COUNT(*) AS notes
    FROM term_detail AS d
    JOIN news AS n
        ON d.norm_term <> ''
        AND STRPOS(n.padded_title, ' ' || d.norm_term || ' ') > 0
    GROUP BY d.term, n.outlet
)
SELECT
    d.date,
    d.term,
    o.outlet,
    d.trend_rank,
    d.term_source,
    d.active,
    d.search_volume,
    d.increase_percentage,
    d.categories,
    d.start_utc,
    d.end_utc,
    d.duration_minutes,
    COALESCE(m.notes, 0) AS notes_about_term,
    o.total_notes AS total_outlet_notes_day
FROM term_detail AS d
CROSS JOIN outlets AS o
LEFT JOIN matches AS m
    ON m.term = d.term
    AND m.outlet = o.outlet;


-- One row per outlet with news that day. notes_with_trend counts the articles
-- (by url) whose title contains at least one term of the day, with the same
-- normalization and whole-word rule as above. An article that matches two terms
-- counts once, and an outlet with no matches gets 0.
--
-- The terms are read back from the coverage rows of the day, built just before in
-- the same transaction, so both tables always use the same term list.
INSERT INTO {gold_outlet_daily}
    (date, outlet, total_notes, notes_with_trend)
WITH terms AS (
    SELECT DISTINCT
        TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(term), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) AS norm_term
    FROM {gold_trend_coverage}
    WHERE date = %(day)s
),
news AS (
    SELECT
        date,
        outlet,
        url,
        ' ' || TRIM(REGEXP_REPLACE(
            TRANSLATE(LOWER(title), 'áéíóúüñàâãçèêìòôõù', 'aeiouunaaaceeiooou'),
            '[^a-z0-9]+', ' '
        )) || ' ' AS padded_title
    FROM {silver_news}
    WHERE date = %(day)s
),
-- DISTINCT keeps an article that matches several terms to a single row.
matched AS (
    SELECT DISTINCT n.outlet, n.url
    FROM news AS n
    JOIN terms AS t
        ON t.norm_term <> ''
        AND STRPOS(n.padded_title, ' ' || t.norm_term || ' ') > 0
)
SELECT
    n.date,
    n.outlet,
    COUNT(*) AS total_notes,
    COUNT(DISTINCT m.url) AS notes_with_trend
FROM news AS n
LEFT JOIN matched AS m
    ON m.outlet = n.outlet
    AND m.url = n.url
GROUP BY n.date, n.outlet;
