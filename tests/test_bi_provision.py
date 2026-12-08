"""Metabase provisioning integration tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from bi.client import MetabaseClient
from bi.config import MetabaseSettings
from bi.dashboards import DASHBOARDS
from bi.provision import ProvisionResult, provision

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def metabase() -> Iterator[tuple[MetabaseClient, MetabaseSettings]]:
    if not os.environ.get("DH_METABASE_URL"):
        pytest.skip("DH_METABASE_URL is not set")

    settings = MetabaseSettings()
    client = MetabaseClient(settings.url, timeout=settings.request_timeout)
    try:
        client.authenticate(
            email=settings.admin_email,
            password=settings.admin_password,
            site_name=settings.site_name,
            site_locale=settings.site_locale,
        )
    except Exception:
        client.close()
        raise
    try:
        yield client, settings
    finally:
        client.close()


def _records(value: Any) -> list[dict[str, Any]]:
    return value if isinstance(value, list) else []


def test_provisioning_is_idempotent(
    metabase: tuple[MetabaseClient, MetabaseSettings],
) -> None:
    client, settings = metabase

    first: ProvisionResult = provision(client, settings)
    second: ProvisionResult = provision(client, settings)

    assert first == second
    assert len(first.card_ids) == 17
    assert len(first.dashboard_ids) == 5

    cards = [
        card
        for card in _records(client.get("/api/card"))
        if card.get("collection_id") == first.collection_id and not card.get("archived", False)
    ]
    dashboards = [
        dashboard
        for dashboard in _records(client.get("/api/dashboard"))
        if dashboard.get("collection_id") == first.collection_id
        and not dashboard.get("archived", False)
    ]

    assert {card["name"] for card in cards} == set(first.card_ids)
    assert {dashboard["name"] for dashboard in dashboards} == set(first.dashboard_ids)
    assert len(cards) == len(first.card_ids)
    assert len(dashboards) == len(first.dashboard_ids)


def test_dashboards_contain_all_managed_cards(
    metabase: tuple[MetabaseClient, MetabaseSettings],
) -> None:
    client, settings = metabase
    result = provision(client, settings)

    for dashboard in DASHBOARDS:
        detail = client.get(f"/api/dashboard/{result.dashboard_ids[dashboard.name]}")
        card_ids = {
            dashcard["card_id"]
            for dashcard in _records(detail.get("dashcards"))
            if dashcard.get("card_id") is not None
        }
        expected = {result.card_ids[card.name] for card in dashboard.cards}
        assert card_ids == expected

        for card in dashboard.cards:
            saved = client.get(f"/api/card/{result.card_ids[card.name]}")
            dataset_query = saved["dataset_query"]
            native = dataset_query.get("native") or dataset_query["stages"][0]
            assert saved["collection_id"] == result.collection_id
            assert dataset_query["database"] == result.database_id
            assert native["native"].strip() == card.query.strip()


def test_dashboard_queries_execute_on_read_only_connection(
    metabase: tuple[MetabaseClient, MetabaseSettings],
) -> None:
    _, settings = metabase
    try:
        connection = psycopg.connect(settings.reader_url, connect_timeout=3)
    except psycopg.Error as exc:
        pytest.skip(f"warehouse is not available: {exc}")

    with connection, connection.cursor() as cur:
        for dashboard in DASHBOARDS:
            for card in dashboard.cards:
                cur.execute(card.query)
                cur.fetchall()
