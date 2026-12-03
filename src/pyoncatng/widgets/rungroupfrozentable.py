"""A read-only NiceGUI table that shows one row per group of ONCat runs.

``RunGroupFrozenTable`` groups run dictionaries by the value of a grouping
function of each row and displays one summary row per group, with the columns
``[group_column, *summary labels]``, which are ``[group_column, "First", "Last", "Size"]`` by default.
It is a :class:`nicegui.ui.card` that holds a private
:class:`~pyoncatng.widgets.runtable.RunTable` (composition, as in
``IPTSTable``), so the grid keeps every ``RunTable`` interaction rule (read-only
cells, locked first column, movable remaining columns, no row sorting, no row
dragging, multi-row selection) while the widget exposes none of the methods that
replace the grid's data.

The widget cannot be changed after it is created:

* ``rows`` holds deep copies of the input rows, each stored as a read-only
  mapping (:class:`types.MappingProxyType`). Nested dicts become read-only
  mappings and nested lists become tuples.
* ``groups`` is a tuple of tuples of indexes into ``rows``.
* ``group_keys`` is the tuple of group keys, aligned with ``groups``.
* ``rows``, ``groups``, ``group_keys``, ``grouping_function``, ``group_column``,
  ``run_idkey``, ``summary_columns``, and ``errors`` are read-only properties.

The selection accessors read ``"_group_index"`` from the selected grid rows and
then return values from ``groups`` and ``rows``, never from the grid's row data.

The constructor rejects empty ``rows``, so that an empty list passed by mistake is
reported. ``RunGroupFrozenTable.empty(group_column=...)`` creates a table with the
column headers and no rows for the cases where an empty table is intended.
"""

import copy
import logging
from types import MappingProxyType
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, cast

from nicegui import ui

from pyoncatng.core.grouping import (
    DEFAULT_RUN_IDKEY,
    DEFAULT_SUMMARY_COLUMNS,
    Row,
    _as_group_key,
    guard_grouping_function,
    run_id,
)
from pyoncatng.widgets.runtable import RunTable

# Hidden row-data field holding the index of a visible row's group in `groups`.
GROUP_INDEX_KEY = "_group_index"

# Hidden row-data field holding the labels of the summary cells that could not be computed.
ERRORS_KEY = "_errors"

# Text shown in a summary cell that could not be computed.
ERROR_TEXT = "ERROR"

logger = logging.getLogger("PYONCATNG")

Group = Tuple[int, ...]

# A summary column: its label and the function of the member rows of a group that gives the displayed value.
SummaryColumn = Tuple[str, Callable[[Sequence[Row]], Any]]


# -- pure helpers (unit-testable without a UI context) -----------------------


def freeze(value: Any) -> Any:
    """Return a read-only version of ``value``.

    Mappings become :class:`types.MappingProxyType` views over new dicts, lists
    and tuples become tuples, and sets become frozensets, recursively. Other
    values are returned as they are. Call this on a deep copy so that no other
    reference to the underlying containers exists.

    Parameters
    ----------
    value : Any
        The value to convert.

    Returns
    -------
    Any
        A read-only mapping if ``value`` is a mapping, a tuple if it is a list
        or tuple, a frozenset if it is a set, and ``value`` itself otherwise.
    """
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(freeze(item) for item in value)
    return value


def validate_group_column(
    group_column: str, labels: Sequence[str] = tuple(label for label, _ in DEFAULT_SUMMARY_COLUMNS)
) -> None:
    """Check the name of the first column.

    Parameters
    ----------
    group_column : str
        Name of the first column. It shares the grid row with the summary columns and the hidden fields, so it must
        not be one of their names.
    labels : Sequence[str], optional
        Labels of the summary columns. Defaults to those of ``DEFAULT_SUMMARY_COLUMNS``.

    Raises
    ------
    ValueError
        If ``group_column`` is not a non-empty string, is one of ``labels``, or is ``"_group_index"`` or
        ``"_errors"``.
    """
    if not isinstance(group_column, str) or not group_column:
        raise ValueError(f"group_column must be a non-empty string, got {group_column!r}.")
    if group_column in labels or group_column in (GROUP_INDEX_KEY, ERRORS_KEY):
        raise ValueError(f"group_column {group_column!r} is reserved and cannot be used.")


def validate_summary_columns(
    summary_columns: Sequence[SummaryColumn], group_column: str, run_idkey: str = DEFAULT_RUN_IDKEY
) -> Tuple[SummaryColumn, ...]:
    """Check the summary columns and return them as a tuple.

    Parameters
    ----------
    summary_columns : Sequence[tuple of (str, Callable)]
        Label and function of each column. An empty sequence is valid.
    group_column : str
        Name of the first column, which a label must not repeat.
    run_idkey : str, optional
        Key holding the run ID. A function tagged with another key (see :func:`pyoncatng.min_id`) is rejected.

    Returns
    -------
    tuple of (str, Callable)
        The pairs, in the order given.

    Raises
    ------
    ValueError
        If ``summary_columns`` is not a sequence of pairs (``None`` is rejected), a label is empty, not a string,
        repeated, equal to ``group_column``, or is ``"_group_index"`` or ``"_errors"``, a function is not callable,
        or a function reads run IDs from a key other than ``run_idkey``.
    """
    if (
        summary_columns is None
        or isinstance(summary_columns, (str, bytes))
        or not isinstance(summary_columns, Sequence)
    ):
        raise ValueError(f"summary_columns must be a sequence of (label, function) pairs, got {summary_columns!r}.")
    validated: List[SummaryColumn] = []
    seen = set()
    for pair in summary_columns:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError(f"each summary column must be a (label, function) pair, got {pair!r}.")
        label, function = pair
        if not isinstance(label, str) or not label:
            raise ValueError(f"a summary column label must be a non-empty string, got {label!r}.")
        if label in seen:
            raise ValueError(f"summary column label {label!r} is repeated.")
        if label in (group_column, GROUP_INDEX_KEY, ERRORS_KEY):
            raise ValueError(f"summary column label {label!r} is reserved: it is the group column or a hidden field.")
        if not callable(function):
            raise ValueError(f"the function of summary column {label!r} must be callable, got {function!r}.")
        function_key = getattr(function, "run_idkey", None)
        if function_key is not None and function_key != run_idkey:
            raise ValueError(
                f"summary column {label!r} reads run IDs from {function_key!r}, but the table uses "
                f"run_idkey={run_idkey!r}. Build the column with the matching key, for example min_id({run_idkey!r})."
            )
        seen.add(label)
        validated.append((label, function))
    return tuple(validated)


def validate_grouping_function(grouping_function: Callable[[Row], Any]) -> None:
    """Check that ``grouping_function`` is callable.

    Raises
    ------
    ValueError
        If ``grouping_function`` is not callable.
    """
    if not callable(grouping_function):
        raise ValueError(f"grouping_function must be callable, got {grouping_function!r}.")


def compute_group_keys(rows: Sequence[Row], grouping_function: Callable[[Row], Any]) -> Tuple[Any, ...]:
    """Call ``grouping_function`` once per row and return the group keys.

    Parameters
    ----------
    rows : Sequence[Mapping[str, Any]]
        The run dictionaries to group.
    grouping_function : Callable[[Mapping[str, Any]], Any]
        Function that returns the key of the group of a row. The key keeps its type. The function is wrapped with
        :func:`~pyoncatng.core.grouping.guard_grouping_function`, so a non-text iterable or an unhashable result
        becomes ``None`` and is logged. A ``NaN`` result also becomes ``None``, without a record, so that every run
        without a usable key joins one group.

    Returns
    -------
    tuple
        One key per row, in the order of ``rows``.

    Raises
    ------
    ValueError
        If ``grouping_function`` raises for a row. The message names the row index, and the original error is the
        cause.
    """
    if len(rows) == 0:
        return ()
    guarded = guard_grouping_function(grouping_function)
    keys: List[Any] = []
    for index, row in enumerate(rows):
        try:
            key = guarded(row)
        except Exception as error:
            raise ValueError(f"grouping_function failed for rows[{index}]: {error!r}") from error
        keys.append(None if isinstance(key, float) and key != key else key)
    return tuple(keys)


def validate_rows(
    rows: Sequence[Row],
    run_idkey: str = DEFAULT_RUN_IDKEY,
    *,
    allow_empty: bool = False,
) -> None:
    """Check ``rows`` against the construction rules.

    Parameters
    ----------
    rows : Sequence[Mapping[str, Any]]
        The run dictionaries to check.
    run_idkey : str, optional
        Key every row must contain, with a valid run ID. Defaults to ``"ID"``.
    allow_empty : bool, optional
        If true, empty ``rows`` are accepted. Defaults to false. Only :meth:`RunGroupFrozenTable.empty` sets it.

    Raises
    ------
    ValueError
        If ``rows`` is empty and ``allow_empty`` is false, or a run ID is missing or not convertible to ``int``.
    """
    if len(rows) == 0 and not allow_empty:
        raise ValueError("rows must not be empty.")
    for row in rows:
        run_id(row, run_idkey)


def build_groups(keys: Sequence[Any]) -> Tuple[Tuple[Group, ...], Tuple[Any, ...]]:
    """Group the row indexes by exact equality of their keys.

    Parameters
    ----------
    keys : Sequence
        The group key of each row, as returned by :func:`compute_group_keys`.

    Returns
    -------
    groups : tuple of tuple of int
        One tuple of ascending row indexes per group. Groups are ordered by the first occurrence of their key.
    group_keys : tuple
        The key of each group, aligned with ``groups``.
    """
    indexes: Dict[Any, List[int]] = {}
    for index, key in enumerate(keys):
        indexes.setdefault(key, []).append(index)
    return tuple(tuple(members) for members in indexes.values()), tuple(indexes)


def _describe(error: Exception) -> str:
    """Return ``"<type>: <text>"`` for ``error``, or just the type if the text of the error cannot be computed."""
    try:
        return f"{type(error).__name__}: {error}"
    except Exception:  # noqa: BLE001 - an exception whose __str__ raises must not break the table
        return type(error).__name__


def build_group_rows(
    rows: Sequence[Row],
    groups: Sequence[Group],
    group_keys: Sequence[Any],
    group_column: str,
    *,
    summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Build one visible grid row per group.

    Parameters
    ----------
    rows : Sequence[Mapping[str, Any]]
        The run dictionaries that ``groups`` indexes into.
    groups : Sequence[tuple of int]
        Groups of indexes into ``rows``, as returned by :func:`build_groups`.
    group_keys : Sequence
        The key of each group, aligned with ``groups``.
    group_column : str
        Name of the first column, which shows the key of the group.
    summary_columns : Sequence[tuple of (str, Callable)], optional
        Label and function of each summary column. Each function receives the member rows of one group. Defaults to
        ``DEFAULT_SUMMARY_COLUMNS``.

    Returns
    -------
    tuple of (list of dict, list of str)
        One dict per group, in the order of ``groups``, holding the group key under ``group_column``, the value of
        each summary column under its label (the result of the function, converted with ``str()``, and blank for
        ``None``), the hidden
        ``"_group_index"``, and the hidden ``"_errors"``, the labels of the cells that could not be computed. A cell
        whose function raises, or whose result ``str()`` cannot convert, shows ``"ERROR"``. The list holds one
        message per such cell.
    """
    group_rows: List[Dict[str, Any]] = []
    errors: List[str] = []
    for group_index, members in enumerate(groups):
        member_rows = tuple(rows[index] for index in members)
        grid_row: Dict[str, Any] = {group_column: group_keys[group_index]}
        failed: List[str] = []
        for label, function in summary_columns:
            try:
                grid_row[label] = _as_group_key(function(member_rows))
            except Exception as error:  # noqa: BLE001 - one failing cell must not break the table
                grid_row[label] = ERROR_TEXT
                failed.append(label)
                errors.append(f"Column {label!r}, group {group_keys[group_index]!r}: {_describe(error)}")
        grid_row[GROUP_INDEX_KEY] = group_index
        grid_row[ERRORS_KEY] = failed
        group_rows.append(grid_row)
    return group_rows, errors


def column_names(group_column: str, summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS) -> List[str]:
    """Return the visible column names.

    Parameters
    ----------
    group_column : str
        Name shown in the first column.
    summary_columns : Sequence[tuple of (str, Callable)], optional
        Label and function of each summary column. Defaults to ``DEFAULT_SUMMARY_COLUMNS``.

    Returns
    -------
    list of str
        ``[group_column, *labels]``, where ``labels`` are those of ``summary_columns``, in order.
    """
    return [group_column, *(label for label, _ in summary_columns)]


# -- widget ------------------------------------------------------------------


class RunGroupFrozenTable(ui.card):
    """Read-only table with one row per group of runs; fixed after creation.

    Parameters
    ----------
    rows : Sequence[Mapping[str, Any]]
        Non-empty sequence of run dictionaries. Each must contain ``run_idkey``.
        The widget stores read-only deep copies, so later changes to the
        caller's list or dicts have no effect, and the caller's dicts are never
        mutated or enriched.
    grouping_function : Callable[[Mapping[str, Any]], Any]
        Function that receives the read-only mapping of one run and returns the
        key of its group, called once per row. Rows with equal keys (exact
        equality, no whitespace or case normalization) form one group. A result
        that is not a string is converted: ``None`` becomes ``""`` and any other
        value goes through ``str()``. Use :func:`pyoncatng.by_pv` to group by the
        value of one key.
    group_column : str
        Name of the first column, which shows the key of each group. It must be
        a non-empty string that is neither the label of a summary column nor
        ``"_group_index"`` or ``"_errors"``.
    run_idkey : str, optional
        Run-dict key holding the run ID. Values must be ``int``, or ``str``
        values that ``int()`` accepts. Defaults to ``"ID"``.
    summary_columns : Sequence[tuple of (str, Callable)], optional
        Label and function of each column that follows the group column, in
        display order. Each function receives the member rows of one group and
        returns the value to display, which the table converts with ``str()``,
        except that ``None`` gives a blank cell. Defaults to ``DEFAULT_SUMMARY_COLUMNS``, the ``First``, ``Last``, and
        ``Size`` columns. An empty sequence gives a table with only the group
        column. Labels must be non-empty, unique, and different from
        ``group_column``, ``"_group_index"``, and ``"_errors"``. Functions built with
        :func:`pyoncatng.min_id`, :func:`pyoncatng.max_id`, or
        :func:`pyoncatng.value_of_first` must use the same ``run_idkey`` as the
        table. A function that raises does not stop the table: its cell shows
        ``"ERROR"`` in red and the problem is added to :attr:`errors`.
    _allow_empty : bool, optional
        Internal. Accepts empty ``rows``; only :meth:`empty` sets it. Defaults
        to false, so an empty ``rows`` passed by mistake is still reported.

    Raises
    ------
    ValueError
        If ``rows`` is empty, ``grouping_function`` is not callable or raises
        for a row, ``group_column`` is invalid, ``summary_columns`` is invalid
        (``None`` is rejected), or a run ID is missing or not convertible to
        ``int``.

    Notes
    -----
    To show the column headers with no runs, use :meth:`empty`.

    Examples
    --------
    .. code-block:: python

        rows = [
            {"ID": 123, "Title": "A"},
            {"ID": 124, "Title": "A"},
            {"ID": "125", "Title": "B"},
            {"ID": 129, "Title": "A"},
        ]
        table = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
        table.groups  # ((0, 1, 3), (2,))
        table.group_keys  # ("A", "B")
    """

    def __init__(
        self,
        *,
        rows: Sequence[Row],
        grouping_function: Callable[[Row], Any],
        group_column: str,
        run_idkey: str = DEFAULT_RUN_IDKEY,
        summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
        _allow_empty: bool = False,
    ) -> None:
        frozen_rows = tuple(freeze(copy.deepcopy(dict(row))) for row in rows)
        columns = validate_summary_columns(summary_columns, group_column, run_idkey)
        validate_group_column(group_column, [label for label, _ in columns])
        if grouping_function is not None or not _allow_empty:
            validate_grouping_function(grouping_function)
        validate_rows(frozen_rows, run_idkey, allow_empty=_allow_empty)
        # The function receives the frozen rows and is called once per row. The keys are stored and reused by the UI.
        keys = compute_group_keys(frozen_rows, grouping_function)
        groups, group_keys = build_groups(keys)
        super().__init__()
        self._grouping_function = grouping_function
        self._group_column = group_column
        self._run_idkey = run_idkey
        self._summary_columns = columns
        self._errors: List[str] = []
        self._rows: Tuple[Row, ...] = frozen_rows
        self._groups = groups
        self._group_keys = group_keys
        self._build_ui()

    @classmethod
    def empty(
        cls,
        *,
        group_column: str,
        run_idkey: str = DEFAULT_RUN_IDKEY,
        summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
    ) -> "RunGroupFrozenTable":
        """Create a table that shows the column headers and no rows.

        The constructor rejects empty ``rows`` so that an empty list passed by
        mistake is reported. Use this method when an empty table is intended,
        for example before any runs are loaded.

        Parameters
        ----------
        group_column : str
            Name shown in the first column. It must not be a summary label or a reserved name.
        run_idkey : str, optional
            Run-dict key holding the run ID, as in the constructor. Columns built with
            :func:`pyoncatng.min_id` and the other helpers must use the same key. Defaults to ``"ID"``.
        summary_columns : Sequence[tuple of (str, Callable)], optional
            Label and function of each column that follows the group column, as in the constructor. Only the labels
            are shown. Defaults to ``DEFAULT_SUMMARY_COLUMNS``.

        Returns
        -------
        RunGroupFrozenTable
            A table with empty ``rows``, ``groups``, and ``group_keys``, no
            ``grouping_function``, and columns ``[group_column, *labels]``.

        Raises
        ------
        ValueError
            If ``group_column`` or ``summary_columns`` is invalid.
        """
        # An empty table has no grouping, so it stores None; _allow_empty lets the constructor accept it.
        no_function = cast(Callable[[Row], Any], None)
        return cls(
            rows=(),
            grouping_function=no_function,
            group_column=group_column,
            run_idkey=run_idkey,
            summary_columns=summary_columns,
            _allow_empty=True,
        )

    def _log_errors(self, grid_rows: Sequence[Mapping[str, Any]]) -> None:
        """Log one record per column that has failed cells, with the count and the first message.

        ``errors`` keeps one message per failed cell, so a column that fails for every group of a large IPTS does not
        flood the log.
        """
        for label, _ in self._summary_columns:
            failed = sum(label in row[ERRORS_KEY] for row in grid_rows)
            if failed:
                prefix = f"Column {label!r}, "
                first = next(message for message in self._errors if message.startswith(prefix))
                logger.error(
                    "Column %r: %d of %d groups could not be computed. First: %s",
                    label,
                    failed,
                    len(grid_rows),
                    first.removeprefix(prefix),
                )

    def _build_ui(self) -> None:
        # Fill the available width and lay the table out in a column so it grows
        # to whatever height the caller gives the widget (e.g. via
        # ``.style("height: 400px")``); AG Grid needs a concrete height to fill.
        # The minimum height is set on the card rather than the grid, so the
        # grid never extends past the card's border.
        self.classes("w-full column").style("min-height: 300px")
        grid_rows, self._errors = build_group_rows(
            self._rows, self._groups, self._group_keys, self._group_column, summary_columns=self._summary_columns
        )
        self._log_errors(grid_rows)
        with self:
            self._table = (
                RunTable(
                    columns=column_names(self._group_column, self._summary_columns),
                    rows=grid_rows,
                    key_column=self._group_column,
                )
                .classes("w-full")
                .style("flex: 1 1 auto; min-height: 0")
            )
        # Show in red the cells that could not be computed, as listed by the hidden field of their row. The edit
        # in place is safe because the grid has not been sent to the client yet.
        for column_def in self._table.options["columnDefs"]:
            if column_def["field"] != self._group_column:
                column_def["cellClassRules"] = {"text-negative": f"data.{ERRORS_KEY}.includes(colDef.field)"}

    # -- read-only properties -----------------------------------------------

    @property
    def rows(self) -> Tuple[Row, ...]:
        """Read-only deep copies of the input rows, in input order."""
        return self._rows

    @property
    def groups(self) -> Tuple[Group, ...]:
        """One tuple of ascending indexes into :attr:`rows` per group, in first-occurrence order."""
        return self._groups

    @property
    def group_keys(self) -> Tuple[Any, ...]:
        """The key of each group, aligned with :attr:`groups` and shown in the first column."""
        return self._group_keys

    @property
    def grouping_function(self) -> Optional[Callable[[Row], Any]]:
        """The function that returns the group key of a row, or ``None`` for a table created with :meth:`empty`."""
        return self._grouping_function

    @property
    def group_column(self) -> str:
        """The name of the first column."""
        return self._group_column

    @property
    def run_idkey(self) -> str:
        """The run-dict key holding the run ID."""
        return self._run_idkey

    @property
    def summary_columns(self) -> Tuple[SummaryColumn, ...]:
        """The ``(label, function)`` pairs of the columns that follow the group column."""
        return self._summary_columns

    @property
    def errors(self) -> Tuple[str, ...]:
        """Messages about problems found while building the table, such as a summary cell that could not be computed.

        Each message names its column and group. The tuple is empty when nothing went wrong.
        """
        return tuple(self._errors)

    # -- selection ----------------------------------------------------------

    def on_selection_change(self, callback: Callable[..., Any]) -> "RunGroupFrozenTable":
        """Register ``callback`` to run when the table selection changes.

        Read the selection with :meth:`selected_group_indexes`,
        :meth:`selected_groups`, or :meth:`selected_source_rows`.

        Parameters
        ----------
        callback : Callable[..., Any]
            Function called on each selection change.

        Returns
        -------
        RunGroupFrozenTable
            ``self``, for chaining.
        """
        self._table.on_selection_change(callback)
        return self

    async def clear_selection(self) -> None:
        """Deselect every group.

        The callbacks registered with :meth:`on_selection_change` run afterwards.
        Nothing happens when no group is selected.
        """
        await self._table.clear_selection()

    async def selected_group_indexes(self) -> Tuple[int, ...]:
        """Return the indexes into :attr:`groups` of the selected rows.

        Returns
        -------
        tuple of int
            The selected group indexes, ascending. Empty when nothing is
            selected.
        """
        selected = await self._table.get_selected_rows()
        return tuple(sorted({int(row[GROUP_INDEX_KEY]) for row in selected}))

    async def selected_groups(self) -> Tuple[Group, ...]:
        """Return the :attr:`groups` entries of the selected rows.

        Returns
        -------
        tuple of tuple of int
            The selected groups, in ascending group-index order. Empty when
            nothing is selected.
        """
        return tuple(self._groups[index] for index in await self.selected_group_indexes())

    async def selected_source_rows(self) -> Tuple[Row, ...]:
        """Return the :attr:`rows` of the selected groups.

        Returns
        -------
        tuple of Mapping[str, Any]
            The read-only rows of the selected groups, ordered by group and then
            by index within the group. Empty when nothing is selected.
        """
        return tuple(
            self._rows[row_index]
            for group_index in await self.selected_group_indexes()
            for row_index in self._groups[group_index]
        )

    def rows_for_group(self, group_index: int) -> Tuple[Row, ...]:
        """Return the :attr:`rows` of one group.

        Parameters
        ----------
        group_index : int
            Index into :attr:`groups`.

        Returns
        -------
        tuple of Mapping[str, Any]
            The read-only rows of the group, in ascending index order.

        Raises
        ------
        IndexError
            If the table has no groups, or ``group_index`` is outside
            ``0 .. len(groups) - 1``.
        """
        if not self._groups:
            raise IndexError("the table has no groups")
        if not 0 <= group_index < len(self._groups):
            raise IndexError(f"group_index must be in 0 .. {len(self._groups) - 1}, got {group_index}.")
        return tuple(self._rows[row_index] for row_index in self._groups[group_index])
