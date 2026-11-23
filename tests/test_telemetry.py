from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace

from fastapi.testclient import TestClient
from opentelemetry.context import Context

from service.app import create_app, create_trace_sampler
from service.store import MemoryStore


class RecordingSpan:
    def __init__(self) -> None:
        self.attributes: dict[str, object] = {}

    def set_attribute(self, name: str, value: object) -> None:
        self.attributes[name] = value

    def set_status(self, status: object) -> None:
        del status

    def record_exception(self, exception: Exception) -> None:
        del exception

    def get_span_context(self) -> SimpleNamespace:
        return SimpleNamespace(is_valid=False)


class RecordingTracer:
    def __init__(self) -> None:
        self.span = RecordingSpan()

    @contextmanager
    def start_as_current_span(self, name: str) -> Iterator[RecordingSpan]:
        del name
        yield self.span


def test_http_span_uses_route_template_without_customer_id(monkeypatch) -> None:
    import service.app as app_module

    tracer = RecordingTracer()
    monkeypatch.setattr(app_module, "_TRACER", tracer)

    with TestClient(create_app(store=MemoryStore())) as client:
        response = client.get("/customers/private-customer-42/preferences")

    assert response.status_code == 404
    assert tracer.span.attributes["http.route"] == "/customers/{customer_id}/preferences"
    assert "url.path" not in tracer.span.attributes
    assert "private-customer-42" not in str(tracer.span.attributes)


def test_trace_sampler_accepts_local_zero_and_full_sampling(monkeypatch) -> None:
    context = Context()

    monkeypatch.setenv("OTEL_TRACE_SAMPLING_RATIO", "0")
    unsampled = create_trace_sampler().should_sample(context, 1, "test").decision.name
    assert unsampled == "DROP"

    monkeypatch.setenv("OTEL_TRACE_SAMPLING_RATIO", "1")
    sampled = create_trace_sampler().should_sample(context, 1, "test").decision.name
    assert sampled == "RECORD_AND_SAMPLE"


def test_trace_sampler_rejects_out_of_range_configuration(monkeypatch) -> None:
    monkeypatch.setenv("OTEL_TRACE_SAMPLING_RATIO", "1.1")

    try:
        create_trace_sampler()
    except ValueError as error:
        assert "OTEL_TRACE_SAMPLING_RATIO" in str(error)
    else:
        raise AssertionError("Invalid trace sampling ratio should be rejected")
