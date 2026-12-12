import pandas as pd

from trends_vs_news_ar.paths import COMBINED_DIR, RAW_DIR
from trends_vs_news_ar.storage import save_csv


def combine(
    frames: list[pd.DataFrame], key: list[str], sort_by: list[str]
) -> pd.DataFrame:
    """Join several DataFrames , drop duplicated rows and sort."""
    df = pd.concat(frames, axis=0, ignore_index=True)
    df = df.drop_duplicates(subset=key)
    df = df.sort_values(by=sort_by, ascending=False)
    return df


def load_csvs(pattern: str) -> list[pd.DataFrame]:
    """Read every csv in data/raw that matches the pattern and return a list of DataFrames."""
    csvs = list(RAW_DIR.glob(pattern))
    return [pd.read_csv(csv) for csv in csvs]


def print_summary(name: str, rows_in: int, rows_out: int) -> None:
    """Print how many rows were read, kept and dropped as duplicates."""
    print(f"{name}: {rows_in} read, {rows_out} kept, {rows_in - rows_out} duplicates")


def main() -> None:
    # --- Trends  ---
    trends_frames = load_csvs("trends_*.csv")
    trends = combine(
        trends_frames, key=["refresh_date", "term"], sort_by=["refresh_date", "term"]
    )
    save_csv(trends, COMBINED_DIR / "trends.csv")

    # --- News  ---
    news_frames = load_csvs("news_*.csv")
    news = combine(news_frames, key=["url"], sort_by=["seen_at", "title"])
    save_csv(news, COMBINED_DIR / "news.csv")

    print_summary("Trends", sum(len(df) for df in trends_frames), len(trends))
    print_summary("News", sum(len(df) for df in news_frames), len(news))
    print("Initial load completed successfully.")


if __name__ == "__main__":
    main()
