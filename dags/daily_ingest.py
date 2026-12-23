"""Run the whole pipeline every day at 00:00 for the Argentine day that just ended."""

from datetime import datetime, timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from airflow.timetables.interval import CronDataIntervalTimetable

PYTHON = "/opt/project/.venv/bin/python"
DAY = "{{ data_interval_start | ds }}"
TZ = pendulum.timezone("America/Argentina/Buenos_Aires")
# Read when the task runs, so a change in the UI applies from the next run. Set it
# to 168 for one run to catch up after missed days, then back to 24.
SERPAPI_HOURS = "{{ var.value.get('serpapi_hours', '24') }}"

# First full SerpApi day: stage_day needs rows from all three sources.
# catchup=False keeps the daily behavior unchanged.
START_DATE = datetime(2026, 12, 6, tzinfo=TZ)

with DAG(
    dag_id="daily_ingest",
    schedule=CronDataIntervalTimetable("0 0 * * *", timezone=TZ),
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 3, "retry_delay": timedelta(minutes=5)},
) as dag:
    # Cheap and idempotent (CREATE TABLE IF NOT EXISTS), so it runs every day.
    create_tables = BashOperator(
        task_id="create_tables",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.warehouse",
    )
    fetch_serpapi = BashOperator(
        task_id="fetch_serpapi",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.fetch_serpapi --hours {SERPAPI_HOURS}",
    )
    fetch_news = BashOperator(
        task_id="fetch_news",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.fetch_news --start {DAY} --end {DAY}",
        retries=6,
        retry_delay=timedelta(minutes=15),
    )

    fetch_trends = BashOperator(
        task_id="fetch_trends",
        bash_command=(
            f"{PYTHON} -m trends_vs_news_ar.fetch_trends_bq --start {DAY} --end {DAY}"
        ),
        retries=6,
        retry_delay=timedelta(minutes=15),
    )

    stage_day = BashOperator(
        task_id="stage_day",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.transform --day {DAY}",
    )

    load_day = BashOperator(
        task_id="load_day",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.load --day {DAY}",
    )

    build_gold = BashOperator(
        task_id="build_gold",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.build_gold --day {DAY}",
    )

    # Loads every raw file not yet in Redshift, so a missed day is caught up too.
    # stage_day reads the raw tables, so it waits for this.
    load_raw = BashOperator(
        task_id="load_raw",
        bash_command=f"{PYTHON} -m trends_vs_news_ar.load_raw",
    )

    fetches = [fetch_serpapi, fetch_news, fetch_trends]
    create_tables >> fetches
    fetches >> load_raw >> stage_day >> load_day >> build_gold
