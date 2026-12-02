"""File failure classification shared by readers and execution hosts."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike, fspath
from typing import Any, Literal

from .models import Diagnostic, DiagnosticError, DiagnosticReport, ReportedFailure


def file_diagnostic(
    error: Exception,
    path: str | PathLike[str] | None = None,
    *,
    role: str | None = None,
    asset: str | None = None,
    operation: Literal["read", "write"] | None = None,
    expected: str | None = None,
    next_step: str | None = None,
    malformed: bool = False,
) -> Diagnostic | None:
    """Classify known file failures; unknown operations never imply missing input data.

    Callers set ``malformed`` only around a parser whose exception contract is
    known. Parser payloads and exception messages are deliberately omitted: they
    can contain source data, including credentials or an entire malformed row.
    """
    filename = getattr(error, "filename", None)
    location = fspath(filename) if isinstance(filename, (str, PathLike)) else None
    requested = fspath(path) if path is not None else None
    label = role or ("input" if operation == "read" else "output" if operation == "write" else "file or directory")
    if isinstance(error, FileNotFoundError):
        kind, description = "missing", "A required path could not be found."
        action = "Check that the path and its parent directories exist and the required assets are mounted."
        if operation == "read":
            description = f"A required file or directory for {label} is missing."
            action = (
                "Check the selected asset and path. If they are correct, "
                "ask the asset producer to restore the missing file."
            )
        elif operation == "write":
            action = "Check the output path and ensure its parent directory exists and is writable."
    elif isinstance(error, PermissionError):
        kind, description = "permission_denied", f"Access was denied while accessing {label}."
        action = "Check file permissions and whether the required assets are shared with the person running the job."
        if operation == "write":
            action = "Choose a writable output directory and check its permissions."
    elif isinstance(error, (IsADirectoryError, NotADirectoryError)):
        kind, description = "path_type", f"A path for {label} has the wrong file or directory type."
        action = "Check that each path names the expected file or directory."
    elif operation == "read" and (malformed or isinstance(error, (json.JSONDecodeError, UnicodeDecodeError))):
        kind, description = "invalid_format", f"The {label} file could not be decoded or parsed."
        action = "Check the file format and encoding. Restore or regenerate the file if it is incomplete or malformed."
    else:
        return None
    observed: dict[str, Any] = {"exception_type": type(error).__name__}
    if isinstance(error, OSError) and error.errno is not None:
        observed["errno"] = error.errno
    if isinstance(error, json.JSONDecodeError):
        observed.update(line=error.lineno, column=error.colno)
    if isinstance(error, UnicodeDecodeError):
        observed["encoding"] = error.encoding
    if operation is not None:
        observed["operation"] = operation
    if requested is not None:
        observed["requested_path"] = requested
    if location is not None:
        observed["path"] = location
    return Diagnostic(
        code=f"files.{kind}",
        message=description,
        expected=expected
        or (f"A readable, valid {label} file." if operation == "read" else "An accessible path of the expected type."),
        observed=observed,
        next_step=next_step or action,
        subject={"asset": asset, "path": location or requested, "role": role},
        evidence=({"asset": asset, "path": requested},) if requested is not None else (),
        outcome="failed" if operation == "read" and kind != "permission_denied" else "unknown",
    )


@contextmanager
def input_file(
    path: str | PathLike[str],
    *,
    role: str = "input",
    asset: str | None = None,
    expected: str | None = None,
    next_step: str | None = None,
    malformed_errors: tuple[type[Exception], ...] = (),
) -> Iterator[None]:
    """Attach a file's purpose around its read/parse operation and retain its cause.

    Optional reads stay optional: apply this context only after the caller has
    chosen to require a file. Supply additional parser exception types explicitly;
    unrelated errors and existing diagnostic exceptions pass through unchanged.
    """
    try:
        yield
    except (DiagnosticError, ReportedFailure):
        raise
    except Exception as error:
        diagnostic = file_diagnostic(
            error,
            path,
            role=role,
            asset=asset,
            operation="read",
            expected=expected,
            next_step=next_step,
            malformed=isinstance(error, malformed_errors),
        )
        if diagnostic is None:
            raise
        raise DiagnosticError(DiagnosticReport(diagnostics=(diagnostic,))) from error
