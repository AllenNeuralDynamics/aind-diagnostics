"""Regression cases retained from the original dataclass implementation."""

import json

import pytest

from aind_diagnostics import Diagnostic, DiagnosticReport


def _diagnostic(**kwargs):
    return Diagnostic(
        code="example.required_input",
        message="The required input could not be read.",
        expected="Readable input metadata.",
        observed={"error_type": "PermissionError"},
        next_step="Check the worker's access to the selected asset.",
        **kwargs,
    )


def test_grouped_roots_preserve_every_location_and_hide_cascades():
    roots = tuple(_diagnostic(subject={"collection": f"ProbeA-{i}"}) for i in range(12))
    consequence = _diagnostic().updated(
        code="example.selection_blocked",
        message="Selection could not run.",
        outcome="blocked",
        caused_by=tuple(d.id for d in roots),
    )
    report = DiagnosticReport(diagnostics=(*roots, consequence))
    text = report.render()
    assert text.count("The required input could not be read.") == 1
    assert "Affected (12)" in text
    assert "7 more" in text
    assert "Selection could not run" not in text
    assert len(report.to_dict()["diagnostics"]) == 13
    restored = DiagnosticReport(
        diagnostics=tuple(
            Diagnostic(**{k: v for k, v in item.items() if k != "id"})
            for item in json.loads(json.dumps(report.to_dict()))["diagnostics"]
        )
    )
    assert restored.render() == text


@pytest.mark.parametrize("defect", ["missing", "cycle", "duplicate"])
def test_broken_cause_graph_cannot_silently_hide_errors(defect):
    root = _diagnostic()
    if defect == "duplicate":
        entries = (root, root)
    else:
        entries = (root.updated(caused_by=(root.id if defect == "cycle" else "absent",)),)
    with pytest.raises(ValueError):
        DiagnosticReport(diagnostics=entries)


def test_nested_credentials_are_redacted_without_breaking_ids_or_json():
    root = _diagnostic(subject={"path": "https://host/object?token=secret"})
    child = _diagnostic().updated(
        code="example.blocked",
        caused_by=(root.id,),
        outcome="blocked",
    )
    encoded = DiagnosticReport(diagnostics=(root, child)).to_dict()
    assert "token=secret" not in json.dumps(encoded)
    restored = DiagnosticReport(
        diagnostics=tuple(Diagnostic(**{k: v for k, v in item.items() if k != "id"}) for item in encoded["diagnostics"])
    )
    assert restored.diagnostics[0].id == root.id
    assert restored.diagnostics[1].caused_by == child.caused_by


def test_errors_precede_warnings_and_annotation_locations_remain_visible():
    warning = _diagnostic(subject={"collection": "ProbeA"}).updated(severity="warning")
    error = _diagnostic(
        subject={
            "path": "annotations.json",
            "layer": "Track1",
            "column": "histology_track_id",
        }
    )
    text = DiagnosticReport(diagnostics=(warning, error)).render()
    assert text.index("annotations.json") < text.index("  - ProbeA")
    assert text.index("ERROR:") < text.index("WARNING:")
    assert "Track1" in text
    assert "histology_track_id" in text


def test_large_report_has_bounded_summary_and_complete_evidence():
    entries = tuple(_diagnostic().updated(observed={"detail": str(i) * 1000}) for i in range(100))
    report = DiagnosticReport(diagnostics=entries).to_dict()
    assert len(report["summary"]) <= 12000
    assert len(report["diagnostics"]) == 100
