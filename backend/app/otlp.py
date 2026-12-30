"""Decode OTLP/HTTP and project Claude telemetry onto fixed numeric measures."""

import base64
import datetime as dt
import hashlib
import json
import time
import zlib
from decimal import Decimal, InvalidOperation
from typing import Any

from google.protobuf.json_format import MessageToDict, ParseDict, ParseError
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.logs.v1 import logs_service_pb2 as logs
from opentelemetry.proto.collector.metrics.v1 import metrics_service_pb2 as metrics
from opentelemetry.proto.collector.trace.v1 import trace_service_pb2 as traces
from opentelemetry.proto.metrics.v1.metrics_pb2 import AGGREGATION_TEMPORALITY_DELTA

from app.retention import cutoff

MAX_RECORDS = 2000
MAX_CLOCK_SKEW_NS = 300 * 10**9
JSON = "application/json"
PROTO = "application/x-protobuf"
# Wire request, response, resource suffix, item list, partial success field.
SIGNALS: dict[str, tuple[Any, Any, str, str, str]] = {
    "logs": (
        logs.ExportLogsServiceRequest,
        logs.ExportLogsServiceResponse,
        "logs",
        "log_records",
        "rejected_log_records",
    ),
    "metrics": (
        metrics.ExportMetricsServiceRequest,
        metrics.ExportMetricsServiceResponse,
        "metrics",
        "metrics",
        "rejected_data_points",
    ),
    "traces": (
        traces.ExportTraceServiceRequest,
        traces.ExportTraceServiceResponse,
        "spans",
        "spans",
        "rejected_spans",
    ),
}

LOGS = {
    "api_request": "requests",
    "api_error": "api_errors",
    "user_prompt": "prompts",
    "tool_result": "tool_calls",
    "tool_decision": "tool_decisions",
    "skill_activated": "skills",
    "subagent_completed": "subagent_completions",
    "permission_mode_changed": "permission_changes",
    "mcp_server_connection": "mcp_connections",
    "safety_event": "safety_events",
}
SPANS = {
    "interaction": "interactions",
    "llm_request": "requests",
    "tool": "tool_calls",
    "hook": "hooks",
}
COUNTERS = {
    "cost.usage": "cost_usd",
    "session.count": "sessions",
    "pull_request.count": "pull_requests",
    "commit.count": "commits",
    "code_edit_tool.decision": "tool_decisions",
}
# Standard Claude metrics that no measure uses. Skipped, not counted as rejected.
UNUSED_METRICS = {"claude_code.active_time.total"}
TOKEN_TYPES = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cacheRead": "cache_read_tokens",
    "cacheCreation": "cache_creation_tokens",
}
LIMITS = {"cost_usd": 1_000_000, "duration_ms": 604_800_000}


class TooLarge(Exception):
    pass


def _wire_ids(obj: dict) -> dict:
    # OTLP JSON uses hex trace/span identifiers, protobuf JSON expects base64.
    for key in ("traceId", "spanId", "parentSpanId"):
        value = obj.get(key)
        if isinstance(value, str) and value:
            obj[key] = base64.b64encode(bytes.fromhex(value)).decode()
    return obj


def _decode(signal: str, body: bytes, media: str, compressed: bool, limit: int) -> Any:
    request_type, _, suffix, _, _ = SIGNALS[signal]
    request = request_type()
    if len(body) > limit:
        raise TooLarge
    try:
        if compressed:
            stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
            body = stream.decompress(body, limit + 1)
            if len(body) > limit:
                raise TooLarge
            if not stream.eof or stream.unused_data:
                raise ValueError
        if media == PROTO:
            request.ParseFromString(body)
        else:
            data = json.loads(body.decode(), object_hook=_wire_ids)
            if not isinstance(data, dict) or (data and "resource" + suffix.title() not in data):
                raise ValueError
            ParseDict(data, request, ignore_unknown_fields=True, max_recursion_depth=32)
    except (DecodeError, ParseError, zlib.error, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError from exc
    return request


def _attrs(values) -> dict:
    result = {}
    for attribute in values:
        kind = attribute.value.WhichOneof("value")
        if kind in {"string_value", "double_value", "int_value", "bool_value"}:
            result[attribute.key] = getattr(attribute.value, kind)
        else:
            result[attribute.key] = None
    return result


def _number(key: str, raw: Any) -> int | float:
    if isinstance(raw, bool) or len(str(raw)) > 48:
        raise ValueError
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError from exc
    if not value.is_finite() or not 0 <= value <= LIMITS.get(key, 1_000_000_000):
        raise ValueError
    if key in LIMITS:
        if value and value < Decimal("1e-15"):
            raise ValueError
        return float(value)
    if value != value.to_integral_value():
        raise ValueError
    return int(value)


def _counter(name: str, metric, point, attrs: dict) -> dict:
    if (
        metric.WhichOneof("data") != "sum"
        or metric.sum.aggregation_temporality != AGGREGATION_TEMPORALITY_DELTA
        or point.flags & 1
    ):
        raise ValueError
    if name == "token.usage":
        key = TOKEN_TYPES[attrs["type"]]
    elif name == "lines_of_code.count":
        key = {"added": "lines_added", "removed": "lines_removed"}[attrs["type"]]
    else:
        key = COUNTERS[name]
    field = point.WhichOneof("value")
    if not field:
        raise ValueError
    result = {key: _number(key, getattr(point, field))}
    if key == "tool_decisions" and attrs.get("decision") == "reject":
        result["rejections"] = result[key]
    return result


def _event(name: str, attrs: dict, span) -> dict:
    key = (SPANS if span is not None else LOGS)[name]
    if name == "mcp_server_connection":
        key = {
            "connected": "mcp_connections",
            "failed": "mcp_failures",
            "disconnected": "mcp_disconnects",
        }[attrs["status"]]
    result: dict[str, int | float] = {key: 1}
    if key == "requests":
        for field in (*TOKEN_TYPES.values(), "cost_usd"):
            if field in attrs:
                result[field] = _number(field, attrs[field])
        if attrs.get("request_status") == "failed" or (span is not None and span.status.code == 2):
            result["api_errors"] = 1
    if key == "tool_calls":
        tool = attrs.get("tool_name_safe") or attrs.get("tool_name")
        if tool in {"Agent", "Task"}:
            result["subagents"] = 1
        if tool == "Skill":
            result["skill_calls"] = 1
    if key == "tool_decisions" and attrs.get("decision") == "reject":
        result["rejections"] = 1
    if span is not None and span.end_time_unix_nano:
        elapsed = span.end_time_unix_nano - span.start_time_unix_nano
        result["duration_ms"] = _number("duration_ms", elapsed / 1_000_000)
    elif "duration_ms" in attrs:
        result["duration_ms"] = _number("duration_ms", attrs["duration_ms"])
    return result


def _session(attrs: dict) -> str | None:
    session = attrs.get("session.id")
    if isinstance(session, str) and 0 < len(session) <= 256:
        return hashlib.sha256(session.encode()).hexdigest()
    return None


def _observation(signal, item, point, resource_session, origin, first, latest_ns) -> dict:
    attrs = _attrs(point.attributes)
    session = _session(attrs) or resource_session
    if signal == "logs":
        raw = item.event_name or attrs.get("event.name")
        if not isinstance(raw, str):
            raise ValueError
        name = raw.removeprefix("claude_code.")
        timestamp = item.time_unix_nano or item.observed_time_unix_nano
        measures = _event(name, attrs, None)
    else:
        if not item.name.startswith("claude_code."):
            raise ValueError
        name = item.name.removeprefix("claude_code.")
        if signal == "metrics":
            timestamp = point.time_unix_nano
            measures = _counter(name, item, point, attrs)
        else:
            timestamp = point.start_time_unix_nano
            measures = _event(name, attrs, point)
    if signal == "traces" and point.end_time_unix_nano > latest_ns:
        raise ValueError
    if not timestamp or timestamp > latest_ns:
        raise ValueError
    occurred = dt.datetime(1970, 1, 1, tzinfo=dt.UTC) + dt.timedelta(microseconds=timestamp // 1000)
    if first and occurred.date() < first:
        raise ValueError
    # Hash each record independently so regrouping batches on retry is harmless.
    # The digest distinguishes simultaneous points with different metric dimensions.
    digest = origin.copy()
    digest.update(json.dumps([signal, name, session]).encode())
    digest.update(point.SerializeToString(deterministic=True))
    return dict(
        fingerprint=digest.hexdigest(),
        signal=signal,
        name=name,
        session_hash=session,
        occurred_at=occurred,
        date=occurred.date(),
        measures=measures,
    )


def normalize(signal: str, body: bytes, media: str, compressed: bool, limit: int, days: int):
    request = _decode(signal, body, media, compressed, limit)
    _, response_type, suffix, items, rejected_field = SIGNALS[signal]
    latest_ns = time.time_ns() + MAX_CLOCK_SKEW_NS
    first = cutoff(days) if days else None
    rows: list[dict] = []
    rejected = 0
    for resource in getattr(request, "resource_" + suffix):
        session = _session(_attrs(resource.resource.attributes))
        # Use fixed-size digests to separate identical data from different producers
        # without copying resource or instrumentation metadata into storage.
        producer = hashlib.sha256(resource.resource.SerializeToString(deterministic=True))
        for scope in getattr(resource, "scope_" + suffix):
            origin = hashlib.sha256(producer.digest())
            origin.update(
                hashlib.sha256(scope.scope.SerializeToString(deterministic=True)).digest()
            )
            for item in getattr(scope, items):
                if signal == "metrics":
                    kind = item.WhichOneof("data")
                    if not kind:
                        raise ValueError
                    points = getattr(item, kind).data_points
                else:
                    points = (item,)
                if len(rows) + rejected + len(points) > MAX_RECORDS:
                    raise TooLarge
                if signal == "metrics" and item.name in UNUSED_METRICS:
                    continue
                for point in points:
                    try:
                        rows.append(
                            _observation(signal, item, point, session, origin, first, latest_ns)
                        )
                    except (KeyError, ValueError):
                        rejected += 1
    response = response_type()
    if rejected:
        setattr(response.partial_success, rejected_field, rejected)
        response.partial_success.error_message = "Unsupported, invalid or expired records"
    payload = (
        response.SerializeToString()
        if media == PROTO
        else json.dumps(MessageToDict(response)).encode()
    )
    return rows, payload, rejected
