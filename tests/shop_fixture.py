"""Shared shop catalog and database for the tests."""

from pathlib import Path

from grizzly.catalog import Catalog
from grizzly.execute import open_shop

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def shop() -> tuple[Catalog, object]:
    return open_shop(EXAMPLES / "shop.yaml", EXAMPLES / "shop.sql")
