"""Read the request and its observations without importing tool payloads."""

from dataclasses import dataclass
import json
from pathlib import Path
import re


SOURCE_VALUES = {
    "approval": frozenset({"accepted", "rejected"}),
    "target": frozenset({"committed", "rolled_back"}),
    "gateway": frozenset({"succeeded", "execution_failed", "execution_uncertain"}),
    "host": frozenset({"delivered", "interrupted"}),
    "caller": frozenset({"acknowledged"}),
}
REPLY_SOURCES = frozenset({"host", "caller"})
SCOPE_FIELDS = ("system", "revision", "environment", "request")
TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
MAX_BYTES = 1_048_576


class EvidenceError(ValueError):
    """The case cannot be read as a set of observations."""


@dataclass(frozen=True)
class Scope:
    system: str
    revision: str
    environment: str
    request: str


@dataclass(frozen=True)
class Observation:
    id: str
    scope: Scope
    source: str
    outcome: str
    reply_id: str | None = None


@dataclass(frozen=True)
class Case:
    scope: Scope
    observations: tuple[Observation, ...]
    reply_id: str | None = None


def _exact_fields(value, fields, location):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise EvidenceError(f"{location}: expected fields {', '.join(fields)}")


def _token(value, location):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise EvidenceError(f"{location}: expected an identifier of 1 to 80 characters")
    return value


def _scope(value, location):
    _exact_fields(value, SCOPE_FIELDS, location)
    return Scope(**{key: _token(value[key], f"{location}.{key}") for key in SCOPE_FIELDS})


def parse_case(value) -> Case:
    version = value.get("schema_version") if isinstance(value, dict) else None
    if type(version) is not int or version not in {1, 2}:
        raise EvidenceError("case.schema_version: expected 1 or 2")
    base_fields = ("schema_version", "scope", "observations")
    _exact_fields(value, base_fields + (("reply_id",) if version == 2 else ()), "case")
    scope = _scope(value["scope"], "case.scope")
    reply_id = _token(value["reply_id"], "case.reply_id") if version == 2 else None
    if not isinstance(value["observations"], list):
        raise EvidenceError("case.observations: expected an array")
    observations = {}
    for index, record in enumerate(value["observations"], start=1):
        location = f"observation {index}"
        source = record.get("source") if isinstance(record, dict) else None
        if not isinstance(source, str) or source not in SOURCE_VALUES:
            raise EvidenceError(f"{location}.source: unknown source")
        if source == "caller" and version == 1:
            raise EvidenceError(f"{location}.source: caller observations require version 2")
        on_reply = version == 2 and source in REPLY_SOURCES
        fields = ("id", "scope", "source", "outcome")
        _exact_fields(record, fields + (("reply_id",) if on_reply else ()), location)
        record_id = _token(record["id"], f"{location}.id")
        if record_id in observations:
            raise EvidenceError(f"{location}: duplicate observation ID")
        record_scope = _scope(record["scope"], f"{location}.scope")
        outcome = record["outcome"]
        if not isinstance(outcome, str) or outcome not in SOURCE_VALUES[source]:
            raise EvidenceError(f"{location}.outcome: invalid for this source")
        observed_reply = _token(record["reply_id"], f"{location}.reply_id") if on_reply else None
        observations[record_id] = Observation(
            record_id, record_scope, source, outcome, observed_reply
        )
    return Case(scope, tuple(sorted(observations.values(), key=lambda record: record.id)), reply_id)


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError("JSON contains a duplicate field")
        result[key] = value
    return result


def read_case(path: Path) -> Case:
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise EvidenceError("case is larger than 1 MiB")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_keys)
    except EvidenceError:
        raise
    except (ValueError, RecursionError):
        raise EvidenceError("case must contain a valid JSON object") from None
    return parse_case(data)
