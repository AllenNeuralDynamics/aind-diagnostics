"""File readers retain context without guessing blame or copying source data."""

import json

import pytest

from aind_diagnostics import DiagnosticError, file_diagnostic, input_file


def test_required_missing_file_retains_role_path_asset_and_original_cause(tmp_path):
    path = tmp_path / "inventory.json"
    with pytest.raises(DiagnosticError) as caught, input_file(path, role="recording inventory", asset="raw-123"):
        path.read_text()
    diagnostic = caught.value.diagnostic_report["diagnostics"][0]
    assert diagnostic["code"] == "files.missing"
    assert diagnostic["subject"] == {"asset": "raw-123", "path": str(path), "role": "recording inventory"}
    assert diagnostic["observed"]["operation"] == "read"
    assert isinstance(caught.value.__cause__, FileNotFoundError)
    assert "recording inventory" in str(caught.value)


def test_decoder_failure_reports_location_without_source_payload(tmp_path):
    path = tmp_path / "metadata.json"
    path.write_text('{\n"password": "private value",\n broken\n}')
    with pytest.raises(DiagnosticError) as caught, input_file(path, role="acquisition metadata"):
        json.loads(path.read_text())
    wire = caught.value.diagnostic_report
    assert wire["diagnostics"][0]["code"] == "files.invalid_format"
    assert wire["diagnostics"][0]["observed"]["line"] == 3
    assert "private value" not in json.dumps(wire)
    assert "password" not in json.dumps(wire)
    assert isinstance(caught.value.__cause__, json.JSONDecodeError)


def test_permissions_are_unknown_and_not_called_missing(tmp_path):
    path = tmp_path / "processing.json"
    error = PermissionError(13, "denied", str(path))
    diagnostic = file_diagnostic(error, operation="read", role="metadata")
    assert diagnostic.code == "files.permission_denied"
    assert diagnostic.outcome == "unknown"
    assert "missing" not in diagnostic.message


def test_boundary_fallback_does_not_mistake_missing_output_parent_for_bad_input():
    error = FileNotFoundError(2, "missing parent", "/results/probe/file.npy")
    diagnostic = file_diagnostic(error)
    assert diagnostic.code == "files.missing"
    assert diagnostic.outcome == "unknown"
    assert "input" not in diagnostic.message
    assert "producer" not in diagnostic.next_step
    output = file_diagnostic(error, operation="write")
    assert "output" in output.next_step


@pytest.mark.parametrize(
    "error", [IsADirectoryError(21, "directory", "/data/a"), NotADirectoryError(20, "file", "/data/b")]
)
def test_wrong_path_type_has_its_own_diagnosis(error):
    assert file_diagnostic(error).code == "files.path_type"


def test_encoding_and_explicit_parser_errors_do_not_copy_exception_payloads():
    with pytest.raises(DiagnosticError) as caught, input_file("a.csv"):
        b"\xffprivate-data".decode("utf-8")
    assert "private-data" not in json.dumps(caught.value.diagnostic_report)

    class SchemaFailure(ValueError):
        pass

    with pytest.raises(DiagnosticError) as caught, input_file("a.csv", malformed_errors=(SchemaFailure,)):
        raise SchemaFailure("entire source row including a secret")
    assert caught.value.diagnostic_report["diagnostics"][0]["code"] == "files.invalid_format"
    assert "secret" not in json.dumps(caught.value.diagnostic_report)


def test_arbitrary_value_errors_and_transient_io_errors_are_not_reclassified():
    error = ValueError("algorithm failed")
    with pytest.raises(ValueError) as caught, input_file("a.npy"):
        raise error
    assert caught.value is error
    assert file_diagnostic(json.JSONDecodeError("invalid", "source", 0)) is None
    assert file_diagnostic(OSError(5, "IO failure", "/data/a")) is None


def test_nested_context_keeps_specific_report_and_both_paths():
    with (
        pytest.raises(DiagnosticError) as caught,
        input_file("/data/asset", role="histology"),
        input_file("/data/asset/processing.json", role="processing metadata"),
    ):
        raise FileNotFoundError(2, "missing", "/data/asset/processing.json")
    assert caught.value.diagnostic_report["diagnostics"][0]["subject"]["role"] == "processing metadata"


def test_path_redaction_and_actual_failing_path_override_container_context():
    error = FileNotFoundError(2, "missing", "/data/asset/processing.json")
    diagnosis = file_diagnostic(error, "/data/asset", role="histology", operation="read")
    assert diagnosis.subject["path"] == "/data/asset/processing.json"
    assert diagnosis.observed["requested_path"] == "/data/asset"
    diagnosis = file_diagnostic(error, "https://host/asset?token=secret", operation="read")
    assert "secret" not in json.dumps(diagnosis.to_dict())
