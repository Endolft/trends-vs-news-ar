"""BigQuery helpers shared by the fetch scripts.

Every query takes the parameters @start and @end, both inclusive.
"""

import argparse
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from google.cloud import bigquery

from trends_vs_news_ar.staging import TIMEZONE


def make_client() -> bigquery.Client:
    """Create a BigQuery client for the project in BQ_PROJECT."""
    return bigquery.Client(project=os.environ["BQ_PROJECT"])


def job_config(start: date, end: date, **options) -> bigquery.QueryJobConfig:
    """Build a query configuration with the @start and @end parameters."""
    return bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("start", "DATE", start),
            bigquery.ScalarQueryParameter("end", "DATE", end),
        ],
        **options,
    )


def run_query(
    client: bigquery.Client, query: str, start: date, end: date, max_gb: int
) -> pd.DataFrame:
    """Run the query; BigQuery rejects it, at no cost, if it would exceed max_gb."""
    config = job_config(start, end, maximum_bytes_billed=max_gb * 10**9)
    rows = client.query(query, job_config=config).result()
    return rows.to_dataframe(create_bqstorage_client=False)


def parse_args(description: str, lag_days: int) -> argparse.Namespace:
    """Read --start and --end; by default, end is lag_days before today in Argentina."""
    today = datetime.now(ZoneInfo(TIMEZONE)).date()
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--end", type=date.fromisoformat, default=today - timedelta(days=lag_days)
    )
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("--start must not be after --end")
    # An unfinished day would be saved incomplete and then skipped forever.
    if args.end >= today:
        parser.error("--end must be before today")
    return args
