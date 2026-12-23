"""Download Google "Trending Now" searches for Argentina through SerpApi.

The JSON is saved as it comes, one file per run date. Which day each trend
belongs to is decided later, in staging.

Daily run:     uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi
Catch-up run:  uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi --hours 168
"""

import argparse
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.staging import TIMEZONE
from trends_vs_news_ar.storage import save_text

URL = "https://serpapi.com/search.json"
# Time windows SerpApi accepts, counted back from the request. The daily run uses 24;
# 168 (7 days) is for catching up after missed runs.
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read --hours; argparse rejects any value SerpApi does not accept."""
    parser = argparse.ArgumentParser(
        description="Download trending searches for Argentina."
    )
    parser.add_argument("--hours", type=int, choices=HOURS_OPTIONS, default=24)
    return parser.parse_args(argv)


def main() -> None:
    """Download the trends of the last --hours hours, unless already saved today."""
    args = parse_args()

    run_date = datetime.now(ZoneInfo(TIMEZONE)).date()
    # The daily run (24 hours) keeps the plain name, so a catch-up run the same day
    # gets its own file instead of being skipped.
    suffix = "" if args.hours == 24 else f"_{args.hours}h"
    path = RAW_DIR / "serpapi" / f"{run_date}{suffix}.json"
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
