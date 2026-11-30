from pathlib import Path

import pytest
import yaml

from grizzly.catalog import Catalog, load_catalog
from grizzly.errors import CatalogError

SHOP = Path(__file__).resolve().parents[1] / "examples" / "shop.yaml"


def mapping() -> dict:
    return yaml.safe_load(SHOP.read_text(encoding="utf-8"))


def test_shop_catalog_loads_and_shares_one_revenue_expression() -> None:
    catalog = load_catalog(SHOP)
    revenue = catalog.metric("revenue")
    assert revenue.expression == "sum(orders.amount * (1 - orders.discount))"
    assert catalog.resolve_metric("sales") == revenue
    assert catalog.resolve_metric("turnover") == revenue
    assert "nation" in revenue.grain
    assert "nation" not in catalog.metric("avg_order_value").grain
    assert catalog.policies[0].predicate == "customers.tenant_id = :tenant_id"


def test_duplicate_metric_name_is_refused() -> None:
    data = mapping()
    data["metrics"].append(dict(data["metrics"][0]))
    with pytest.raises(CatalogError, match="Duplicate metric name 'revenue'"):
        Catalog.from_mapping(data)


def test_synonym_cannot_reuse_another_metric_name() -> None:
    data = mapping()
    data["metrics"][0]["synonyms"] = ["order_count"]
    with pytest.raises(CatalogError, match="claimed by both"):
        Catalog.from_mapping(data)


def test_grain_must_name_a_real_dimension() -> None:
    data = mapping()
    data["metrics"][0]["grain"] = ["region"]
    with pytest.raises(CatalogError, match="unknown dimensions: region"):
        Catalog.from_mapping(data)


def test_unknown_catalog_field_is_refused() -> None:
    data = mapping()
    data["sql"] = "select 1"
    with pytest.raises(CatalogError, match="Unknown catalog fields: sql"):
        Catalog.from_mapping(data)


def test_fingerprint_changes_when_an_expression_or_policy_changes() -> None:
    catalog = load_catalog(SHOP)
    changed_metric = mapping()
    changed_metric["metrics"][0]["expression"] = "sum(orders.amount)"
    changed_policy = mapping()
    changed_policy["policies"][0]["predicate"] = "customers.tenant_id = :other"
    description_only = mapping()
    description_only["metrics"][0]["description"] = "Renamed in the docs only."

    assert catalog.fingerprint() != Catalog.from_mapping(changed_metric).fingerprint()
    assert catalog.fingerprint() != Catalog.from_mapping(changed_policy).fingerprint()
    assert catalog.fingerprint() == Catalog.from_mapping(description_only).fingerprint()
