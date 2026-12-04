"""Helpers for grouping run rows, free of NiceGUI imports.

A grouping function receives one row (the dictionary of one run) and returns the key of the group that the run
belongs to. The key keeps the type that the function returns. A key must be text or a scalar value:
:func:`guard_grouping_function` replaces a non-text iterable or an unhashable value with ``None`` and logs it.
"""

import functools
import logging
from collections.abc import Iterable
from typing import Any, Callable, Dict, Mapping, Sequence, Tuple

Row = Mapping[str, Any]

# A run dictionary that a table stores, and to which its owner may add keys.
RowDict = Dict[str, Any]

# The shared logger of the package. Handlers and levels belong to the application.
logger = logging.getLogger("PYONCATNG")

# Longest text of a value in a log record, including the trailing "..." of a value that is cut.
_MAX_VALUE_TEXT = 80

_NON_TEXT_ITERABLE_MESSAGE = "Grouping function %s returned %s, a non-text iterable; the run joins the None group."
_UNHASHABLE_MESSAGE = "Grouping function %s returned %s, an unhashable value; the run joins the None group."

# Attribute that marks a function already wrapped by `guard_grouping_function`.
_GUARDED = "_pyoncatng_guarded"

# Default run-dict key holding the run ID, used by the First and Last columns.
DEFAULT_RUN_IDKEY = "ID"


def function_name(function: Callable[..., Any]) -> str:
    """Return the ``__qualname__`` of ``function``, or its ``repr`` if it has none (``functools.partial``, objects)."""
    name = getattr(function, "__qualname__", None)
    if isinstance(name, str):
        return name
    try:
        return repr(function)
    except Exception:  # noqa: BLE001 - a callable whose __repr__ raises must not break the table
        return type(function).__name__


def short_repr(value: Any) -> str:
    """Return ``repr(value)``, cut to at most 80 characters, the last three of a cut text being ``...``.

    If ``repr`` raises, return the name of the type of ``value``, so that reporting a problem cannot cause another.
    """
    try:
        text = repr(value)
    except Exception:  # noqa: BLE001 - an object whose __repr__ raises must not break the table
        return type(value).__name__
    return text if len(text) <= _MAX_VALUE_TEXT else text[: _MAX_VALUE_TEXT - 3] + "..."


def is_non_text_iterable(value: Any) -> bool:
    """Tell whether ``value`` is an iterable other than ``str``: a tuple, list, dict, set, ``bytes``, and so on."""
    return not isinstance(value, str) and isinstance(value, Iterable)


def _is_unhashable(value: Any) -> bool:
    """Tell whether ``hash(value)`` raises ``TypeError``."""
    try:
        hash(value)
    except TypeError:
        return True
    return False


def guard_grouping_function(function: Callable[[Row], Any]) -> Callable[[Row], Any]:
    """Wrap a grouping function so that it returns only text or scalar keys.

    A result that is a non-text iterable (a tuple, list, dict, set, ``bytes``, and so on) or an unhashable value is
    replaced by ``None``, and one error record is written to the ``"PYONCATNG"`` logger. The record names the function
    and the value, not the run. Any other result, including ``None`` and ``NaN``, is returned as it is and is not
    logged. An exception of ``function`` is not caught.

    The wrapper keeps the ``__qualname__`` of ``function``. A function that is already guarded is returned as it is,
    so that applying the guard twice does not log twice.

    Parameters
    ----------
    function
        The grouping function to wrap.
    """
    # The marker holds the guarded function itself. ``functools.wraps`` copies the marker into a user's wrapper,
    # where it points to the wrapped function, so the identity test fails and the wrapper is guarded again.
    if getattr(function, _GUARDED, None) is function:
        return function

    @functools.wraps(function)
    def guarded(row: Row) -> Any:
        result = function(row)
        if is_non_text_iterable(result):
            logger.error(_NON_TEXT_ITERABLE_MESSAGE, function_name(function), short_repr(result))
            return None
        if _is_unhashable(result):
            logger.error(_UNHASHABLE_MESSAGE, function_name(function), short_repr(result))
            return None
        return result

    setattr(guarded, _GUARDED, guarded)
    return guarded


def by_pv(pv: str) -> Callable[[Row], Any]:
    """Return a grouping function that groups runs by the value of one processing variable.

    The key is the value of the processing variable as it is, so numbers stay numbers. A run without a value for the
    processing variable (``None``) is not given the key ``""``: ``None`` and ``""`` are different keys. A value that
    is a non-text iterable, such as a tuple, a list, or a dict, becomes ``None`` and is logged once. Whitespace is not
    stripped.

    Parameters
    ----------
    pv
        Key of the row that holds the processing variable.

    Raises
    ------
    ValueError
        If ``pv`` is not a non-empty string. The error is raised when ``by_pv`` is called, not when the returned
        function is called. The returned function raises ``KeyError`` for a row without the key.
    """
    if not isinstance(pv, str) or not pv:
        raise ValueError(f"pv must be a non-empty string, got {pv!r}.")

    def grouping_function(row: Row) -> Any:
        return row[pv]

    grouping_function.__qualname__ = f"by_pv({pv!r})"
    return guard_grouping_function(grouping_function)


def run_id(row: Row, run_idkey: str) -> int:
    """Return the run ID of ``row`` as an ``int``.

    Parameters
    ----------
    row : Mapping[str, Any]
        A run dictionary.
    run_idkey : str
        Key of ``row`` holding the run ID.

    Returns
    -------
    int
        ``row[run_idkey]``, cast to ``int`` if it is a ``str``.

    Raises
    ------
    ValueError
        If the key is missing, or the value is neither an ``int`` nor a ``str``
        that ``int()`` accepts. ``bool`` values are rejected.
    """
    if run_idkey not in row:
        raise ValueError(f"row is missing the run_idkey {run_idkey!r}: {dict(row)!r}.")
    value = row[run_idkey]
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            pass
    raise ValueError(f"run ID {run_idkey!r} must be an int or a str that int() accepts, got {value!r}.")


def _tag(function: Callable[[Sequence[Row]], Any], run_idkey: str) -> Callable[[Sequence[Row]], Any]:
    """Record on ``function`` the run-ID key that it reads, so that a table can check it against its own."""
    setattr(function, "run_idkey", run_idkey)
    return function


def min_id(run_idkey: str = DEFAULT_RUN_IDKEY) -> Callable[[Sequence[Row]], int]:
    """Return a summary function that gives the smallest run ID among the member rows of a group.

    Parameters
    ----------
    run_idkey
        Key of the rows that holds the run ID. A table whose ``run_idkey`` differs rejects the function.
    """

    def summary(rows: Sequence[Row]) -> int:
        return min(run_id(row, run_idkey) for row in rows)

    summary.__qualname__ = f"min_id({run_idkey!r})"
    return _tag(summary, run_idkey)


def max_id(run_idkey: str = DEFAULT_RUN_IDKEY) -> Callable[[Sequence[Row]], int]:
    """Return a summary function that gives the largest run ID among the member rows of a group.

    Parameters
    ----------
    run_idkey
        Key of the rows that holds the run ID. A table whose ``run_idkey`` differs rejects the function.
    """

    def summary(rows: Sequence[Row]) -> int:
        return max(run_id(row, run_idkey) for row in rows)

    summary.__qualname__ = f"max_id({run_idkey!r})"
    return _tag(summary, run_idkey)


def value_of_first(key: str, run_idkey: str = DEFAULT_RUN_IDKEY) -> Callable[[Sequence[Row]], Any]:
    """Return a summary function that gives ``row[key]`` of the member with the smallest run ID.

    Parameters
    ----------
    key
        Key of the rows whose value is shown.
    run_idkey
        Key of the rows that holds the run ID. A table whose ``run_idkey`` differs rejects the function.

    Raises
    ------
    ValueError
        If ``key`` is not a non-empty string. The error is raised when ``value_of_first`` is called, not when the
        returned function is called. The returned function raises ``KeyError`` if the member with the smallest run
        ID lacks ``key``.
    """
    if not isinstance(key, str) or not key:
        raise ValueError(f"key must be a non-empty string, got {key!r}.")

    def summary(rows: Sequence[Row]) -> Any:
        return min(rows, key=lambda row: run_id(row, run_idkey))[key]

    summary.__qualname__ = f"value_of_first({key!r})"
    return _tag(summary, run_idkey)


# Columns that follow the group column by default: the label and the function of each, in display order.
DEFAULT_SUMMARY_COLUMNS: Tuple[Tuple[str, Callable[[Sequence[Row]], Any]], ...] = (
    ("First", min_id()),
    ("Last", max_id()),
    ("Size", len),
)
