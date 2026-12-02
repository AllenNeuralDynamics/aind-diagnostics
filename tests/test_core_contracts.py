"""Regression tests for evidence integrity and truthful aggregation/rendering."""

import copy
import json

import pytest

from aind_diagnostics import DiagnosticReport, combined_report, validate_report

from .test_models import diagnostic


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.observed.__setitem__("other", 1),
        lambda d: d.observed.update({"other": 1}),
        lambda d: d.observed.clear(),
        lambda d: d.observed.pop("nested"),
        lambda d: d.observed.popitem(),
        lambda d: d.observed.setdefault("other", 1),
        lambda d: d.observed.__ior__({"other": 1}),
        lambda d: d.observed.__delitem__("nested"),
        lambda d: d.observed["nested"][0].__setitem__("count", 2),
        lambda d: d.observed["nested"].append(2),
        lambda d: d.observed["nested"].extend([2]),
        lambda d: d.observed["nested"].insert(0, 2),
        lambda d: d.observed["nested"].pop(),
        lambda d: d.observed["nested"].clear(),
        lambda d: d.observed["nested"].remove({"count": 1}),
        lambda d: d.observed["nested"].reverse(),
        lambda d: d.observed["nested"].sort(),
        lambda d: d.observed["nested"].__iadd__([2]),
        lambda d: d.observed["nested"].__imul__(2),
        lambda d: d.observed["nested"].__setitem__(0, 2),
        lambda d: d.observed["nested"].__delitem__(slice(None)),
        lambda d: d.subject.__setitem__("unit", "other"),
        lambda d: d.evidence[0].__setitem__("path", "other"),
    ],
)
def test_nested_evidence_cannot_leave_stale_ids_or_summaries(mutate):
    entry = diagnostic(observed={"nested": [{"count": 1}]}, evidence=({"path": "a.json"},))
    report = DiagnosticReport(diagnostics=(entry,))
    original = report.to_dict()
    with pytest.raises(TypeError, match="immutable"):
        mutate(entry)
    assert report.to_dict() == original
    assert validate_report(report.to_dict()) == original


def test_report_facts_and_defaults_are_protected_too():
    report = DiagnosticReport(diagnostics=(), facts={"progress": {"completed": [1]}})
    with pytest.raises(TypeError, match="immutable"):
        report.facts["progress"]["completed"].append(2)
    for value in (diagnostic().subject, DiagnosticReport(diagnostics=()).facts):
        with pytest.raises(TypeError, match="immutable"):
            value["new"] = 1


def test_inputs_and_wire_exports_do_not_alias_stored_evidence():
    source = {"nested": [{"count": 1}]}
    entry = diagnostic(observed=source)
    report = DiagnosticReport(diagnostics=(entry,), facts=source)
    original = report.to_dict()
    source["nested"][0]["count"] = 99
    exported = report.model_dump(mode="python")
    exported["diagnostics"][0]["observed"]["nested"].clear()
    report.to_dict()["facts"]["nested"].append(2)
    assert report.to_dict() == original
    assert json.loads(report.model_dump_json()) == original
    assert copy.copy(report).to_dict() == original
    assert copy.deepcopy(report).to_dict() == original
    assert report.model_copy(deep=True).to_dict() == original
    assert entry.updated(observed={"nested": []}).id != entry.id


@pytest.mark.parametrize(
    "changes", [{"severity": "info"}, {"message": "Another explanation"}, {"caused_by": ["cause"]}]
)
def test_same_id_different_definitions_are_never_silently_replaced(changes):
    entry = diagnostic()
    other = entry.updated(**changes)
    if changes.get("caused_by"):
        cause = diagnostic(code="test.cause", id="cause")
        second = DiagnosticReport(diagnostics=(cause, other)).to_dict()
    else:
        second = DiagnosticReport(diagnostics=(other,)).to_dict()
    first = DiagnosticReport(diagnostics=(entry,)).to_dict()
    with pytest.raises(ValueError, match="Conflicting diagnostic ID"):
        combined_report([first, second])
    assert combined_report([first, first]) == first


@pytest.mark.parametrize("left,right", [(1, 2), (1, True), ({"a": 1}, {"b": 2}), ([1], [2])])
def test_conflicting_facts_require_the_caller_to_keep_the_report_scopes(left, right):
    first = DiagnosticReport(diagnostics=(), facts={"rows": left}).to_dict()
    second = DiagnosticReport(diagnostics=(), facts={"rows": right}).to_dict()
    with pytest.raises(ValueError, match="Conflicting fact key"):
        combined_report([first, second])


def test_compatible_aggregation_preserves_graph_facts_and_producer_summaries():
    root = diagnostic()
    child = diagnostic(code="test.blocked", caused_by=(root.id,), outcome="blocked")
    first = DiagnosticReport(diagnostics=(root,), facts={"rows": 2}, summary="Producer's explanation").to_dict()
    second = DiagnosticReport(diagnostics=(root, child), facts={"rows": 2, "done": False}).to_dict()
    result = combined_report([first, second])
    assert [entry["id"] for entry in result["diagnostics"]] == [root.id, child.id]
    assert result["facts"] == {"rows": 2, "done": False}
    assert first["summary"] in result["summary"]
    assert validate_report(result) == result


def test_generic_subjects_remain_distinct_and_other_fields_are_not_hidden_by_a_collection():
    entries = tuple(diagnostic(subject={"unit": unit, "attempt": 0, "active": False}) for unit in ("job-A", "job-B"))
    text = DiagnosticReport(diagnostics=entries).render()
    assert "Affected (2)" in text
    assert "job-A" in text and "job-B" in text
    assert "attempt=0" in text and "active=false" in text
    entries = tuple(diagnostic(subject={"collection": "ProbeA", "unit": unit}) for unit in ("day-1", "day-2"))
    text = DiagnosticReport(diagnostics=entries).render()
    assert "Affected (2)" in text
    assert "day-1" in text and "day-2" in text


def test_generic_subject_rendering_is_independent_of_key_order():
    entry = diagnostic(subject={"unit": "one", "stage": "extract"})
    other = diagnostic(subject={"stage": "extract", "unit": "one"})
    assert DiagnosticReport(diagnostics=(entry,)).render() == DiagnosticReport(diagnostics=(other,)).render()


def test_distinct_subjects_with_identical_pretty_labels_are_disambiguated():
    entries = tuple(diagnostic(subject={"collection": value}) for value in (1, "1"))
    text = DiagnosticReport(diagnostics=entries).render()
    assert "Affected (2)" in text
    assert '{"collection": 1}' in text and '{"collection": "1"}' in text


def test_a_causal_link_hides_only_blocked_cascades_not_actionable_failures():
    warning = diagnostic(severity="warning", message="Optional metadata is absent")
    error = diagnostic(code="test.error", message="Cannot execute", caused_by=(warning.id,))
    blocked = diagnostic(
        code="test.blocked", message="Later stage could not run", caused_by=(error.id,), outcome="blocked"
    )
    text = DiagnosticReport(diagnostics=(warning, error, blocked)).render()
    assert "ERROR: Cannot execute" in text
    assert "WARNING: Optional metadata is absent" in text
    assert text.index("ERROR:") < text.index("WARNING:")
    assert "Later stage could not run" not in text
