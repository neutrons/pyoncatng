"""Helpers for grouping run rows, free of NiceGUI imports.

A grouping function receives one row (the read-only mapping of one run) and returns the key of the group that the run
belongs to.
"""

from typing import Any, Callable, Mapping, Sequence, Tuple

Row = Mapping[str, Any]

# Default run-dict key holding the run ID, used by the First and Last columns.
DEFAULT_RUN_IDKEY = "ID"


def _as_group_key(value: Any) -> str:
    """Convert the result of a grouping function to a group key: ``None`` becomes ``""``, otherwise ``str(value)``."""
    return "" if value is None else str(value)


def by_pv(pv: str) -> Callable[[Row], str]:
    """Return a grouping function that groups runs by the value of one processing variable.

    Runs without a value for the processing variable (``None``) and runs whose value is the empty string share the
    group whose key is ``""``. Whitespace is not stripped.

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

    def grouping_function(row: Row) -> str:
        return _as_group_key(row[pv])

    grouping_function.__qualname__ = f"by_pv({pv!r})"
    return grouping_function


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
