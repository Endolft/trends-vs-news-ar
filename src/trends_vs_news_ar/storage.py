"""File writes go through a .tmp file, so a crash never leaves half a file."""

from pathlib import Path

import pandas as pd


def save_text(text: str, path: Path) -> None:
    """Write to a temporary file first, so an interrupted run leaves no partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def save_csv(df: pd.DataFrame, path: Path) -> None:
    """Save a DataFrame as CSV without the index, through a temporary file."""
    save_text(df.to_csv(index=False), path)


def save_parquet(df: pd.DataFrame, path: Path) -> None:
    """Save a DataFrame as Parquet without the index, through a temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)
