from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_get_update_delete_item(client: AsyncClient) -> None:
    # Create.
    resp = await client.post("/api/v1/items", json={"name": "first", "description": "hello"})
    assert resp.status_code == 201
    created = resp.json()
    assert created["id"] >= 1
    assert created["name"] == "first"
    assert created["description"] == "hello"
    item_id = created["id"]

    # Get.
    resp = await client.get(f"/api/v1/items/{item_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == item_id

    # Update.
    resp = await client.put(f"/api/v1/items/{item_id}", json={"name": "renamed"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "renamed"
    assert resp.json()["description"] == "hello"

    # List.
    resp = await client.get("/api/v1/items")
    assert resp.status_code == 200
    items = resp.json()
    assert any(it["id"] == item_id for it in items)

    # Delete.
    resp = await client.delete(f"/api/v1/items/{item_id}")
    assert resp.status_code == 204

    resp = await client.get(f"/api/v1/items/{item_id}")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_missing_item_returns_404(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/items/999999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_item_rejects_empty_name(client: AsyncClient) -> None:
    resp = await client.post("/api/v1/items", json={"name": ""})
    assert resp.status_code == 422
