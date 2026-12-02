"""Portable failed expectations and validated causal reports."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict, deque
from typing import Annotated, Any, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictStr,
    ValidationInfo,
    field_validator,
    model_validator,
)
from typing_extensions import Self

from ._immutable import freeze_json

DIAGNOSTIC_VERSION: Final = "1.0.0"
Outcome = Literal["failed", "unknown", "unsupported", "blocked"]
NonEmpty = Annotated[StrictStr, Field(min_length=1)]


def safe_value(value: Any) -> Any:
    """Copy JSON evidence, redact URL queries, and normalize nonfinite floats.

    Callers must omit secrets in other forms before constructing a diagnostic.
    Unsupported objects remain subject to Pydantic's JSON-value validation.
    """
    if isinstance(value, str):
        return re.sub(r"(https?://[^\s?]+)\?[^\s]+", r"\1?[redacted]", value)
    if isinstance(value, dict):
        return {str(key): safe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_value(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


class _Model(BaseModel):
    """Validate producer and receiver data through the same JSON contract."""

    model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True)

    @model_validator(mode="before")
    @classmethod
    def _sanitize(cls, value: Any) -> Any:
        """Sanitize before computing identities or explaining evidence."""
        return safe_value(value)

    @field_validator("*", mode="after")
    @classmethod
    def _freeze_fields(cls, value: Any) -> Any:
        """Protect nested evidence as well as top-level model assignments."""
        return freeze_json(value)


class Diagnostic(_Model):
    """Describe one expectation, its evidence, and an actionable next step."""

    code: NonEmpty
    message: NonEmpty
    expected: NonEmpty
    observed: dict[str, JsonValue]
    next_step: NonEmpty
    subject: dict[str, JsonValue] = Field(default_factory=dict)
    evidence: tuple[dict[str, JsonValue], ...] = ()
    outcome: Outcome = "failed"
    severity: Literal["error", "warning", "info"] = "error"
    caused_by: tuple[NonEmpty, ...] = ()
    # Wire v1 also permits opaque IDs supplied by older producers.
    id: NonEmpty = Field(default="", validate_default=False)

    @model_validator(mode="before")
    @classmethod
    def _wire_fields(cls, value: Any, info: ValidationInfo) -> Any:
        """Require complete serialized entries while allowing producer defaults."""
        if info.context and info.context.get("wire"):
            required = set(cls.model_fields)
            if not isinstance(value, dict) or not required.issubset(value):
                raise ValueError("Incomplete diagnostic definition")
        return value

    @model_validator(mode="after")
    def _identity(self) -> Self:
        """Keep generated IDs stable across presentation and cause linking."""
        if not self.id:
            content = json.dumps([self.code, self.subject, self.observed, self.evidence], sort_keys=True)
            object.__setattr__(self, "id", hashlib.sha256(content.encode()).hexdigest()[:24])
        return self

    def updated(self, **changes: Any) -> Diagnostic:
        """Validate replacements and recompute identity from the new evidence."""
        return Diagnostic.model_validate({**self.model_dump(exclude={"id"}), **changes})

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON wire representation, including the stable ID."""
        return self.model_dump(mode="json")


class DiagnosticReport(_Model):
    """Carry a causal graph and domain-owned facts across process boundaries.

    A supplied summary belongs to the producer and is preserved on receipt.
    Otherwise the report groups root causes into a bounded text explanation.
    Facts have JSON types; their meaning and validation belong to the producer.
    """

    schema_version: Literal["1.0.0"] = DIAGNOSTIC_VERSION
    diagnostics: tuple[Diagnostic, ...] = Field(max_length=2000)
    facts: dict[str, JsonValue] = Field(default_factory=dict)
    summary: Annotated[StrictStr, Field(max_length=16000)] | None = None

    @model_validator(mode="after")
    def _check_graph(self) -> Self:
        """Reject duplicate IDs, missing causes, and cycles without recursion."""
        by_id = {entry.id: entry for entry in self.diagnostics}
        if len(by_id) != len(self.diagnostics):
            raise ValueError("Duplicate diagnostic IDs")
        remaining = {key: set(entry.caused_by) for key, entry in by_id.items()}
        if any(not causes.issubset(by_id) for causes in remaining.values()):
            raise ValueError("Missing diagnostic cause")
        children: dict[str, list[str]] = {key: [] for key in by_id}
        for key, causes in remaining.items():
            for cause in causes:
                children[cause].append(key)
        ready = deque(key for key, causes in remaining.items() if not causes)
        visited = 0
        while ready:
            key = ready.popleft()
            visited += 1
            for child in children[key]:
                remaining[child].remove(key)
                if not remaining[child]:
                    ready.append(child)
        if visited != len(by_id):
            raise ValueError("Diagnostic cause cycle")
        if self.summary is None:
            object.__setattr__(self, "summary", _render(self.diagnostics))
        return self

    def render(self) -> str:
        """Return the producer's bounded human-readable explanation."""
        return self.summary or ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the versioned contract without dropping evidence."""
        return self.model_dump(mode="json")


def _render(diagnostics: tuple[Diagnostic, ...]) -> str:
    """Group root causes while retaining every affected subject in JSON."""
    groups: dict[str, list[Diagnostic]] = defaultdict(list)
    for diagnostic in diagnostics:
        if diagnostic.caused_by and diagnostic.outcome == "blocked":
            continue
        key = json.dumps(
            [
                diagnostic.code,
                diagnostic.message,
                diagnostic.expected,
                diagnostic.observed,
                diagnostic.next_step,
                diagnostic.outcome,
                diagnostic.severity,
            ],
            sort_keys=True,
        )
        groups[key].append(diagnostic)
    lines = []
    priority = {"error": 0, "warning": 1, "info": 2}
    for entries in sorted(groups.values(), key=lambda items: priority[items[0].severity]):
        first = entries[0]
        lines.append(f"{first.severity.upper()}: {first.message}")
        lines.append(f"Diagnostic code: {first.code}")
        locations = {json.dumps(entry.subject, sort_keys=True): _subject(entry.subject) for entry in entries}
        counts = Counter(locations.values())
        subjects = sorted(identity if counts[label] > 1 else label for identity, label in locations.items())
        lines.append(f"Affected ({len(subjects)}):")
        lines.extend(f"  - {subject}" for subject in subjects[:5])
        if len(subjects) > 5:
            lines.append(f"  and {len(subjects) - 5} more; see full diagnostics.")
        lines.append(f"Expected: {first.expected}")
        for key, value in first.observed.items():
            lines.append(f"{key.replace('_', ' ').capitalize()}: {_observed_text(value)}")
        lines.extend([f"Next step: {first.next_step}", ""])
    text = "\n".join(lines).strip()
    if len(text) > 12000:
        text = text[:11800].rsplit("\n", 1)[0] + "\nAdditional diagnoses are retained in the full report."
    return text


def _observed_text(value: JsonValue) -> str:
    """Show scalar text and named alternatives without JSON quoting or brackets."""
    if isinstance(value, str):
        text = value
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        text = ", ".join(str(item) for item in value) if value else "(none)"
    else:
        text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 800 else text[:750] + " ... (see full diagnostic report)"


def _subject(subject: dict[str, JsonValue]) -> str:
    """Prefer authorable locations over internal inventory hashes."""
    used = set()
    primary = [key for key in ("recording", "collection") if subject.get(key)]
    if not primary:
        primary = [key for key in ("asset", "path") if subject.get(key)]
    used.update(primary)
    location = "/".join(str(subject[key]) for key in primary)
    if not location and any(subject.get(key) is not None for key in ("row", "column", "layer")):
        location = "run"
    if subject.get("row") is not None:
        location += f" row {subject['row']}"
        used.add("row")
    if subject.get("column"):
        location += f" ({subject['column']})"
        used.add("column")
    if subject.get("layer"):
        location += f" layer {subject['layer']}"
        used.add("layer")
    extras = ", ".join(
        f"{key}={json.dumps(value, ensure_ascii=False, sort_keys=True)}"
        for key, value in sorted(subject.items())
        if key not in used and value is not None
    )
    return (f"{location} [{extras}]" if location and extras else location or extras) or "run"


def validate_report(report: Any) -> dict[str, Any]:
    """Validate a complete wire report while accepting unknown domain codes."""
    if not isinstance(report, dict) or not {"schema_version", "diagnostics", "facts", "summary"}.issubset(report):
        raise ValueError("Incomplete diagnostic report")
    if report["summary"] is None:
        raise ValueError("Invalid diagnostic summary")
    return DiagnosticReport.model_validate(report, context={"wire": True}).to_dict()


def combined_report(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine compatible report graphs and explanations without overwriting evidence.

    Identical entries and facts are deduplicated. Conflicting definitions or
    facts raise ValueError; keep independent worker reports when their scopes
    differ rather than interpreting their domain-specific facts here.
    """
    diagnostics: dict[str, Any] = {}
    facts: dict[str, Any] = {}
    summaries = []
    for report in reports:
        checked = validate_report(report)
        for entry in checked["diagnostics"]:
            _merge_value(diagnostics, entry["id"], entry, "diagnostic ID")
        for key, value in checked["facts"].items():
            _merge_value(facts, key, value, "fact key")
        summaries.append(checked["summary"])
    return DiagnosticReport(
        diagnostics=tuple(Diagnostic.model_validate(entry) for entry in diagnostics.values()),
        facts=facts,
        summary="\n\n".join(dict.fromkeys(summaries))[:16000],
    ).to_dict()


def _merge_value(values: dict[str, Any], key: str, value: Any, kind: str) -> None:
    """Require exact JSON equality, including Boolean versus numeric values."""
    if key in values and json.dumps(values[key], sort_keys=True) != json.dumps(value, sort_keys=True):
        raise ValueError(f"Conflicting {kind}: {key}")
    values[key] = value


class DiagnosticError(ValueError):
    """Stop a domain operation while retaining a machine-readable report."""

    def __init__(self, report: DiagnosticReport) -> None:
        self.diagnostic_report = report.to_dict()
        super().__init__(report.render())


class ReportedFailure(RuntimeError):
    """Propagate a validated remote report without interpreting its codes."""

    def __init__(self, report: dict[str, Any]) -> None:
        self.diagnostic_report = validate_report(report)
        super().__init__(self.diagnostic_report["summary"])
