from __future__ import annotations

import asyncio
from typing import Protocol

import httpx
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from service.models import PreferenceMap

_TRACER = trace.get_tracer("moramang.preferences.consent")


class ConsentUnavailable(Exception):
    """The consent registry could not give a timely, valid response."""


class ConsentDenied(Exception):
    """The consent registry explicitly rejected the requested preferences."""


class ConsentChecker(Protocol):
    async def start(self) -> None: ...

    async def close(self) -> None: ...

    async def check(self, customer_id: str, preferences: PreferenceMap) -> None: ...


class ConsentClient:
    def __init__(
        self,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url
        self._timeout_seconds = timeout_seconds
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout_seconds,
            transport=self._transport,
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def check(self, customer_id: str, preferences: PreferenceMap) -> None:
        if self._client is None:
            raise RuntimeError("Consent client is not started")
        with _TRACER.start_as_current_span("consent_registry.check") as span:
            span.set_attribute("server.address", self._base_url)
            span.set_attribute("server.timeout_seconds", self._timeout_seconds)
            try:
                response = await asyncio.wait_for(
                    self._client.post(
                        "/consent/check",
                        json={
                            "customer_id": customer_id,
                            "preferences": preferences,
                        },
                    ),
                    timeout=self._timeout_seconds,
                )
                response.raise_for_status()
                result = response.json()
            except (TimeoutError, httpx.HTTPError, ValueError) as exc:
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR, "Consent registry request failed"))
                raise ConsentUnavailable("Consent registry request failed") from exc

            if not isinstance(result, dict) or not isinstance(result.get("allowed"), bool):
                raise ConsentUnavailable("Consent registry returned an invalid response")
            if not result["allowed"]:
                raise ConsentDenied("Consent registry denied the requested preferences")
