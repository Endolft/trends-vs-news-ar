"""Project paths, independent of the directory the scripts are run from."""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_DIR / "data"
# SQL run in Redshift.
SQL_DIR = PROJECT_DIR / "sql"
# Files exactly as downloaded.
RAW_DIR = DATA_DIR / "raw"
# Cleaned data, one Parquet file per source.
STAGING_DIR = DATA_DIR / "staging"
