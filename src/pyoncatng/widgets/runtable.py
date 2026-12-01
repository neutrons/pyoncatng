"""A reusable NiceGUI table widget for ONCat run data.

Displays one **row per run** and one **column per processing variable** (PV),
backed by AG Grid (:class:`nicegui.ui.aggrid`). The grid is deliberately locked
down to read-only browsing of a fixed run ordering, while still letting the user
*select* rows:

* **Read-only cells** -- no inline editing, so the user cannot change a value.
* **No row sorting** -- header clicks do not reorder the rows, so the rows stay
  in exactly the order of the ``rows`` passed in.
* **No row dragging** -- the row order is fixed.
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

# Applied to every column. Cells are read-only and header clicks never sort, so
# neither the values nor the row order can be changed by the user. Columns stay
# resizable and (by default) movable.
DEFAULT_COL_DEF: Dict[str, Any] = {
    "editable": False,
    "sortable": False,
    "resizable": True,
}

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
        cell. Defaults to no rows. Rows render in the given order and stay put.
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
    def build_column_defs(
        columns: Sequence[str],
        key_column: str = DEFAULT_KEY_COLUMN,
    ) -> List[Dict[str, Any]]:
        """Build the AG Grid ``columnDefs`` for ``columns``.

        The key column is emitted **first** and locked to the left edge
        (``lockPosition`` + ``suppressMovable``), so it cannot be dragged and no
        other column can be dragged ahead of it. The remaining columns keep the
        order given in ``columns`` and stay draggable.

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

        # Key column first and locked left, regardless of its slot in `columns`.
        defs: List[Dict[str, Any]] = [
            {
                "field": key_column,
                "headerName": key_column,
                "lockPosition": "left",
                "suppressMovable": True,
            }
        ]
        # Remaining columns in their given order; movable, read-only by default.
        defs.extend({"field": field, "headerName": field} for field in columns if field != key_column)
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
        does not silently change the grid (and vice versa).
        """
        return {
            "columnDefs": cls.build_column_defs(columns, key_column),
            "rowData": [dict(row) for row in (rows or [])],
            "defaultColDef": dict(DEFAULT_COL_DEF),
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
        """Replace the displayed rows (order preserved) and refresh the grid."""
        self.options["rowData"] = [dict(row) for row in rows]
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
