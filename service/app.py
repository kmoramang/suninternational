from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from opentelemetry import trace
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.trace import Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from service.consent import ConsentChecker, ConsentClient, ConsentDenied, ConsentUnavailable
from service.models import Preferences
from service.store import PostgresStore, PreferenceStore

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("moramang")

REQUESTS = Counter(
    "moramang_http_requests_total",
    "HTTP requests served by the Moramang preferences API",
    ("method", "route", "status_class"),
)
REQUEST_DURATION = Histogram(
    "moramang_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ("method", "route", "status_class"),
    buckets=(0.025, 0.05, 0.1, 0.2, 0.4, 0.75, 1.0, 2.5, 5.0),
)

_CUSTOMER_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_IGNORED_ROUTES = {"/healthz", "/readyz", "/metrics"}


def create_trace_sampler() -> ParentBased:
    try:
        ratio = float(os.getenv("OTEL_TRACE_SAMPLING_RATIO", "0.1"))
    except ValueError as exc:
        raise ValueError("OTEL_TRACE_SAMPLING_RATIO must be a number from 0 to 1") from exc
    if not 0 <= ratio <= 1:
        raise ValueError("OTEL_TRACE_SAMPLING_RATIO must be between 0 and 1")
    return ParentBased(root=TraceIdRatioBased(ratio))


def configure_tracing() -> None:
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(
        resource=Resource.create(
            {"service.name": os.getenv("OTEL_SERVICE_NAME", "moramang-preferences")}
        ),
        sampler=create_trace_sampler(),
    )
    if os.getenv("OTEL_ENABLED", "false").lower() == "true":
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(
                    endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://tempo:4317"),
                    insecure=True,
                )
            )
        )
    trace.set_tracer_provider(provider)


configure_tracing()
_TRACER = trace.get_tracer("moramang.preferences")


def create_app(
    store: PreferenceStore | None = None,
    consent: ConsentChecker | None = None,
) -> FastAPI:
    preference_store = store or PostgresStore(
        os.getenv(
            "DATABASE_URL",
            "postgresql://moramang:moramang@localhost:5432/moramang",
        )
    )
    consent_client = consent or ConsentClient(
        os.getenv("CONSENT_REGISTRY_URL", "http://localhost:8081"),
        timeout_seconds=float(os.getenv("CONSENT_TIMEOUT_SECONDS", "0.25")),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(preference_store.start)
        try:
            await consent_client.start()
            yield
        finally:
            await consent_client.close()
            await asyncio.to_thread(preference_store.close)

    app = FastAPI(
        title="Moramang customer preferences",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.store = preference_store
    app.state.consent = consent_client

    @app.middleware("http")
    async def observe_request(request: Request, call_next: Any) -> Response:
        started = time.perf_counter()
        status_code = 500
        route = request.url.path if request.url.path in _IGNORED_ROUTES else "/unmatched"

        with _TRACER.start_as_current_span("http.server") as span:
            span.set_attribute("http.request.method", request.method)
            try:
                response = await call_next(request)
                status_code = response.status_code
            except Exception as exc:
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                raise
            finally:
                matched_route = request.scope.get("route")
                if matched_route is not None and matched_route.path not in _IGNORED_ROUTES:
                    route = matched_route.path
                span.set_attribute("http.route", route)
                if route != "/unmatched" and route not in _IGNORED_ROUTES:
                    labels = {
                        "method": request.method,
                        "route": route,
                        "status_class": f"{status_code // 100}xx",
                    }
                    REQUESTS.labels(**labels).inc()
                    REQUEST_DURATION.labels(**labels).observe(time.perf_counter() - started)
                span.set_attribute("http.response.status_code", status_code)
                if status_code >= 500:
                    span.set_status(Status(StatusCode.ERROR))

            context = span.get_span_context()
            if context.is_valid:
                response.headers["X-Trace-Id"] = f"{context.trace_id:032x}"
            return response

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def ready() -> Response:
        try:
            ready_now = await asyncio.to_thread(preference_store.ready)
        except Exception as exc:
            logger.exception("database_readiness_failed")
            raise HTTPException(status_code=503, detail="Database unavailable") from exc
        if not ready_now:
            raise HTTPException(status_code=503, detail="Database unavailable")
        return Response(status_code=204)

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/customers/{customer_id}/preferences")
    async def get_preferences(customer_id: str) -> dict[str, Any]:
        validate_customer_id(customer_id)
        record = await asyncio.to_thread(preference_store.get, customer_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Preferences not found")
        return record

    @app.put("/customers/{customer_id}/preferences")
    async def put_preferences(customer_id: str, body: Preferences) -> dict[str, Any]:
        validate_customer_id(customer_id)
        preferences = body.model_dump()
        try:
            await consent_client.check(customer_id, preferences)
        except ConsentUnavailable as exc:
            logger.warning(
                "consent_registry_unavailable",
                extra={"event": "dependency_failure", "dependency": "consent_registry"},
            )
            raise HTTPException(
                status_code=503,
                detail="Consent registry unavailable; preferences were not changed",
                headers={"Retry-After": "1"},
            ) from exc
        except ConsentDenied as exc:
            raise HTTPException(status_code=403, detail="Consent request denied") from exc
        return await asyncio.to_thread(preference_store.put, customer_id, preferences)

    return app


def validate_customer_id(customer_id: str) -> None:
    if not _CUSTOMER_ID.fullmatch(customer_id):
        raise HTTPException(
            status_code=422,
            detail="customerId must be 1-64 ASCII letters, digits, underscores, or hyphens",
        )


app = create_app()
