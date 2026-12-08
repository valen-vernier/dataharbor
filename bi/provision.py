"""Idempotent Metabase provisioning for collections, cards and dashboards."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any

from bi.client import MetabaseClient
from bi.config import MetabaseSettings
from bi.dashboards import DASHBOARDS, CardDefinition, DashboardDefinition


@dataclass(frozen=True)
class ProvisionResult:
    """Identifiers created or reused during provisioning."""

    database_id: int
    collection_id: int
    card_ids: dict[str, int]
    dashboard_ids: dict[str, int]


def _as_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict) and isinstance(value.get("data"), list):
        return [item for item in value["data"] if isinstance(item, dict)]
    return []


def ensure_database(client: MetabaseClient, settings: MetabaseSettings) -> int:
    """Create or update the read-only warehouse connection."""
    payload = {
        "name": settings.database_name,
        "engine": "postgres",
        "details": settings.database_details(),
        "is_full_sync": True,
        "is_on_demand": False,
        "schedules": {},
    }
    existing = next(
        (
            database
            for database in _as_list(client.get("/api/database"))
            if database.get("name") == settings.database_name
        ),
        None,
    )
    if existing is None:
        created = client.post("/api/database", json=payload)
        return int(created["id"])

    database_id = int(existing["id"])
    client.put(f"/api/database/{database_id}", json=payload)
    return database_id


def ensure_collection(client: MetabaseClient, settings: MetabaseSettings) -> int:
    """Create or find the shared collection for DataHarbor dashboards."""
    existing = next(
        (
            collection
            for collection in _as_list(client.get("/api/collection"))
            if collection.get("name") == settings.collection_name
            and collection.get("parent_id") is None
            and collection.get("personal_owner_id") is None
            and not collection.get("archived", False)
        ),
        None,
    )
    if existing is not None:
        return int(existing["id"])

    created = client.post(
        "/api/collection",
        json={
            "name": settings.collection_name,
            "description": "Tableros y preguntas de DataHarbor.",
            "color": "#509EE3",
        },
    )
    return int(created["id"])


def ensure_card(
    client: MetabaseClient,
    *,
    collection_id: int,
    database_id: int,
    card: CardDefinition,
) -> int:
    """Create or update one saved question, matched by name and collection."""
    payload = {
        "name": card.name,
        "description": card.description,
        "collection_id": collection_id,
        "dataset_query": {
            "database": database_id,
            "type": "native",
            "native": {"query": card.query, "template-tags": {}},
        },
        "display": card.display,
        "visualization_settings": card.visualization_settings,
    }
    existing = next(
        (
            item
            for item in _as_list(client.get("/api/card"))
            if item.get("name") == card.name
            and item.get("collection_id") == collection_id
            and not item.get("archived", False)
        ),
        None,
    )
    if existing is None:
        created = client.post("/api/card", json=payload)
        return int(created["id"])

    card_id = int(existing["id"])
    client.put(f"/api/card/{card_id}", json=payload)
    return card_id


def _dashcards(
    cards: tuple[CardDefinition, ...],
    card_ids: dict[str, int],
    existing_dashcards: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    existing_ids = {
        int(item["card_id"]): int(item["id"])
        for item in existing_dashcards
        if item.get("card_id") is not None and item.get("id") is not None
    }
    dashcards: list[dict[str, Any]] = []
    for index, card in enumerate(cards):
        dashcards.append(
            {
                "id": existing_ids.get(card_ids[card.name], -(index + 1)),
                "card_id": card_ids[card.name],
                "row": (index // 2) * 8,
                "col": (index % 2) * 12,
                "size_x": card.size_x,
                "size_y": card.size_y,
                "parameter_mappings": [],
                "visualization_settings": {},
            }
        )
    return dashcards


def ensure_dashboard(
    client: MetabaseClient,
    *,
    collection_id: int,
    dashboard: DashboardDefinition,
    card_ids: dict[str, int],
) -> int:
    """Create or update a dashboard and replace its managed card layout."""
    existing = next(
        (
            item
            for item in _as_list(client.get("/api/dashboard"))
            if item.get("name") == dashboard.name
            and item.get("collection_id") == collection_id
            and not item.get("archived", False)
        ),
        None,
    )
    if existing is None:
        created = client.post(
            "/api/dashboard",
            json={
                "name": dashboard.name,
                "description": dashboard.description,
                "collection_id": collection_id,
                "parameters": [],
            },
        )
        dashboard_id = int(created["id"])
        detail = created
    else:
        dashboard_id = int(existing["id"])
        detail = client.get(f"/api/dashboard/{dashboard_id}")

    client.put(
        f"/api/dashboard/{dashboard_id}",
        json={
            "name": dashboard.name,
            "description": dashboard.description,
            "collection_id": collection_id,
            "parameters": detail.get("parameters", []),
            "dashcards": _dashcards(
                dashboard.cards,
                card_ids,
                _as_list(detail.get("dashcards")),
            ),
        },
    )
    return dashboard_id


def provision(client: MetabaseClient, settings: MetabaseSettings) -> ProvisionResult:
    """Provision all managed Metabase assets; safe to call repeatedly."""
    database_id = ensure_database(client, settings)
    collection_id = ensure_collection(client, settings)
    card_ids: dict[str, int] = {}
    dashboard_ids: dict[str, int] = {}

    for dashboard in DASHBOARDS:
        for card in dashboard.cards:
            card_ids[card.name] = ensure_card(
                client,
                collection_id=collection_id,
                database_id=database_id,
                card=card,
            )
        dashboard_ids[dashboard.name] = ensure_dashboard(
            client,
            collection_id=collection_id,
            dashboard=dashboard,
            card_ids=card_ids,
        )

    return ProvisionResult(
        database_id=database_id,
        collection_id=collection_id,
        card_ids=card_ids,
        dashboard_ids=dashboard_ids,
    )


def main(argv: list[str] | None = None) -> int:
    """Run provisioning from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="provision every dashboard")
    parser.add_argument("--url", help="override DH_METABASE_URL")
    args = parser.parse_args(argv)

    settings = MetabaseSettings()
    if args.url:
        settings = settings.model_copy(update={"url": args.url})

    with MetabaseClient(settings.url, timeout=settings.request_timeout) as client:
        client.authenticate(
            email=settings.admin_email,
            password=settings.admin_password,
            site_name=settings.site_name,
            site_locale=settings.site_locale,
        )
        result = provision(client, settings)

    print(
        "Metabase ready: "
        f"database={result.database_id} "
        f"collection={result.collection_id} "
        f"cards={len(result.card_ids)} "
        f"dashboards={len(result.dashboard_ids)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
