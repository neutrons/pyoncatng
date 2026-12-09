"""A reusable NiceGUI table widget for ONCat run data.

Displays one **row per run** and one **column per processing variable** (PV),
backed by AG Grid (:class:`nicegui.ui.aggrid`). The grid is deliberately locked
down to read-only browsing, while still letting the user *sort* the rows and
*select* them:

* **Read-only cells** -- no inline editing, so the user cannot change a value.
* **Sortable columns** -- a click on a header sorts the rows in ascending order
  and a second click in descending order. One column sorts at a time. A column
  sorts by numeric value when every non-blank value in it is a number, by
  instant when every non-blank value is a timestamp, and as text otherwise.
  Blank cells (``None``, ``NaN``, infinite values, and text with
  only whitespace) come last in both directions. A new table, and a table that
  gets new rows with :meth:`RunTable.set_rows`, shows the rows by decreasing
  value of the key column. The ``rows`` passed in are never reordered.
* **Timestamps in local time** -- a column whose non-blank values are all
  timestamps, such as ``2026-10-18T12:30:47.880349-05:00`` (the ``T``, the
  colon in the offset, and ``Z`` or an offset are required), shows them in the
  time zone of the browser as ``YYYY-MM-DD hh:mm AM/PM``. A browser in New York
  shows that example as ``2026-10-18 01:30 PM`` (Eastern daylight time), and a
  browser in Chicago shows ``2026-10-18 12:30 PM``. Only the display changes:
  ``rows``, the row data of the grid, and the selected rows keep the original
  strings. The column is wide enough to show the whole value. A value that is
  not a real date is shown as written and sorts last. A value formatter that
  the caller sets on a column is kept, until :meth:`RunTable.set_columns`
  replaces the column definitions. A plain ``valueFormatter`` that the caller
  sets on the column definition of an existing table takes effect when
  :meth:`RunTable.set_rows` runs next.
* **No row dragging** -- the user cannot move a row.
* **Draggable columns** -- columns can be reordered by dragging their headers
  left/right, *except* the key column (``run_number`` by default), which is
  locked to the leftmost position so no column can be dragged ahead of it.
* **Multi-row selection** -- clicking a row highlights it (clearing any prior
  selection); ``Ctrl``/``Cmd`` + click toggles individual rows; ``Shift`` +
  click selects the contiguous range from the anchor row. Read the current
  selection with the inherited :meth:`~nicegui.ui.aggrid.get_selected_rows`, or
  react to changes via :meth:`RunTable.on_selection_change`.

Fetching the data from ONCat is intentionally out of scope: a caller builds the
ordered list of PV column names and the ``rows`` (a list of per-run dicts keyed
by PV name) and hands them to the constructor. Column name, header label, and
row-dict key are all the same PV string (``name == label == field``).
"""

from typing import Any, Callable, Dict, List, Optional, Sequence

from nicegui import ui

from pyoncatng.widgets.sorting import (
    NUMBER_COMPARATOR,
    TEXT_COMPARATOR,
    TIMESTAMP_COMPARATOR,
    TIMESTAMP_FORMATTER,
    is_number_column,
    is_timestamp_column,
)

# Applied to every column. Cells are read-only, so the user cannot change a value, but a header click sorts the rows:
# first ascending, then descending. Columns stay resizable and (by default) movable.
DEFAULT_COL_DEF: Dict[str, Any] = {
    "editable": False,
    "sortable": True,
    "sortingOrder": ["asc", "desc"],
    "resizable": True,
}

# Narrowest width, in pixels, of a column that shows timestamps. The value ``2026-10-18 01:30 PM`` takes about 134 px
# in the 14 px font of the grid, and the padding of a cell adds 30 px, so this width leaves room for another font.
TIMESTAMP_MIN_WIDTH = 180

# Default PV pinned to the leftmost, non-draggable column.
DEFAULT_KEY_COLUMN = "run_number"

Row = Dict[str, Any]


class RunTable(ui.aggrid):
    """Selectable, otherwise read-only AG Grid of runs (rows) by PVs (columns).

    Params
    ------
    columns : sequence of str
        Ordered PV names, one per column. Must include ``key_column``. Each PV
        name is used as the column field, the header label, and the row-dict key.
    rows : sequence of dict, optional
        One dict per run, keyed by PV name; a missing key renders as an empty
        cell. Defaults to no rows. The grid shows them by decreasing value of
        ``key_column`` until the user sorts another column.
    key_column : str, optional
        The PV pinned to the leftmost, non-draggable column. Defaults to
        ``"run_number"``.
    """

    def __init__(
        self,
        *,
        columns: Sequence[str],
        rows: Optional[Sequence[Row]] = None,
        key_column: str = DEFAULT_KEY_COLUMN,
    ) -> None:
        self._columns = list(columns)
        self._key_column = key_column
        super().__init__(self.build_options(self._columns, rows, key_column))

    # -- option construction (pure; unit-testable without a UI context) -----

    @staticmethod
    def _classify(column_def: Dict[str, Any], rows: Sequence[Row]) -> None:
        """Set the comparator of a column definition, and its value formatter if the column holds timestamps.

        The values of ``rows`` for the field decide: numbers sort by value, timestamps sort by instant and are shown in
        local time, and every other column sorts as text. The value formatter of the timestamps is added only when the
        definition has none, under either ``valueFormatter`` or ``:valueFormatter`` (NiceGUI turns the second into the
        first, replacing it), and is removed only when it is the one that this method added, so a formatter that the
        caller set is never replaced or removed. A plain ``valueFormatter`` that the caller sets on a column that
        already has the formatter of this method wins: this method removes its own ``:valueFormatter``, because NiceGUI
        would replace the plain one with it. The minimum width :data:`TIMESTAMP_MIN_WIDTH` goes with the formatter
        that this method added: it is set only then, never replaces a ``minWidth`` of the caller, and is removed with
        the formatter.
        """
        values = [row.get(column_def["field"]) for row in rows]
        timestamps = False
        if is_number_column(values):
            column_def[":comparator"] = NUMBER_COMPARATOR
        elif is_timestamp_column(values):
            column_def[":comparator"] = TIMESTAMP_COMPARATOR
            timestamps = True
        else:
            column_def[":comparator"] = TEXT_COMPARATOR
        if timestamps and "valueFormatter" not in column_def:
            if ":valueFormatter" not in column_def:
                column_def[":valueFormatter"] = TIMESTAMP_FORMATTER
                column_def.setdefault("minWidth", TIMESTAMP_MIN_WIDTH)
            return
        # The column is not shown with the formatter of this method: remove it, and its width, if it is there.
        if column_def.get(":valueFormatter") == TIMESTAMP_FORMATTER:
            del column_def[":valueFormatter"]
            if column_def.get("minWidth") == TIMESTAMP_MIN_WIDTH:
                del column_def["minWidth"]

    @staticmethod
    def build_column_defs(
        columns: Sequence[str],
        key_column: str = DEFAULT_KEY_COLUMN,
        rows: Sequence[Row] = (),
    ) -> List[Dict[str, Any]]:
        """Build the AG Grid ``columnDefs`` for ``columns``.

        The key column is emitted **first** and locked to the left edge
        (``lockPosition`` + ``suppressMovable``), so it cannot be dragged and no
        other column can be dragged ahead of it. It is also sorted by decreasing
        value when the grid is created. The remaining columns keep the order
        given in ``columns`` and stay draggable.

        Each column gets the comparator for numbers, for timestamps, or for text,
        chosen from the values that ``rows`` holds for it (see
        :func:`~pyoncatng.widgets.sorting.is_number_column` and
        :func:`~pyoncatng.widgets.sorting.is_timestamp_column`). A column of
        timestamps also gets the value formatter that shows them in local time.
        Without ``rows``, every column sorts as text.

        Raises
        ------
        ValueError
            If ``key_column`` is not present in ``columns``, or if ``columns``
            contains duplicate names.
        """
        columns = list(columns)
        if key_column not in columns:
            raise ValueError(f"key_column {key_column!r} must be one of the columns: {columns}.")
        if len(set(columns)) != len(columns):
            # Duplicate fields would bind several columns to the same value.
            raise ValueError(f"columns must be unique, got: {columns}.")

        # Key column first and locked left, regardless of its slot in `columns`, and sorted by decreasing value.
        defs: List[Dict[str, Any]] = [
            {
                "field": key_column,
                "headerName": key_column,
                "lockPosition": "left",
                "suppressMovable": True,
                "sort": "desc",
            }
        ]
        # Remaining columns in their given order; movable, read-only by default.
        defs.extend({"field": field, "headerName": field} for field in columns if field != key_column)
        for column_def in defs:
            RunTable._classify(column_def, rows)
        return defs

    @classmethod
    def build_options(
        cls,
        columns: Sequence[str],
        rows: Optional[Sequence[Row]],
        key_column: str = DEFAULT_KEY_COLUMN,
    ) -> Dict[str, Any]:
        """Assemble the full AG Grid options dict backing the widget.

        Rows are shallow-copied so later external mutation of the caller's list
        does not silently change the grid (and vice versa). They keep the order
        given: the grid sorts them by the key column.
        """
        row_data = [dict(row) for row in (rows or [])]
        return {
            "columnDefs": cls.build_column_defs(columns, key_column, rows=row_data),
            "rowData": row_data,
            "defaultColDef": {**DEFAULT_COL_DEF, "sortingOrder": list(DEFAULT_COL_DEF["sortingOrder"])},
            # One column sorts at a time: a Shift + click on a header does not add a second sort key.
            "suppressMultiSort": True,
            # No column opts into rowDrag, but forbid row dragging explicitly so
            # the row order stays fixed even if a column later enables it.
            "suppressRowDrag": True,
            # Rows are flat dicts keyed by the column name, so a column name that
            # contains a dot (such as "motor.readX") is a plain key. Without this
            # option AG Grid reads the dot as a path into nested data and the
            # cells of that column are blank.
            "suppressFieldDotNotation": True,
            # Enable multi-row selection via AG Grid's current object API (the
            # legacy "multiple" string is deprecated as of AG Grid 32.2). AG Grid
            # handles the modifiers itself: plain click selects one row,
            # Ctrl/Cmd+click toggles a row, and Shift+click selects the
            # contiguous range from the anchor row. Click selection defaults off
            # in the new API, so enable it explicitly; checkboxes default on, so
            # turn them (and the header "select all") off for row-click-only UX.
            "rowSelection": {
                "mode": "multiRow",
                "enableClickSelection": True,
                "checkboxes": False,
                "headerCheckbox": False,
            },
        }

    # -- data updates -------------------------------------------------------

    def set_rows(self, rows: Sequence[Row]) -> None:
        """Replace the displayed rows and refresh the grid.

        The grid is rebuilt, so the selection and any sort chosen by the user are cleared, and the rows appear by
        decreasing value of the key column. The columns are classified again, as numbers, timestamps or text, from the
        new rows. Other properties of the column definitions, such as ones that the caller added, are kept, including a
        value formatter that the caller set.
        The order of ``rows`` is not changed.
        """
        row_data = [dict(row) for row in rows]
        # Only the sorting and the timestamp formatter of RunTable change, so the properties that the caller added to a
        # column definition survive.
        for column_def in self.options["columnDefs"]:
            field = column_def.get("field")
            if field is None:
                continue
            self._classify(column_def, row_data)
            if field == self._key_column:
                column_def["sort"] = "desc"
        self.options["rowData"] = row_data
        self.update()

    def set_columns(self, columns: Sequence[str]) -> None:
        """Replace the columns and refresh the grid.

        The rows are kept. The grid is rebuilt, so the selection and any sort chosen by the user are cleared. The key
        column stays first, locked to the left, and sorted by decreasing value, and the other columns follow in the
        order given. Each column is classified again, as numbers, timestamps or text, from the
        rows. Properties that the caller added to the previous column definitions are not kept.

        Raises
        ------
        ValueError
            If ``columns`` lacks the key column or holds a name twice. The grid is not changed.
        """
        column_defs = self.build_column_defs(columns, self._key_column, rows=self.options["rowData"])
        self._columns = list(columns)
        self.options["columnDefs"] = column_defs
        self.update()

    # -- selection ----------------------------------------------------------

    def on_selection_change(self, callback: Callable[..., Any]) -> "RunTable":
        """Register ``callback`` to run whenever the row selection changes.

        Read the selected rows from within (or after) the callback with the
        inherited async :meth:`~nicegui.ui.aggrid.get_selected_rows`. Returns
        ``self`` for chaining.
        """
        self.on("selectionChanged", callback)
        return self

    async def clear_selection(self) -> None:
        """Deselect every row.

        The grid reports the change, so the callbacks registered with
        :meth:`on_selection_change` run afterwards. Nothing happens when no row
        is selected.
        """
        await self.run_grid_method("deselectAll")
