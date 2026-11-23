from __future__ import annotations

import asyncio
import time

import httpx
from fastapi.testclient import TestClient

from service.consent_mock import app


def test_fault_switch_changes_and_resets_dependency_delay() -> None:
    with TestClient(app) as client:
        enabled = client.put("/admin/fault", json={"delay_seconds": 0.75})
        health = client.get("/healthz")
        reset = client.put("/admin/fault", json={"delay_seconds": 0})

    assert enabled.json() == {"delay_seconds": 0.75}
    assert health.status_code == 200
    assert reset.json() == {"delay_seconds": 0.0}


def test_consent_registry_applies_injected_delay() -> None:
    async def exercise() -> float:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://consent.test",
        ) as client:
            await client.put("/admin/fault", json={"delay_seconds": 0.05})
            started = time.perf_counter()
            try:
                response = await client.post(
                    "/consent/check",
                    json={
                        "customer_id": "fault-test",
                        "preferences": {
                            "email": True,
                            "sms": False,
                            "push": True,
                            "marketing_consent": True,
                            "language": "en-ZA",
                        },
                    },
                )
                elapsed = time.perf_counter() - started
                assert response.json() == {"allowed": True}
                return elapsed
            finally:
                await client.put("/admin/fault", json={"delay_seconds": 0})

    assert asyncio.run(exercise()) >= 0.05
