"""Classification states observed facts rather than guessing intent."""

import json

import pytest

from aind_diagnostics import Diagnostic, DiagnosticError, DiagnosticReport, error_context, file_diagnostic


def test_missing_path_without_filename_retains_the_only_actionable_detail():
    error = FileNotFoundError("registration is missing reg_0GenericAffine.mat in /data/registration")
    diagnosis = file_diagnostic(error)
    assert diagnosis.code == "files.missing"
    assert "reg_0GenericAffine.mat" in diagnosis.observed["detail"]
    assert diagnosis.subject == {}
    assert diagnosis.outcome == "unknown"


def test_context_cannot_turn_an_output_failure_into_an_input_failure():
    error = PermissionError(13, "output denied", "/results/temporary.npy")
    with pytest.raises(PermissionError) as caught, error_context(path="/data/metadata.json", role="metadata"):
        raise error
    assert caught.value is error
    diagnosis = file_diagnostic(error)
    assert diagnosis.subject["path"] == "/results/temporary.npy"
    assert "read" not in diagnosis.observed and "operation" not in diagnosis.observed
    assert "asset" not in diagnosis.next_step and "input" not in diagnosis.message
    assert error.diagnostic_context == ({"path": "/data/metadata.json", "role": "metadata"},)


@pytest.mark.parametrize(
    "error", [IsADirectoryError(21, "directory", "/data/a"), NotADirectoryError(20, "file", "/data/b")]
)
def test_wrong_path_type_has_its_own_diagnosis(error):
    assert file_diagnostic(error).code == "files.path_type"


def test_algorithm_and_parser_errors_are_not_classified_as_filesystem_failures():
    for error in (
        ValueError("algorithm failed"),
        TypeError("bug"),
        json.JSONDecodeError("bad", "private data", 0),
        OSError(5, "IO"),
    ):
        assert file_diagnostic(error) is None
        with pytest.raises(type(error)) as caught, error_context(path="a.npy"):
            raise error
        assert caught.value is error


def test_nested_context_preserves_both_scopes_without_guessing_which_one_failed():
    error = FileNotFoundError(2, "missing dependency", "/data/b.json")
    with pytest.raises(FileNotFoundError), error_context(role="discovery"), error_context(path="/data/a.json"):
        raise error
    assert error.diagnostic_context == ({"path": "/data/a.json"}, {"role": "discovery"})
    assert file_diagnostic(error).subject["path"] == "/data/b.json"


def test_existing_diagnostic_is_annotated_without_changing_its_report():
    report = DiagnosticReport(
        diagnostics=(
            Diagnostic(
                code="test.check",
                message="Invalid schema",
                expected="Valid schema",
                observed={},
                next_step="Fix schema",
            ),
        )
    )
    error = DiagnosticError(report)
    with pytest.raises(DiagnosticError) as caught, error_context(path="a.json"):
        raise error
    assert caught.value is error
    assert error.diagnostic_report == report.to_dict()
    assert error.diagnostic_context == ({"path": "a.json"},)


def test_context_and_filesystem_details_redact_url_queries():
    error = FileNotFoundError("Missing https://host/object?token=secret")
    with pytest.raises(FileNotFoundError), error_context(source="https://host/asset?token=secret"):
        raise error
    assert "secret" not in json.dumps(error.diagnostic_context)
    assert "secret" not in json.dumps(file_diagnostic(error).to_dict())


def test_filesystem_detail_is_bounded_and_retains_native_path():
    error = FileNotFoundError(2, "x" * 10000, "/data/actual.json")
    diagnosis = file_diagnostic(error)
    assert len(diagnosis.observed["detail"]) <= 2000
    assert diagnosis.subject["path"] == "/data/actual.json"
