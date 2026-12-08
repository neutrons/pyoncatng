"""A read-only NiceGUI table that shows one row per group of ONCat runs.

``RunGroupFrozenTable`` groups run dictionaries by the value of a grouping
function of each row and displays one summary row per group, with the columns
``[group_column, *summary labels]``, which are ``[group_column, "First", "Last", "Size"]`` by default.
It is a :class:`nicegui.ui.card` that holds two
:class:`~pyoncatng.widgets.titledruntable.TitledRunTable` folders (composition, as in
``IPTSTable``) in a splitter: the "Group View" folder with the group table, and to its right the "Run View" folder
with the run view, which lists the runs of the selected groups. The user edits the title of each folder, and the
arguments ``group_title`` and ``run_title`` set the titles that the folders start with. Both grids keep every
``RunTable`` interaction rule (read-only
cells, locked first column, movable remaining columns, sortable columns, no row
dragging, multi-row selection) while the widget exposes none of the methods that
replace the data of the group table. The user drags the separator to change the widths of the two folders.

The run view shows the run ID first and the column of the group key, ``group_column``, second, followed by the other
columns. The attribute ``show_runview`` hides or shows the run view, and the attribute ``runview_columns`` chooses its
columns. Hiding the run view hides the whole "Run View" folder, with its tab. The cells of the run view are read from
the caller's dictionaries at each change of the selection, so a value that the caller changes afterwards appears the
next time the selection changes.

The order and the number of the rows, the groups, and the cells of the group table cannot be changed after the table
is created. "Frozen" refers to these, not to the view: the user can sort the displayed groups, and the table opens
sorted by the group key in descending order, with blank keys last. The selection accessors return the same groups
whatever the displayed order, because they resolve the selected rows through ``"_group_index"``.

* ``rows`` is a tuple that holds the input row dictionaries themselves, in input order, not copies. The tuple is a
  snapshot of the sequence that was passed, so appending, removing, or reordering the caller's list afterwards has no
  effect, and the indexes in ``groups`` keep identifying the same rows. Keys that the caller adds to a dictionary are
  visible in ``rows``. The widget never modifies the dictionaries. The group keys and the summary cells are computed
  once, when the table is created, so a value that the grouping function or a summary function reads, including a
  nested value, must not be changed afterwards.
* ``groups`` is a tuple of tuples of indexes into ``rows``.
* ``group_keys`` is the tuple of group keys, aligned with ``groups``. A key keeps the type that the grouping function
  returns. ``None``, ``NaN``, and any result that cannot serve as a key form one group whose key is ``None``.
* ``rows``, ``groups``, ``group_keys``, ``grouping_function``, ``group_column``,
  ``run_idkey``, and ``summary_columns`` are read-only properties.

The selection accessors read ``"_group_index"`` from the selected grid rows and
then return values from ``groups`` and ``rows``, never from the grid's row data.

The constructor rejects empty ``rows``, so that an empty list passed by mistake is
reported. ``RunGroupFrozenTable.empty(group_column=...)`` creates a table with the
column headers and no rows for the cases where an empty table is intended.
"""

import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, cast

from nicegui import ui
from nicegui.json import dumps

from pyoncatng.core.grouping import (
    DEFAULT_RUN_IDKEY,
    DEFAULT_SUMMARY_COLUMNS,
    Row,
    RowDict,
    function_name,
    guard_grouping_function,
    is_non_text_iterable,
    run_id,
    short_repr,
)
from pyoncatng.widgets.titledruntable import TitledRunTable, validate_title

# Hidden row-data field holding the index of a visible row's group in `groups`.
GROUP_INDEX_KEY = "_group_index"

# Messages of the records that a summary cell writes to the log. The cell is empty in both cases.
_FAILED_CELL_MESSAGE = "Summary column %r, group %r: %s"
_UNSHOWABLE_CELL_MESSAGE = (
    "Summary column %r, group %r: function %s returned %s, which cannot be shown; the cell is empty."
)

# Initial position of the splitter, as the percentage of the width given to the group table, and its limits.
# Titles that the two folders start with.
DEFAULT_GROUP_TITLE = "Group View"
DEFAULT_RUN_TITLE = "Run View"

_SPLITTER_POSITION = 40
_SPLITTER_LIMITS = (15, 85)

# Message of the record that a run view column writes to the log when it is left out.
_UNSHOWABLE_RUNVIEW_COLUMN_MESSAGE = (
    "Run view column %r: run %s holds a value of type %s that cannot be shown; the column is left out."
)

logger = logging.getLogger("PYONCATNG")

Group = Tuple[int, ...]

# A summary column: its label and the function of the member rows of a group that gives the displayed value.
SummaryColumn = Tuple[str, Callable[[Sequence[Row]], Any]]


# -- pure helpers (unit-testable without a UI context) -----------------------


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
        If ``group_column`` is not a non-empty string, is one of ``labels``, or is ``"_group_index"``.
    """
    if not isinstance(group_column, str) or not group_column:
        raise ValueError(f"group_column must be a non-empty string, got {group_column!r}.")
    if group_column in labels or group_column == GROUP_INDEX_KEY:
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
        repeated, equal to ``group_column``, or is ``"_group_index"``, a function is not callable, or a function
        reads run IDs from a key other than ``run_idkey``.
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
        if label in (group_column, GROUP_INDEX_KEY):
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


def validate_show_runview(show_runview: Any) -> bool:
    """Check that ``show_runview`` is a ``bool`` and return it.

    Raises
    ------
    ValueError
        If ``show_runview`` is not a ``bool``.
    """
    if type(show_runview) is not bool:
        raise ValueError(f"show_runview must be a bool, got {show_runview!r}.")
    return show_runview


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


def _is_showable(value: Any) -> bool:
    """Tell whether ``value`` can be sent to the grid: not a non-text iterable, and serializable to JSON."""
    if is_non_text_iterable(value):
        return False
    try:
        dumps(value)
    except (TypeError, ValueError):
        return False
    return True


def build_group_rows(
    rows: Sequence[Row],
    groups: Sequence[Group],
    group_keys: Sequence[Any],
    group_column: str,
    *,
    summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
) -> List[Dict[str, Any]]:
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
    list of dict
        One dict per group, in the order of ``groups``, holding the group key under ``group_column``, the value of
        each summary column under its label, and the hidden ``"_group_index"``. A value keeps the type that its
        function returns. A cell whose function raises, or whose result is a non-text iterable or cannot be
        serialized to JSON, is ``None`` and shows empty. One error record per such cell goes to the ``"PYONCATNG"``
        logger. A function that returns ``None`` is not a failure and is not logged.
    """
    group_rows: List[Dict[str, Any]] = []
    for group_index, members in enumerate(groups):
        member_rows = tuple(rows[index] for index in members)
        key = group_keys[group_index]
        grid_row: Dict[str, Any] = {group_column: key}
        for label, function in summary_columns:
            try:
                value = function(member_rows)
            except Exception as error:  # noqa: BLE001 - one failing cell must not break the table
                logger.error(_FAILED_CELL_MESSAGE, label, key, _describe(error))
                value = None
            else:
                if not _is_showable(value):
                    logger.error(_UNSHOWABLE_CELL_MESSAGE, label, key, function_name(function), short_repr(value))
                    value = None
            grid_row[label] = value
        grid_row[GROUP_INDEX_KEY] = group_index
        group_rows.append(grid_row)
    return group_rows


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


def resolve_runview_columns(
    rows: Sequence[Row],
    requested: Optional[Sequence[str]],
    group_column: str,
    run_idkey: str,
    log: bool = True,
) -> Tuple[str, ...]:
    """Resolve the columns of the run view that follow the run ID.

    Parameters
    ----------
    rows : Sequence[Mapping[str, Any]]
        The run dictionaries, scanned for the values that cannot be shown.
    requested : Sequence[str], optional
        The columns that the caller asks for. ``None`` means every key of ``rows``, in order of first appearance.
    group_column : str
        Name of the column of the group key. It comes first, whether or not ``requested`` holds it, unless it equals
        ``run_idkey``, which has no entry because the run ID is shown once.
    run_idkey : str
        Key holding the run ID. It is the locked first column of the run view, so it has no entry.
    log : bool, optional
        Whether to write the error records. Defaults to ``True``. A repeated name raises whatever its value.

    Returns
    -------
    tuple of str
        The columns, starting with ``group_column``. A column with a value that is not showable according to
        ``_is_showable`` in any row is left out, and, if ``log`` is true, one error record per such column goes to the
        ``"PYONCATNG"`` logger. A key that a row lacks reads as ``None``.

    Raises
    ------
    ValueError
        If a name other than ``group_column`` and ``run_idkey`` is repeated, whether or not its values can be shown.
        The check comes before any error record is logged.
    """
    names = list(dict.fromkeys(key for row in rows for key in row)) if requested is None else list(requested)
    kept = [name for name in names if name not in (run_idkey, group_column)]
    if len(set(kept)) != len(kept):
        raise ValueError(f"runview_columns must not repeat a name, got: {names}.")
    resolved: List[str] = [] if group_column == run_idkey else [group_column]
    for name in kept:
        unshowable = next((row for row in rows if not _is_showable(row.get(name))), None)
        if unshowable is None:
            resolved.append(name)
        elif log:
            logger.error(
                _UNSHOWABLE_RUNVIEW_COLUMN_MESSAGE,
                name,
                unshowable.get(run_idkey),
                type(unshowable.get(name)).__name__,
            )
    return tuple(resolved)


def runview_column_names(columns: Sequence[str], run_idkey: str) -> List[str]:
    """Return the names of the columns of the run view: ``[run_idkey, *columns]``."""
    return [run_idkey, *columns]


def build_runview_rows(
    rows: Sequence[Row],
    groups: Sequence[Group],
    group_keys: Sequence[Any],
    group_indexes: Sequence[int],
    columns: Sequence[str],
    group_column: str,
    run_idkey: str,
) -> List[Dict[str, Any]]:
    """Build one grid row per run of the selected groups.

    Parameters
    ----------
    rows : Sequence[Mapping[str, Any]]
        The run dictionaries that ``groups`` indexes into. They are not modified.
    groups : Sequence[tuple of int]
        Groups of indexes into ``rows``.
    group_keys : Sequence
        The key of each group, aligned with ``groups``.
    group_indexes : Sequence[int]
        The groups to show, in display order.
    columns : Sequence[str]
        The columns that follow the run ID, as returned by :func:`resolve_runview_columns`.
    group_column : str
        Name of the column that shows the key of the group of each run.
    run_idkey : str
        Key holding the run ID.

    Returns
    -------
    list of dict
        New dictionaries that hold the run ID as an ``int`` under ``run_idkey``, the key of the group of the run under
        ``group_column`` (unless it equals ``run_idkey``), and ``row.get(name)`` for the other columns. A key of a row
        named ``group_column`` is replaced by the group key in the new dictionary only.
    """
    grid_rows: List[Dict[str, Any]] = []
    for group_index in group_indexes:
        for row_index in groups[group_index]:
            source = rows[row_index]
            grid_row: Dict[str, Any] = {run_idkey: run_id(source, run_idkey)}
            if group_column != run_idkey:
                grid_row[group_column] = group_keys[group_index]
            for name in columns:
                if name != group_column:
                    grid_row[name] = source.get(name)
            grid_rows.append(grid_row)
    return grid_rows


# -- widget ------------------------------------------------------------------


class RunGroupFrozenTable(ui.card):
    """Table with one row per group of runs; the rows and the groups are fixed after creation.

    Parameters
    ----------
    rows : Sequence[Dict[str, Any]]
        Non-empty sequence of run dictionaries. Each must contain ``run_idkey``.
        The widget stores a tuple of these dictionaries, not copies of them, so appending, removing, or reordering
        the caller's list afterwards has no effect, but keys that the caller adds to a dictionary are visible in
        :attr:`rows`. Nested values are shared with the caller. The widget never modifies the dictionaries. The group
        keys and the summary cells are computed once, so a value that ``grouping_function`` or a summary function
        reads must not be changed after the table is created.
    grouping_function : Callable[[Mapping[str, Any]], Any]
        Function that receives the dictionary of one run and returns the
        key of its group, called once per row. Rows with equal keys (exact
        equality, no whitespace or case normalization) form one group. A key keeps
        the type that the function returns. ``None`` and ``NaN`` give the group whose key is ``None``, shown
        blank, and so does a non-text iterable or an unhashable result, which is also logged to the ``"PYONCATNG"``
        logger. ``""`` is a different key. Use :func:`pyoncatng.by_pv` to group by the value of one key.
        The function must not modify the rows that it receives: they are the caller's dictionaries.
    group_column : str
        Name of the first column, which shows the key of each group. It must be
        a non-empty string that is neither the label of a summary column nor
        ``"_group_index"``.
    run_idkey : str, optional
        Run-dict key holding the run ID. Values must be ``int``, or ``str``
        values that ``int()`` accepts. Defaults to ``"ID"``.
    summary_columns : Sequence[tuple of (str, Callable)], optional
        Label and function of each column that follows the group column, in
        display order. Each function receives the member rows of one group and
        returns the value to display, which keeps its type. ``None`` gives a blank cell. A function must not
        modify the rows that it receives: they are the caller's dictionaries. Defaults to
        ``DEFAULT_SUMMARY_COLUMNS``, the ``First``, ``Last``, and ``Size`` columns. An empty sequence gives a table
        with only the group column. Labels must be non-empty, unique, and different from
        ``group_column`` and ``"_group_index"``. Functions built with
        :func:`pyoncatng.min_id`, :func:`pyoncatng.max_id`, or
        :func:`pyoncatng.value_of_first` must use the same ``run_idkey`` as the
        table. A function that raises does not stop the table: its cell is empty, with no mark, and one error
        record per cell goes to the ``"PYONCATNG"`` logger. So does a result that is a non-text iterable or cannot
        be serialized to JSON.
    show_runview : bool, optional
        Whether the run view, to the right of the group table, is visible. Defaults to ``True``. The attribute
        :attr:`show_runview` changes it at any time. While the run view is hidden the group table fills the card, and
        showing it again restores the position that the user dragged the splitter to. The error records about columns
        that cannot be shown are not written while the run view is hidden, and the run view is not updated by a
        change of the selection. Both happen when it is shown.
    runview_columns : list of str, optional
        The columns of the run view that follow the run ID, in display order. ``None``, the default, means every key
        of ``rows``, in order of first appearance. The widget does not check the type of the value. The column of
        the group key, ``group_column``, always comes first, whether or not the list holds it, and a name equal to
        ``run_idkey`` is dropped, because the run ID is the locked first column. A column with a value that cannot be
        shown, such as a list, is left out, and one error record per column goes to the ``"PYONCATNG"`` logger. A
        repeated name raises ``ValueError``, before the card is built. The cells are read from the caller's
        dictionaries at each change of the selection, so a value that the caller changes afterwards must not become
        one that cannot be shown.
    group_title : str, optional
        Title that the folder of the group table starts with. The user can edit it in the interface, and the property
        :attr:`group_title` returns the current title. Surrounding whitespace is removed, and the title may be empty.
        Defaults to ``"Group View"``.
    run_title : str, optional
        Title that the folder of the run view starts with, as for ``group_title``. Defaults to ``"Run View"``.
    _allow_empty : bool, optional
        Internal. Accepts empty ``rows``; only :meth:`empty` sets it. Defaults
        to false, so an empty ``rows`` passed by mistake is still reported.

    Raises
    ------
    TypeError
        If ``group_title`` or ``run_title`` is not a ``str``.
    ValueError
        If ``rows`` is empty, ``grouping_function`` is not callable or raises
        for a row, ``group_column`` is invalid, ``summary_columns`` is invalid
        (``None`` is rejected), ``runview_columns`` repeats a name, ``show_runview`` is not a ``bool``, or a run ID
        is missing or not convertible to ``int``.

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
        rows: Sequence[RowDict],
        grouping_function: Callable[[Row], Any],
        group_column: str,
        run_idkey: str = DEFAULT_RUN_IDKEY,
        summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
        show_runview: bool = True,
        runview_columns: Optional[List[str]] = None,
        group_title: str = DEFAULT_GROUP_TITLE,
        run_title: str = DEFAULT_RUN_TITLE,
        _allow_empty: bool = False,
    ) -> None:
        group_title = validate_title(group_title)
        run_title = validate_title(run_title)
        stored_rows = tuple(rows)
        columns = validate_summary_columns(summary_columns, group_column, run_idkey)
        validate_group_column(group_column, [label for label, _ in columns])
        if grouping_function is not None or not _allow_empty:
            validate_grouping_function(grouping_function)
        validate_rows(stored_rows, run_idkey, allow_empty=_allow_empty)
        validate_show_runview(show_runview)
        # While the run view is hidden the columns are resolved without error records, which wait until it is shown.
        runview_resolved = resolve_runview_columns(
            stored_rows, runview_columns, group_column, run_idkey, log=show_runview
        )
        # The function receives the caller's rows and is called once per row. The keys are stored and reused by the UI.
        keys = compute_group_keys(stored_rows, grouping_function)
        groups, group_keys = build_groups(keys)
        super().__init__()
        self._grouping_function = grouping_function
        self._group_column = group_column
        self._run_idkey = run_idkey
        self._summary_columns = columns
        self._rows: Tuple[RowDict, ...] = stored_rows
        self._groups = groups
        self._group_keys = group_keys
        self._runview_columns = runview_resolved
        self._runview_requested = None if runview_columns is None else list(runview_columns)
        self._runview_log_pending = not show_runview
        self._selected_group_indexes: Tuple[int, ...] = ()
        self._show_runview = show_runview
        self._splitter_position: float = _SPLITTER_POSITION
        self._build_ui(group_title, run_title)
        if not show_runview:
            self._apply_runview_visibility()

    @classmethod
    def empty(
        cls,
        *,
        group_column: str,
        run_idkey: str = DEFAULT_RUN_IDKEY,
        summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
        show_runview: bool = True,
        runview_columns: Optional[List[str]] = None,
        group_title: str = DEFAULT_GROUP_TITLE,
        run_title: str = DEFAULT_RUN_TITLE,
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
        show_runview : bool, optional
            Whether the run view is visible, as in the constructor. Defaults to ``True``.
        runview_columns : list of str, optional
            The columns of the run view that follow the run ID, as in the constructor. An empty table has no rows, so
            no column is left out. The run view shows the run ID, ``group_column``, and these columns, with no rows.
        group_title : str, optional
            Title that the folder of the group table starts with, as in the constructor. Defaults to ``"Group View"``.
        run_title : str, optional
            Title that the folder of the run view starts with, as in the constructor. Defaults to ``"Run View"``.

        Returns
        -------
        RunGroupFrozenTable
            A table with empty ``rows``, ``groups``, and ``group_keys``, no
            ``grouping_function``, and columns ``[group_column, *labels]``.

        Raises
        ------
        TypeError
            If ``group_title`` or ``run_title`` is not a ``str``.
        ValueError
            If ``group_column`` or ``summary_columns`` is invalid, or ``show_runview`` is not a ``bool``.
        """
        # An empty table has no grouping, so it stores None; _allow_empty lets the constructor accept it.
        no_function = cast(Callable[[Row], Any], None)
        return cls(
            rows=(),
            grouping_function=no_function,
            group_column=group_column,
            run_idkey=run_idkey,
            summary_columns=summary_columns,
            show_runview=show_runview,
            runview_columns=runview_columns,
            group_title=group_title,
            run_title=run_title,
            _allow_empty=True,
        )

    def _build_ui(self, group_title: str, run_title: str) -> None:
        # Fill the available width and lay the table out in a column so it grows
        # to whatever height the caller gives the widget (e.g. via
        # ``.style("height: 400px")``); AG Grid needs a concrete height to fill.
        # The card has a definite default height, because the grids take a percentage of it and
        # collapse when the card has only a minimum height. The caller's height replaces it.
        # The minimum height is set on the card rather than the grid, so the
        # grid never extends past the card's border.
        self.classes("w-full column").style("height: 300px; min-height: 300px")
        grid_rows = build_group_rows(
            self._rows, self._groups, self._group_keys, self._group_column, summary_columns=self._summary_columns
        )
        with self:
            # The group table is on the left and the run view on the right, each in a titled folder; the user drags
            # the separator to change their widths. Each folder takes the height of its panel, and the padding of the
            # panels leaves a thin gap at the separator, where the background of the card shows.
            self._splitter = (
                ui.splitter(value=_SPLITTER_POSITION, limits=_SPLITTER_LIMITS)
                .classes("w-full")
                .style("flex: 1 1 auto; min-height: 0")
                .props('before-class="q-pr-xs" after-class="q-pl-xs"')
            )
            with self._splitter.before:
                self._group_view = TitledRunTable(
                    columns=column_names(self._group_column, self._summary_columns),
                    rows=grid_rows,
                    key_column=self._group_column,
                    title=group_title,
                ).style("height: 100%")
            with self._splitter.after:
                self._run_view = TitledRunTable(
                    columns=runview_column_names(self._runview_columns, self._run_idkey),
                    rows=[],
                    key_column=self._run_idkey,
                    title=run_title,
                ).style("height: 100%")
        # The selection, row, and column logic works on the grids inside the folders.
        self._table = self._group_view.table
        self._runview = self._run_view.table
        self._table.on_selection_change(self._on_group_selection)

    async def _on_group_selection(self) -> None:
        """Show the runs of the selected groups in the run view."""
        self._selected_group_indexes = await self.selected_group_indexes()
        if self._show_runview:
            self._refresh_runview()

    def _refresh_runview(self) -> None:
        """Replace the rows of the run view with the runs of the selected groups."""
        self._runview.set_rows(
            build_runview_rows(
                self._rows,
                self._groups,
                self._group_keys,
                self._selected_group_indexes,
                self._runview_columns,
                self._group_column,
                self._run_idkey,
            )
        )

    # -- read-only properties -----------------------------------------------

    @property
    def rows(self) -> Tuple[RowDict, ...]:
        """The input row dictionaries, not copies, in input order. The order and the number of rows never change."""
        return self._rows

    @property
    def groups(self) -> Tuple[Group, ...]:
        """One tuple of ascending indexes into :attr:`rows` per group, in first-occurrence order.

        The table opens sorted by the group key in descending order, so this is not the displayed order.
        """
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
    def group_title(self) -> str:
        """The current title of the folder of the group table, including an edit by the user. Read-only."""
        return self._group_view.title

    @property
    def run_title(self) -> str:
        """The current title of the folder of the run view, including an edit by the user. Read-only."""
        return self._run_view.title

    @property
    def show_runview(self) -> bool:
        """Whether the run view is visible. Setting it hides or shows the run view at any time.

        Showing the run view gives the runs of the current selection and restores the position that the user dragged
        the splitter to. A value that is not a ``bool`` raises ``ValueError``.
        """
        return self._show_runview

    @show_runview.setter
    def show_runview(self, value: bool) -> None:
        value = validate_show_runview(value)
        if value == self._show_runview:
            return
        self._show_runview = value
        self._apply_runview_visibility()

    @property
    def runview_columns(self) -> Tuple[str, ...]:
        """The columns of the run view that follow the run ID, with ``group_column`` first.

        Assigning a list of names, or ``None`` for every key, replaces the columns of the run view, which keeps the
        runs of the current selection. The attribute then holds the columns that are shown, so it can differ from the
        value assigned: a column with a value that cannot be shown is left out and logged once, a name equal to
        ``run_idkey`` is dropped, and ``group_column`` is moved or added first. The widget does not check the type of
        the value. A repeated name raises ``ValueError``, with no error record and no change. While the run view is
        hidden, the error records wait until it is shown, and are written then.
        """
        return self._runview_columns

    @runview_columns.setter
    def runview_columns(self, value: Optional[List[str]]) -> None:
        columns = resolve_runview_columns(
            self._rows, value, self._group_column, self._run_idkey, log=self._show_runview
        )
        self._runview.set_columns(runview_column_names(columns, self._run_idkey))
        self._runview_columns = columns
        self._runview_requested = None if value is None else list(value)
        self._runview_log_pending = not self._show_runview
        if self._show_runview:
            self._refresh_runview()

    def _apply_runview_visibility(self) -> None:
        """Hide the run view and its separator, or show them at the position that the user dragged to."""
        if self._show_runview:
            self._splitter.props["limits"] = _SPLITTER_LIMITS
            self._splitter.props(remove="disable separator-class")
            self._splitter.value = self._splitter_position
            if self._runview_log_pending:
                self._runview_log_pending = False
                self._runview_columns = resolve_runview_columns(
                    self._rows, self._runview_requested, self._group_column, self._run_idkey
                )
            self._runview.set_columns(runview_column_names(self._runview_columns, self._run_idkey))
            self._refresh_runview()
            self._run_view.set_visibility(True)
        else:
            self._splitter_position = self._splitter.value
            self._run_view.set_visibility(False)
            self._splitter.props["limits"] = (100, 100)
            self._splitter.props("disable separator-class=hidden")
            self._splitter.value = 100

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
        self._selected_group_indexes = ()
        if self._show_runview:
            self._refresh_runview()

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

    async def selected_source_rows(self) -> Tuple[RowDict, ...]:
        """Return the :attr:`rows` of the selected groups.

        Returns
        -------
        tuple of dict
            The rows of the selected groups, ordered by group and then
            by index within the group. Empty when nothing is selected.
        """
        return tuple(
            self._rows[row_index]
            for group_index in await self.selected_group_indexes()
            for row_index in self._groups[group_index]
        )

    def rows_for_group(self, group_index: int) -> Tuple[RowDict, ...]:
        """Return the :attr:`rows` of one group.

        Parameters
        ----------
        group_index : int
            Index into :attr:`groups`.

        Returns
        -------
        tuple of dict
            The rows of the group, in ascending index order.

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
