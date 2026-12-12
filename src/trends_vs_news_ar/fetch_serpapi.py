"""Save today's Google "Trending Now" searches for Argentina, using SerpApi.

The raw JSON is stored untouched, one file per run date. Filtering by
start_timestamp belongs to the cleaning step, not here.

Run:  uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi
"""

import argparse
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.storage import save_text

URL = "https://serpapi.com/search.json"
TIMEZONE = ZoneInfo("America/Argentina/Buenos_Aires")
# Time windows SerpApi accepts. The widest one tolerates up to 7 days without a run.
HOURS_OPTIONS = (4, 24, 48, 168)


def fetch_trending(api_key: str, hours: int) -> requests.Response:
    """Request the trending searches. Errors never include the URL: it has the key."""
    params = {
        "engine": "google_trends_trending_now",
        "geo": "AR",
        "hours": hours,
        "api_key": api_key,
    }
    try:
        response = requests.get(URL, params=params, timeout=60)
    except requests.RequestException as error:
        raise SystemExit(f"SerpApi request failed: {type(error).__name__}") from None
    if not response.ok:
        raise SystemExit(f"SerpApi returned HTTP {response.status_code}")
    return response


def main() -> None:
    parser = argparse.ArgumentParser(description="Save today's trending searches.")
    parser.add_argument("--hours", type=int, choices=HOURS_OPTIONS, default=168)
    args = parser.parse_args()

    run_date = datetime.now(TIMEZONE).date()
    path = RAW_DIR / "serpapi" / f"{run_date}.json"
    if path.exists():
        print(f"{path.name} already downloaded, no search used")
        return

    response = fetch_trending(os.environ["SERPAPI_KEY"], args.hours)
    data = response.json()
    searches = data.get("trending_searches")
    if not searches:
        raise SystemExit(f"No trending searches: {data.get('error', 'empty response')}")
    save_text(response.text, path)
    print(f"{path.name}: {len(searches)} trending searches")


if __name__ == "__main__":
    main()
