from __future__ import annotations

import pytest
from httpx import AsyncClient


async def register(client: AsyncClient, email: str) -> None:
    response = await client.post("/api/v1/auth/register", json={"email": email, "password": "correct-horse-battery", "full_name": "Workspace Owner"})
    assert response.status_code == 201, response.text
    assert response.cookies.get("marketpulse_access_token")


@pytest.mark.asyncio
async def test_account_and_cookie_authentication(client):
    await register(client, "owner@example.com")
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["email"] == "owner@example.com"

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_sources_are_isolated_between_accounts(client):
    await register(client, "first@example.com")
    created = await client.post("/api/v1/sources", json={
        "name": "Demo source",
        "url": "https://demo.marketpulse.invalid/catalog",
        "source_type": "demo",
        "monitoring_interval": 60,
        "configuration": {"label": "SIMULATED"},
    })
    assert created.status_code == 201, created.text
    source_id = created.json()["id"]

    await register(client, "second@example.com")
    assert (await client.get("/api/v1/sources")).json()["items"] == []
    assert (await client.get(f"/api/v1/sources/{source_id}")).status_code == 404
