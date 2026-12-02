import hashlib
import json

import pytest
from pydantic import ValidationError

from aind_diagnostics import (
    Diagnostic,
    DiagnosticError,
    DiagnosticReport,
    ReportedFailure,
    combined_report,
    validate_report,
)


def diagnostic(**changes):
    values = {
        "code": "input.missing",
        "message": "The requested input is absent.",
        "expected": "One matching input.",
        "observed": {"available": ["ProbeB"]},
        "next_step": "Check the requested collection.",
    }
    return Diagnostic(**{**values, **changes})


def test_wire_roundtrip_and_schema():
    root = diagnostic()
    child = root.updated(code="plan.blocked", caused_by=[root.id], outcome="blocked")
    report = DiagnosticReport(diagnostics=(root, child), facts={"rows": 2})
    encoded = report.to_dict()
    assert validate_report(json.loads(json.dumps(encoded))) == encoded
    assert DiagnosticReport.model_json_schema()["properties"]["schema_version"]["const"] == "1.0.0"
    assert "plan.blocked" not in report.render()
    assert DiagnosticError(report).diagnostic_report == encoded
    assert str(ReportedFailure(encoded)) == report.render()


def test_identity_matches_v1_and_ignores_wording_and_causes():
    root = diagnostic()
    content = json.dumps([root.code, root.subject, root.observed, root.evidence], sort_keys=True)
    assert root.id == hashlib.sha256(content.encode()).hexdigest()[:24]
    assert root.updated(message="Reworded", outcome="blocked", caused_by=["other"]).id == root.id
    assert root.updated(observed={"available": []}).id != root.id


def test_redaction_and_json_values():
    root = diagnostic(observed={"url": "https://example.org/data?token=secret", "number": float("nan")})
    encoded = DiagnosticReport(diagnostics=(root,), facts={"nested": [root.observed]}).to_dict()
    assert "secret" not in json.dumps(encoded)
    assert root.observed["number"] == "nan"
    json.dumps(encoded, allow_nan=False)
    with pytest.raises(ValidationError):
        diagnostic(observed={"object": object()})


@pytest.mark.parametrize(
    "changes",
    [{"code": ""}, {"message": 12}, {"outcome": "bad"}, {"severity": "bad"}, {"caused_by": [""]}, {"typo": True}],
)
def test_invalid_definitions(changes):
    with pytest.raises(ValidationError):
        diagnostic(**changes)


def test_graph_rejects_missing_duplicate_and_cyclic_causes():
    root = diagnostic()
    for entries in [(root, root), (root.updated(caused_by=["absent"]),), (root.updated(caused_by=[root.id]),)]:
        with pytest.raises(ValidationError):
            DiagnosticReport(diagnostics=entries)


def test_deep_causal_graph_is_iterative():
    entries = []
    for index in range(1500):
        entries.append(diagnostic(subject={"row": index}, caused_by=[entries[-1].id] if entries else []))
    assert len(validate_report(DiagnosticReport(diagnostics=entries).to_dict())["diagnostics"]) == 1500


def test_producer_summary_and_opaque_legacy_ids_survive():
    entry = diagnostic(id="legacy-producer-id")
    encoded = DiagnosticReport(diagnostics=(entry,), summary="Producer explanation").to_dict()
    assert validate_report(encoded) == encoded


@pytest.mark.parametrize(
    "change",
    [{"schema_version": "2.0.0"}, {"summary": None}, {"summary": "x" * 16001}, {"diagnostics": "bad"}, {"facts": []}],
)
def test_invalid_wire(change):
    encoded = DiagnosticReport(diagnostics=()).to_dict()
    with pytest.raises(ValueError):
        validate_report({**encoded, **change})


def test_wire_requires_envelope_but_accepts_domain_facts_and_unknown_codes():
    with pytest.raises(ValueError):
        validate_report({"diagnostics": []})
    report = DiagnosticReport(
        diagnostics=(diagnostic(code="another.domain.new_check"),), facts={"domain_specific": {"value": 2}}
    ).to_dict()
    assert validate_report(report) == report
    assert combined_report([report, report]) == report


def test_wire_entries_require_serialized_fields():
    report = DiagnosticReport(diagnostics=(diagnostic(),)).to_dict()
    report["diagnostics"][0].pop("id")
    with pytest.raises(ValueError, match="Incomplete diagnostic definition"):
        validate_report(report)


def test_render_groups_locations_and_bounds_console_text():
    entries = tuple(diagnostic(subject={"row": index, "column": "probe_file"}) for index in range(10))
    report = DiagnosticReport(diagnostics=entries)
    assert "Affected (10)" in report.render()
    assert "5 more" in report.render()
    assert len(report.to_dict()["diagnostics"]) == 10
    entries = tuple(diagnostic(observed={"detail": str(index) * 1000}) for index in range(100))
    assert len(DiagnosticReport(diagnostics=entries).render()) <= 12000


def test_render_gives_each_affected_row_its_own_line_and_ends_with_action():
    entries = tuple(diagnostic(subject={"row": index, "collection": "ProbeA"}) for index in (10, 11))
    text = DiagnosticReport(diagnostics=entries).render()
    assert text == (
        "ERROR: The requested input is absent.\n"
        "Diagnostic code: input.missing\n"
        "Affected (2):\n"
        "  - ProbeA row 10\n"
        "  - ProbeA row 11\n"
        "Expected: One matching input.\n"
        "Available: ProbeB\n"
        "Next step: Check the requested collection."
    )


@pytest.mark.parametrize(
    "observed,expected",
    [
        ({"available": ["ProbeB", "ProbeC"]}, "Available: ProbeB, ProbeC"),
        ({"available": []}, "Available: (none)"),
        ({"detail": "Access denied"}, "Detail: Access denied"),
        ({"count": 0}, "Count: 0"),
        ({"enabled": False}, "Enabled: false"),
        ({"detail": {"name": "input"}}, 'Detail: {"name": "input"}'),
    ],
)
def test_render_preserves_observation_meaning_without_unnecessary_json(observed, expected):
    report = DiagnosticReport(diagnostics=(diagnostic(observed=observed),))
    assert expected in report.render()
    assert report.to_dict()["diagnostics"][0]["observed"] == observed


def test_render_marks_truncated_observations_and_retains_full_evidence():
    detail = "x" * 1000
    report = DiagnosticReport(diagnostics=(diagnostic(observed={"detail": detail}),))
    assert "... (see full diagnostic report)" in report.render()
    assert report.diagnostics[0].observed["detail"] == detail
