"""Structured diagnostics for scientific data processing."""

from importlib.metadata import PackageNotFoundError, version

from .context import error_context
from .files import file_diagnostic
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
    "error_context",
    "file_diagnostic",
    "safe_value",
    "validate_report",
]

try:
    __version__ = version("aind-diagnostics")
except PackageNotFoundError:
    # imported without being installed: valid PEP 440, below every release, and plainly not one
    __version__ = "0+unknown"
