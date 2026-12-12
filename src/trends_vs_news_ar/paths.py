"""Project paths, independent of the directory the scripts are run from."""

from pathlib import Path

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
