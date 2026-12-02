"""Context annotations that leave exception types and diagnoses unchanged."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import JsonValue, TypeAdapter

from .models import safe_value

_CONTEXT = TypeAdapter(dict[str, JsonValue])


@contextmanager
def error_context(**context: JsonValue) -> Iterator[None]:
    """Attach JSON context to a raised exception without classifying or replacing it.

    Annotations are ordered from the innermost scope outward. A scope describes
    where an error surfaced, not necessarily the path or operation that failed.
    Hosts can retain these annotations alongside existing reports. Annotation is
    best effort for exception classes that prohibit custom attributes.
    """
    values = _CONTEXT.validate_python(safe_value(context))
    try:
        yield
    except Exception as error:
        previous = getattr(error, "diagnostic_context", ())
        if not isinstance(previous, tuple):
            previous = ()
        try:
            error.diagnostic_context = (*previous, values)  # type: ignore[attr-defined]
        except (AttributeError, TypeError):
            pass
        raise
