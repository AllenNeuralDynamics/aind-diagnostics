"""Conservative diagnoses from filesystem exception facts."""

from __future__ import annotations

from os import PathLike, fspath
from typing import Any

from .models import Diagnostic


def file_diagnostic(error: Exception) -> Diagnostic | None:
    """Describe known filesystem failures without inferring input or output intent.

    Preserve the bounded exception detail even when a reader supplied a message
    instead of OSError.filename. Format-specific parser failures belong to the
    reader that knows which format and operation were attempted.
    """
    if isinstance(error, FileNotFoundError):
        kind, message = "missing", "A filesystem operation could not find a required path."
        action = "Check the failing path and its parent directories against the intended location."
    elif isinstance(error, PermissionError):
        kind, message = "permission_denied", "A filesystem operation was denied access."
        action = "Check the permissions needed for the operation on the failing path."
    elif isinstance(error, (IsADirectoryError, NotADirectoryError)):
        kind, message = "path_type", "A path has the wrong file or directory type for the operation."
        action = "Check which path components must be files or directories."
    else:
        return None
    observed: dict[str, Any] = {"exception_type": type(error).__name__, "detail": str(error)[:2000]}
    if error.errno is not None:
        observed["errno"] = error.errno
    paths = {}
    for attribute in ("filename", "filename2"):
        path = getattr(error, attribute, None)
        if isinstance(path, (str, PathLike)):
            paths[attribute] = fspath(path)
    observed.update(paths)
    return Diagnostic(
        code=f"files.{kind}",
        message=message,
        expected="The filesystem operation can access paths of the required type.",
        observed=observed,
        next_step=action,
        subject={"path": paths["filename"]} if "filename" in paths else {},
        outcome="unknown",
    )
