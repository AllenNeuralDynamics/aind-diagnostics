"""JSON-compatible containers that reject ordinary in-place mutation."""

from __future__ import annotations

from typing import Any, NoReturn

from typing_extensions import Self


def _reject_mutation(*args: Any, **kwargs: Any) -> NoReturn:
    """Keep stored evidence consistent with generated identities and summaries."""
    raise TypeError("Diagnostic JSON values are immutable; construct an updated diagnostic or a new report")


class _FrozenDict(dict[str, Any]):
    """Retain dict/JSON interoperability while protecting validated contents."""

    __setitem__ = _reject_mutation
    __delitem__ = _reject_mutation
    __ior__ = _reject_mutation
    clear = _reject_mutation
    pop = _reject_mutation
    popitem = _reject_mutation
    setdefault = _reject_mutation
    update = _reject_mutation

    def __copy__(self) -> Self:
        """Share immutable values when copying a model."""
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        """Avoid rebuilding immutable containers through their mutation methods."""
        return self


class _FrozenList(list[Any]):
    """Keep JSON array behavior without mutable evidence escaping a model."""

    __setitem__ = _reject_mutation
    __delitem__ = _reject_mutation
    __iadd__ = _reject_mutation
    __imul__ = _reject_mutation
    append = _reject_mutation
    clear = _reject_mutation
    extend = _reject_mutation
    insert = _reject_mutation
    pop = _reject_mutation
    remove = _reject_mutation
    reverse = _reject_mutation
    sort = _reject_mutation

    def __copy__(self) -> Self:
        """Share immutable values when copying a model."""
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        """Avoid rebuilding immutable containers through their mutation methods."""
        return self


def freeze_json(value: Any) -> Any:
    """Detach and recursively protect validated JSON without changing its wire shape."""
    if isinstance(value, dict):
        return _FrozenDict({key: freeze_json(item) for key, item in value.items()})
    if isinstance(value, list):
        return _FrozenList(freeze_json(item) for item in value)
    if isinstance(value, tuple):
        return tuple(freeze_json(item) for item in value)
    return value
