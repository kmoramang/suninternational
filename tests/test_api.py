from __future__ import annotations

import asyncio

import httpx
from fastapi.testclient import TestClient

from service.app import create_app
from service.consent import ConsentClient
from service.consent_mock import app as consent_app
from service.models import PreferenceMap
from service.store import MemoryStore


class DelayedTransport(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.1)
        return httpx.Response(200, json={"allowed": True}, request=request)


PREFERENCES = {
    "email": True,
    "sms": False,
    "push": True,
    "marketing_consent": True,
    "language": "en-ZA",
}


class DenyingConsent:
    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def check(self, customer_id: str, preferences: PreferenceMap) -> None:
        del customer_id, preferences
        from service.consent import ConsentDenied

        raise ConsentDenied("denied")


def test_put_then_get_preferences() -> None:
    store = MemoryStore()
    consent = ConsentClient(
        "http://consent.test",
        timeout_seconds=1,
        transport=httpx.ASGITransport(app=consent_app),
    )
    app = create_app(store=store, consent=consent)
    with TestClient(app) as client:
        response = client.put("/customers/customer-123/preferences", json=PREFERENCES)
        assert response.status_code == 200
        assert response.json()["preferences"] == PREFERENCES
        assert response.headers["x-trace-id"]

        fetched = client.get("/customers/customer-123/preferences")
        assert fetched.status_code == 200
        assert fetched.json()["preferences"] == PREFERENCES


def test_missing_preferences_return_404() -> None:
    with TestClient(create_app(store=MemoryStore())) as client:
        response = client.get("/customers/unknown/preferences")
    assert response.status_code == 404


def test_metrics_use_route_templates_instead_of_customer_ids() -> None:
    with TestClient(create_app(store=MemoryStore())) as client:
        client.get("/customers/customer-one/preferences")
        client.get("/customers/customer-two/preferences")
        metrics = client.get("/metrics").text

    assert 'route="/customers/{customer_id}/preferences"' in metrics
    assert "customer-one" not in metrics
    assert "customer-two" not in metrics


def test_invalid_customer_id_and_extra_preference_are_rejected() -> None:
    with TestClient(create_app(store=MemoryStore())) as client:
        invalid_id = client.get("/customers/invalid%20id/preferences")
        extra_field = client.put(
            "/customers/customer-1/preferences",
            json={**PREFERENCES, "location": True},
        )
        missing_marketing_consent = client.put(
            "/customers/customer-2/preferences",
            json={"email": True, "sms": False, "push": True, "language": "en-ZA"},
        )
        invalid_language = client.put(
            "/customers/customer-3/preferences",
            json={**PREFERENCES, "language": "English"},
        )
        invalid_marketing_consent = client.put(
            "/customers/customer-4/preferences",
            json={**PREFERENCES, "marketing_consent": "yes"},
        )
    assert invalid_id.status_code == 422
    assert extra_field.status_code == 422
    assert missing_marketing_consent.status_code == 422
    assert invalid_language.status_code == 422
    assert invalid_marketing_consent.status_code == 422


def test_consent_timeout_fails_closed_without_saving_preferences() -> None:
    consent = ConsentClient(
        "http://registry.test",
        timeout_seconds=0.01,
        transport=DelayedTransport(),
    )
    store = MemoryStore()
    with TestClient(create_app(store=store, consent=consent)) as client:
        response = client.put("/customers/customer-timeout/preferences", json=PREFERENCES)
        fetched = client.get("/customers/customer-timeout/preferences")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
    assert fetched.status_code == 404


def test_explicit_consent_denial_does_not_save_preferences() -> None:
    store = MemoryStore()
    with TestClient(create_app(store=store, consent=DenyingConsent())) as client:
        denied = client.put("/customers/customer-denied/preferences", json=PREFERENCES)
        fetched = client.get("/customers/customer-denied/preferences")

    assert denied.status_code == 403
    assert fetched.status_code == 404
