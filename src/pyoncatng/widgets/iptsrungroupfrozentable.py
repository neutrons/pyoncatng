"""An IPTS run loader that shows the runs grouped, one row per group.

``IPTSRunGroupFrozenTable`` combines the IPTS input and **Load** button of
:class:`~pyoncatng.widgets.iptstable.IPTSTable` with the grouped display of
:class:`~pyoncatng.widgets.rungroupfrozentable.RunGroupFrozenTable`. Each
**Load** fetches the complete run list of the IPTS and replaces the inner
``RunGroupFrozenTable`` with a new instance. The inner table is never changed,
and it is not public.

The IPTS text is parsed by :class:`~pyoncatng.widgets.iptsinput.IPTSInput`, and the helpers of
``IPTSTable`` (``build_projection`` and ``rows_from_runs``) are reused as they are. Before the first
**Load**, for an IPTS without runs, and after a failed **Load**, the inner table is created with
:meth:`~pyoncatng.widgets.rungroupfrozentable.RunGroupFrozenTable.empty`, so it
always is a ``RunGroupFrozenTable``.

The table opens sorted by the group key in descending order, with blank keys last, whatever the order of
``groups`` (most recent run first). The user can sort the columns, and every **Load** clears that sort as well as
the selection.

The widget keeps the selection callbacks of the caller and registers them again on
each new inner table. After every **Load** of an IPTS number it sends each
callback a selection-changed event, because the new table has no selection. The
selection accessors always read the current inner table.

Each inner table shows the runs of the selected groups in a run view to the right of the group table. The run view
shows the run ID, the group column, and the columns of ``processing_variables``, in order, before the first **Load**
as well as after it. The ``show_runview`` argument chooses whether it is visible, and every inner table receives it.
The position that the user dragged the splitter to is lost at the next **Load**, because the inner table is replaced.
"""

import asyncio
from typing import Any, Callable, List, Optional, Sequence, Tuple

import pyoncat
from nicegui import ui
from nicegui.events import GenericEventArguments, handle_event

from pyoncatng.core.grouping import DEFAULT_SUMMARY_COLUMNS
from pyoncatng.core.runs import list_runs
from pyoncatng.widgets.iptsinput import IPTSInput
from pyoncatng.widgets.iptstable import (
    DEFAULT_PROCESSING_VARIABLES,
    KEY_COLUMN,
    IPTSTable,
    ProcessingVariable,
    validate_processing_variables,
)
from pyoncatng.widgets.rungroupfrozentable import (
    DEFAULT_GROUP_TITLE,
    DEFAULT_RUN_TITLE,
    Group,
    Row,
    RowDict,
    RunGroupFrozenTable,
    SummaryColumn,
    validate_group_column,
    validate_grouping_function,
    validate_show_runview,
    validate_summary_columns,
)
from pyoncatng.widgets.titledruntable import validate_title

# -- pure helpers (unit-testable without a UI context) -----------------------


def _validate_construction(
    processing_variables: Sequence[ProcessingVariable],
    grouping_function: Callable[[Row], Any],
    group_column: str,
    summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
) -> List[ProcessingVariable]:
    """Validate the constructor arguments and return the processing variables.

    Parameters
    ----------
    processing_variables : sequence of (str, str)
        Ordered ``(display label, ONCat metadata path)`` pairs.
    grouping_function : Callable[[Mapping[str, Any]], Any]
        Function that returns the group key of a row.
    group_column : str
        Name of the first column. It must not be ``"ID"``, a label of
        ``summary_columns``, or ``"_group_index"``.
    summary_columns : sequence of (str, Callable), optional
        Label and function of each column that follows the group column.
        Defaults to ``DEFAULT_SUMMARY_COLUMNS``.

    Returns
    -------
    list of (str, str)
        The validated pairs, with surrounding whitespace removed.

    Raises
    ------
    ValueError
        If a pair is malformed, a label is ``"ID"`` or is repeated,
        ``grouping_function`` is not callable, or ``group_column`` is empty, is
        not a string, is ``"ID"``, is a label of ``summary_columns``, or is
        ``"_group_index"``, or ``summary_columns`` is invalid.
    """
    validated = validate_processing_variables(processing_variables)
    validate_grouping_function(grouping_function)
    columns = validate_summary_columns(summary_columns, group_column, KEY_COLUMN)
    validate_group_column(group_column, [label for label, _ in columns])
    if group_column == KEY_COLUMN:
        raise ValueError(f"group_column {group_column!r} is reserved and cannot be used.")
    return validated


# -- widget ------------------------------------------------------------------


class IPTSRunGroupFrozenTable(ui.card):
    """IPTS input + Load button over a read-only table of grouped runs.

    Parameters
    ----------
    agent : pyoncat.ONCat
        The authenticated ONCat agent to query, e.g. ``OncatLogin.agent``. It
        may be disconnected when passed; a failed **Load** reports the problem
        in the message area.
    grouping_function : Callable[[Mapping[str, Any]], Any]
        Function that receives the dictionary of one run, with the
        columns of ``processing_variables`` and ``ID``, and returns the key of
        its group. Use :func:`pyoncatng.by_pv` to group by one column. See
        :class:`~pyoncatng.widgets.rungroupfrozentable.RunGroupFrozenTable`
        for how the keys are handled. An error in the function, such as a
        mistyped column in ``by_pv``, is reported by the first **Load**.
    group_column : str
        Name of the first column, which shows the key of each group.
        ``"ID"``, ``"_group_index"``, and the labels of ``summary_columns`` are
        reserved and cannot be used.
    facility : str, optional
        Facility passed to ``Run.list``. Defaults to ``"SNS"``.
    instrument : str, optional
        Instrument passed to ``Run.list``. Defaults to ``"USANS"``.
    processing_variables : sequence of (str, str), optional
        Ordered ``(display label, ONCat metadata path)`` pairs to query, as in
        :class:`~pyoncatng.widgets.iptstable.IPTSTable`. ``ID`` is always added
        as the run identifier and must not be included. Defaults to Title,
        Start Time, and Total Counts.
    summary_columns : sequence of (str, Callable), optional
        Label and function of each column that follows the group column, in
        display order. Each function receives the member rows of one group, with
        ``ID`` and the columns of ``processing_variables``, and returns the value
        to display, which keeps its type. Defaults to
        ``DEFAULT_SUMMARY_COLUMNS``, the ``First``, ``Last``, and ``Size`` columns.
        An empty sequence gives a table with only the group column. Use
        :func:`pyoncatng.min_id`, :func:`pyoncatng.max_id`, and
        :func:`pyoncatng.value_of_first` to build columns. A function that
        raises does not stop the table: its cell is empty, and one error record per
        cell goes to the ``"PYONCATNG"`` logger, not to the message area.
    show_runview : bool, optional
        Whether the run view, to the right of the group table, is visible. Defaults to ``True``. Every inner table
        receives it, so the choice persists across each **Load**.
    group_title : str, optional
        Title that the folder of the group table starts with, as in
        :class:`~pyoncatng.widgets.rungroupfrozentable.RunGroupFrozenTable`. Defaults to ``"Group View"``.
    run_title : str, optional
        Title that the folder of the run view starts with. Defaults to ``"Run View"``. The user can edit both titles,
        and every **Load** keeps the current titles. The properties :attr:`group_title` and :attr:`run_title` return
        them.
    ipts_storage_key : str, optional
        Key under which the last loaded IPTS number is remembered in ``app.storage.user``. Widgets
        with the same key share one number. Defaults to ``"ipts_last"``.

    Raises
    ------
    TypeError
        If ``group_title`` or ``run_title`` is not a ``str``.
    ValueError
        If ``processing_variables`` is malformed, contains the label ``"ID"``
        or a repeated label, ``grouping_function`` is not callable,
        ``group_column`` is empty or a reserved name, ``summary_columns`` is
        invalid (``None`` is rejected), or ``show_runview`` is not a ``bool``.

    Notes
    -----
    Every **Load** of an IPTS number replaces the inner table, clears the
    selection, and sends each callback registered with :meth:`on_selection_change`
    a selection-changed event with empty ``args``. A **Load** with an empty or invalid IPTS
    field only shows a message and changes nothing else. A callback also receives
    an event when the user changes the selection. Every event has this widget as
    its ``sender``, and the inner table is never passed to a callback. Group
    indexes and row indexes are valid only until the next **Load**, because new
    runs move existing rows and groups.

    Example
    -------
    .. code-block:: python

        IPTSRunGroupFrozenTable(agent=login.agent, grouping_function=by_pv("Title"), group_column="Title")
    """

    def __init__(
        self,
        agent: pyoncat.ONCat,
        *,
        grouping_function: Callable[[Row], Any],
        group_column: str,
        facility: str = "SNS",
        instrument: str = "USANS",
        processing_variables: Sequence[ProcessingVariable] = DEFAULT_PROCESSING_VARIABLES,
        summary_columns: Sequence[SummaryColumn] = DEFAULT_SUMMARY_COLUMNS,
        show_runview: bool = True,
        group_title: str = DEFAULT_GROUP_TITLE,
        run_title: str = DEFAULT_RUN_TITLE,
        ipts_storage_key: str = IPTSInput.DEFAULT_STORAGE_KEY,
    ) -> None:
        processing_variables = _validate_construction(
            processing_variables, grouping_function, group_column, summary_columns
        )
        validate_show_runview(show_runview)
        group_title = validate_title(group_title)
        run_title = validate_title(run_title)

        super().__init__()
        self._agent = agent
        self._grouping_function = grouping_function
        self._group_column = group_column
        self._facility = facility
        self._instrument = instrument
        self._processing_variables = processing_variables
        self._summary_columns = validate_summary_columns(summary_columns, group_column, KEY_COLUMN)
        self._column_spec: List[Tuple[str, Optional[str]]] = [(KEY_COLUMN, None), *processing_variables]
        self._show_runview = show_runview
        # The titles of the folders. Every Load builds a new inner table, which starts with the current titles.
        self._group_title = group_title
        self._run_title = run_title
        # ``_build_ui`` sets it with its first call of ``_replace_table``; ``None`` marks that no table exists yet.
        self._table: RunGroupFrozenTable = None  # type: ignore[assignment]
        self._ipts_storage_key = ipts_storage_key
        self._busy = False
        self._callbacks: List[Callable[..., Any]] = []
        self._build_ui()

    # -- UI construction ----------------------------------------------------

    def _build_ui(self) -> None:
        # Fill the available width and lay children out in a column, as IPTSTable does.
        # The container and the inner table grow to the height that the caller
        # gives the widget (e.g. via ``.style("height: 600px")``).
        # ``no-wrap`` keeps the message area below the table: with wrapping, it moves to a
        # new column to the right of a tall table. The container keeps the 300 px that the
        # inner table needs, so that the message area never overlaps the grid.
        self.classes("w-full column no-wrap")
        with self:
            with ui.row().classes("items-center w-full"):
                ui.label("IPTS:")
                self._ipts_input = IPTSInput(storage_key=self._ipts_storage_key)
                # Load on click, and also on Enter for convenience.
                self._ipts_input.on("keydown.enter", self._on_load)
                self._load_button = ui.button("Load", on_click=self._on_load)
            self._container = ui.column().classes("w-full no-wrap").style("flex: 1 1 auto; min-height: 300px")
            self._message = ui.label("").classes("text-negative").style("white-space: pre-line")
            self._message.set_visibility(False)
        self._replace_table([])

    def _set_message(self, text: str) -> None:
        """Show (or clear, when ``text`` is empty) the inline message area."""
        self._message.set_text(text)
        self._message.set_visibility(bool(text))

    def _notify(self, callback: Callable[..., Any], args: Any) -> None:
        """Call ``callback`` with an event whose sender is this widget, as NiceGUI does."""
        handle_event(callback, GenericEventArguments(sender=self, client=self.client, args=args))

    def _forward(self, callback: Callable[..., Any]) -> Callable[[GenericEventArguments], None]:
        """Return a handler for the inner table that passes its events to ``callback`` as events of this widget.

        This keeps the private inner table out of the event, and gives the callback
        the same sender and UI context for every event.
        """

        def forward(event: GenericEventArguments) -> None:
            self._notify(callback, event.args)

        return forward

    def _replace_table(self, rows: Sequence[Any]) -> None:
        """Replace the inner table with a new one that shows ``rows``.

        An empty ``rows`` creates the table with
        :meth:`RunGroupFrozenTable.empty`. The stored selection callbacks are
        registered on the new table and each receives a selection-changed event.
        """
        # A new table starts with the titles of the old one, so that an edit by the user survives the Load.
        if self._table is not None:
            self._group_title = self._table.group_title
            self._run_title = self._table.run_title
        self._container.clear()
        # The run view shows the fields that ``processing_variables`` selects, also when there are no rows.
        runview_columns = [label for label, _ in self._processing_variables]
        with self._container:
            if rows:
                self._table = RunGroupFrozenTable(
                    rows=rows,
                    grouping_function=self._grouping_function,
                    group_column=self._group_column,
                    summary_columns=self._summary_columns,
                    show_runview=self._show_runview,
                    runview_columns=runview_columns,
                    group_title=self._group_title,
                    run_title=self._run_title,
                )
            else:
                self._table = RunGroupFrozenTable.empty(
                    group_column=self._group_column,
                    summary_columns=self._summary_columns,
                    show_runview=self._show_runview,
                    runview_columns=runview_columns,
                    group_title=self._group_title,
                    run_title=self._run_title,
                )
            self._table.style("flex: 1 1 auto")
        for callback in self._callbacks:
            self._table.on_selection_change(self._forward(callback))
        for callback in self._callbacks:
            self._notify(callback, {})

    # -- data loading -------------------------------------------------------

    async def _on_load(self, _event: Any = None) -> None:
        """Fetch runs for the entered IPTS and replace the inner table."""
        # Guard against overlapping loads: the button is disabled while busy, but
        # the Enter key handler stays live and could otherwise re-enter here.
        if self._busy:
            return
        self._set_message("")
        number = self._ipts_input.parse()
        if number is None:
            self._set_message("Please enter a valid IPTS number, such as '1234', 'IPTS-1234', or 'ipts-1234'.")
            return
        experiment = f"IPTS-{number}"

        self._busy = True
        self._load_button.set_enabled(False)
        try:
            runs = await asyncio.to_thread(
                list_runs,
                self._agent,
                facility=self._facility,
                instrument=self._instrument,
                experiment=experiment,
                projection=IPTSTable.build_projection(self._column_spec),
            )
            rows = IPTSTable.rows_from_runs(runs, self._column_spec)
            self._replace_table(rows)
            if not rows:
                self._set_message(f"No runs found for {experiment}.")
            self._ipts_input.remember(number)
        except Exception as error:  # noqa: BLE001 - surface any failure to the user
            self._replace_table([])
            self._set_message(f"Could not load runs for {experiment}: {error}")
        finally:
            self._busy = False
            self._load_button.set_enabled(True)

    # -- selection ----------------------------------------------------------

    def on_selection_change(self, callback: Callable[..., Any]) -> "IPTSRunGroupFrozenTable":
        """Register ``callback`` to run when the selection changes.

        The callback also runs after every **Load** of an IPTS number, which clears
        the selection.
        Read the selection with :meth:`selected_group_indexes`,
        :meth:`selected_groups`, or :meth:`selected_source_rows`.

        Parameters
        ----------
        callback : Callable[..., Any]
            Function called on each selection change, with no arguments or with
            the event. The event's ``sender`` is this widget. Its ``args`` are
            empty after a **Load**, and hold the arguments that the grid sent for
            a change made by the user.

        Returns
        -------
        IPTSRunGroupFrozenTable
            ``self``, for chaining.
        """
        self._callbacks.append(callback)
        self._table.on_selection_change(self._forward(callback))
        return self

    async def clear_selection(self) -> None:
        """Deselect every group of the current table.

        The current table is the one that the latest **Load** created. The
        callbacks registered with :meth:`on_selection_change` run afterwards,
        because the table reports the change. Nothing happens when no group is
        selected.
        """
        await self._table.clear_selection()

    async def selected_group_indexes(self) -> Tuple[int, ...]:
        """Return the indexes into :attr:`groups` of the selected rows."""
        return await self._table.selected_group_indexes()

    async def selected_groups(self) -> Tuple[Group, ...]:
        """Return the :attr:`groups` entries of the selected rows."""
        return await self._table.selected_groups()

    async def selected_source_rows(self) -> Tuple[RowDict, ...]:
        """Return the :attr:`rows` of the selected groups."""
        return await self._table.selected_source_rows()

    def rows_for_group(self, group_index: int) -> Tuple[RowDict, ...]:
        """Return the :attr:`rows` of one group.

        Raises
        ------
        IndexError
            If the table has no groups, or ``group_index`` is out of range.
        """
        return self._table.rows_for_group(group_index)

    # -- read-only properties -----------------------------------------------

    @property
    def rows(self) -> Tuple[RowDict, ...]:
        """The row dictionaries of the last **Load**, one per run, newest first.

        Keys added to them stay visible until the next **Load**, which replaces the inner table.
        """
        return self._table.rows

    @property
    def groups(self) -> Tuple[Group, ...]:
        """One tuple of ascending indexes into :attr:`rows` per group."""
        return self._table.groups

    @property
    def group_keys(self) -> Tuple[Any, ...]:
        """The key of each group, aligned with :attr:`groups`.

        A key has the type that the grouping function returned, except that ``None``, ``NaN``, and a result that the
        guard rejects (a non-text iterable or an unhashable value) are all ``None``.
        """
        return self._table.group_keys

    @property
    def grouping_function(self) -> Callable[[Row], Any]:
        """The function that returns the group key of a row."""
        return self._grouping_function

    @property
    def group_column(self) -> str:
        """The name of the first column."""
        return self._group_column

    @property
    def group_title(self) -> str:
        """The current title of the folder of the group table, including an edit by the user."""
        return self._table.group_title

    @property
    def run_title(self) -> str:
        """The current title of the folder of the run view, including an edit by the user."""
        return self._table.run_title

    @property
    def summary_columns(self) -> Tuple[SummaryColumn, ...]:
        """The ``(label, function)`` pairs of the columns that follow the group column."""
        return self._summary_columns
