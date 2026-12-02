"""Structured diagnostics for scientific data processing."""

from importlib.metadata import PackageNotFoundError, version

from .files import file_diagnostic, input_file
from .models import (
    DIAGNOSTIC_VERSION,
    Diagnostic,
    DiagnosticError,
    DiagnosticReport,
    Outcome,
    ReportedFailure,
    combined_report,
    safe_value,
    validate_report,
)

__all__ = [
    "DIAGNOSTIC_VERSION",
    "Diagnostic",
    "DiagnosticError",
    "DiagnosticReport",
    "Outcome",
    "ReportedFailure",
    "combined_report",
    "file_diagnostic",
    "input_file",
    "safe_value",
    "validate_report",
]

try:
    __version__ = version("aind-diagnostics")
except PackageNotFoundError:
    # imported without being installed: valid PEP 440, below every release, and plainly not one
    __version__ = "0+unknown"
