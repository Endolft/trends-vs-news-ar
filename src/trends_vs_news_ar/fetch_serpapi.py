"""Save today's Google "Trending Now" searches for Argentina, using SerpApi.

The raw JSON is stored untouched, one file per run date. Filtering by
start_timestamp belongs to the cleaning step, not here.

Run:  uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from trends_vs_news_ar.paths import RAW_DIR
from trends_vs_news_ar.storage import save_text

URL = "https://serpapi.com/search.json"
TIMEZONE = ZoneInfo("America/Argentina/Buenos_Aires")
# Wider than a day, so daily runs at different times leave no gaps.
HOURS = 48


def fetch_trending(api_key: str) -> requests.Response:
    """Request the trending searches. Errors never include the URL: it has the key."""
    params = {
        "engine": "google_trends_trending_now",
        "geo": "AR",
        "hours": HOURS,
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
    run_date = datetime.now(TIMEZONE).date()
    path = RAW_DIR / "serpapi" / f"{run_date}.json"
    if path.exists():
        print(f"{path.name} already downloaded, no search used")
        return

    response = fetch_trending(os.environ["SERPAPI_KEY"])
    data = response.json()
    searches = data.get("trending_searches")
    if not searches:
        raise SystemExit(f"No trending searches: {data.get('error', 'empty response')}")
    save_text(response.text, path)
    print(f"{path.name}: {len(searches)} trending searches")


if __name__ == "__main__":
    main()
