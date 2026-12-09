"""Tests for the RunTable widget.

Two layers:

* **Unit tests** on the pure option builders (``build_column_defs`` /
  ``build_options``), which need no UI context and assert every locked-down
  behavior (read-only, sortable columns, no row drag, key column first & locked).
* **Widget tests** via NiceGUI's in-process ``user`` simulation, asserting the
  page renders and the live element carries the expected options. AG Grid cell
  content is rendered client-side and is not visible to the simulation, so the
  data is verified through the element's ``options`` rather than ``should_see``.
"""

from decimal import Decimal

import numpy
import pytest
from nicegui.testing import User

from pyoncatng.widgets.runtable import DEFAULT_COL_DEF, TIMESTAMP_MIN_WIDTH, RunTable
from pyoncatng.widgets.sorting import NUMBER_COMPARATOR, TEXT_COMPARATOR, TIMESTAMP_COMPARATOR, TIMESTAMP_FORMATTER

# -- unit tests: build_column_defs --------------------------------------------


def test_column_defs_key_column_first_and_locked() -> None:
    defs = RunTable.build_column_defs(["run_title", "run_number", "start_time"])
    # run_number is forced first regardless of its position in the input...
    assert [d["field"] for d in defs] == ["run_number", "run_title", "start_time"]
    # ...and locked to the left edge so nothing can be dragged ahead of it.
    assert defs[0]["lockPosition"] == "left"
    assert defs[0]["suppressMovable"] is True


def test_column_defs_other_columns_are_movable() -> None:
    defs = RunTable.build_column_defs(["run_number", "run_title", "start_time"])
    for definition in defs[1:]:
        assert "lockPosition" not in definition
        assert "suppressMovable" not in definition


def test_column_defs_header_equals_field() -> None:
    defs = RunTable.build_column_defs(["run_number", "LambdaRequest"])
    for definition in defs:
        assert definition["headerName"] == definition["field"]


def test_column_defs_requires_key_column() -> None:
    with pytest.raises(ValueError):
        RunTable.build_column_defs(["run_title", "start_time"])


def test_column_defs_rejects_duplicate_columns() -> None:
    with pytest.raises(ValueError):
        RunTable.build_column_defs(["run_number", "run_title", "run_title"])


def test_column_defs_custom_key_column() -> None:
    defs = RunTable.build_column_defs(["a", "b", "c"], key_column="b")
    assert defs[0]["field"] == "b"
    assert defs[0]["suppressMovable"] is True


# -- unit tests: build_options ------------------------------------------------


def test_options_cells_read_only() -> None:
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["defaultColDef"]["editable"] is False


def test_options_columns_sort_ascending_then_descending() -> None:
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["defaultColDef"]["sortable"] is True
    assert opts["defaultColDef"]["sortingOrder"] == ["asc", "desc"]


def test_options_sorting_order_is_a_copy_of_the_constant() -> None:
    opts = RunTable.build_options(["run_number"], rows=None)
    opts["defaultColDef"]["sortingOrder"].append("changed")
    assert DEFAULT_COL_DEF["sortingOrder"] == ["asc", "desc"]


def test_options_sort_one_column_at_a_time() -> None:
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["suppressMultiSort"] is True


def test_options_no_row_dragging() -> None:
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["suppressRowDrag"] is True


def test_build_options_treats_dots_in_column_names_as_plain_keys() -> None:
    opts = RunTable.build_options(["ID", "motor.readX"], rows=[{"ID": 1, "motor.readX": 2.5}], key_column="ID")
    assert opts["suppressFieldDotNotation"] is True
    assert [column["field"] for column in opts["columnDefs"]] == ["ID", "motor.readX"]
    assert opts["rowData"] == [{"ID": 1, "motor.readX": 2.5}]


def test_options_multiple_row_selection() -> None:
    # Current AG Grid object API (not the deprecated "multiple" string): row
    # multi-select, click enabled, no checkbox column or header select-all.
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["rowSelection"] == {
        "mode": "multiRow",
        "enableClickSelection": True,
        "checkboxes": False,
        "headerCheckbox": False,
    }


def test_options_selection_does_not_relax_lockdowns() -> None:
    # Enabling selection must leave read-only / no-drag intact.
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["rowSelection"]["mode"] == "multiRow"
    assert opts["defaultColDef"]["editable"] is False
    assert opts["suppressRowDrag"] is True


def test_options_row_order_preserved() -> None:
    rows = [{"run_number": 3}, {"run_number": 1}, {"run_number": 2}]
    opts = RunTable.build_options(["run_number"], rows=rows)
    assert [r["run_number"] for r in opts["rowData"]] == [3, 1, 2]


def test_options_copies_rows_defensively() -> None:
    rows = [{"run_number": 1}]
    opts = RunTable.build_options(["run_number"], rows=rows)
    opts["rowData"][0]["run_number"] = 99
    assert rows[0]["run_number"] == 1  # caller's list is untouched


def test_options_empty_rows_default() -> None:
    opts = RunTable.build_options(["run_number"], rows=None)
    assert opts["rowData"] == []


def test_default_col_def_constant_is_read_only_and_sortable() -> None:
    assert DEFAULT_COL_DEF["editable"] is False
    assert DEFAULT_COL_DEF["sortable"] is True


# -- unit tests: sorting ------------------------------------------------------


def test_only_the_key_column_is_sorted_initially_and_in_descending_order() -> None:
    defs = RunTable.build_column_defs(["a", "b", "c"], key_column="b")
    assert [d.get("sort") for d in defs] == ["desc", None, None]


def test_options_keep_the_input_order_of_the_rows() -> None:
    # The grid sorts by the key column, so the rows handed to it are not reordered.
    rows = [{"run_number": 1}, {"run_number": 3}, {"run_number": 2}]
    opts = RunTable.build_options(["run_number"], rows=rows)
    assert [r["run_number"] for r in opts["rowData"]] == [1, 3, 2]


def test_columns_sort_as_text_without_rows() -> None:
    defs = RunTable.build_column_defs(["run_number", "title"])
    assert [d[":comparator"] for d in defs] == [TEXT_COMPARATOR, TEXT_COMPARATOR]


@pytest.mark.parametrize(
    "values, is_number",
    [
        ([3, 1, 2], True),
        ([3, 1.5, 2], True),
        ([numpy.int64(3), numpy.int64(1)], True),
        ([Decimal("3.5"), Decimal("1")], True),
        ([3, None, 2], True),
        ([3, float("nan"), float("inf"), -float("inf")], True),
        ([3, "  ", ""], True),
        ([1, "2"], False),
        (["1", "2"], False),
        ([1, "a"], False),
        ([True, False], False),
        ([1, True], False),
        ([None, float("nan"), "  "], False),
        ([], False),
        ([3, "\x1c"], False),
        ([3, "\u00a0"], True),
        ([3, "\ufeff"], True),
        ([3, " "], True),
    ],
)
def test_column_sorts_by_number_only_when_every_value_is_a_number(values: list, is_number: bool) -> None:
    rows = [{"x": value} for value in values]
    defs = RunTable.build_column_defs(["x"], key_column="x", rows=rows)
    assert defs[0][":comparator"] == (NUMBER_COMPARATOR if is_number else TEXT_COMPARATOR)


def test_row_without_the_column_counts_as_blank() -> None:
    rows = [{"a": 1, "b": 5}, {"a": 2}]
    defs = RunTable.build_column_defs(["a", "b"], key_column="a", rows=rows)
    assert [d[":comparator"] for d in defs] == [NUMBER_COMPARATOR, NUMBER_COMPARATOR]


TIMESTAMPS = ["2026-01-15T17:00:00Z", "2026-07-15T12:00:00-04:00", None]


def test_a_column_of_timestamps_sorts_by_instant_and_shows_the_local_time() -> None:
    rows = [{"run_number": index, "start_time": value} for index, value in enumerate(TIMESTAMPS)]
    defs = RunTable.build_column_defs(["run_number", "start_time"], rows=rows)
    assert defs[0][":comparator"] == NUMBER_COMPARATOR
    assert ":valueFormatter" not in defs[0]
    assert defs[1][":comparator"] == TIMESTAMP_COMPARATOR
    assert defs[1][":valueFormatter"] == TIMESTAMP_FORMATTER
    assert defs[1]["minWidth"] == TIMESTAMP_MIN_WIDTH
    assert "minWidth" not in defs[0]


@pytest.mark.parametrize(
    "values",
    [
        [1, 2],
        ["a", "b"],
        ["2026-01-15T17:00:00Z", "2026-01-15 17:00"],
        ["2026-01-15T17:00:00"],
        [None, ""],
        [],
    ],
)
def test_any_other_column_has_no_value_formatter(values: list) -> None:
    rows = [{"x": value} for value in values]
    defs = RunTable.build_column_defs(["x"], key_column="x", rows=rows)
    assert ":valueFormatter" not in defs[0]
    assert "minWidth" not in defs[0]
    assert defs[0][":comparator"] != TIMESTAMP_COMPARATOR


def test_the_key_column_can_hold_timestamps_and_stays_sorted_in_descending_order() -> None:
    rows = [{"when": value} for value in TIMESTAMPS]
    defs = RunTable.build_column_defs(["when"], key_column="when", rows=rows)
    assert defs[0][":valueFormatter"] == TIMESTAMP_FORMATTER
    assert defs[0]["sort"] == "desc"
    assert defs[0]["lockPosition"] == "left"


def test_options_keep_the_timestamps_as_the_strings_that_were_given() -> None:
    rows = [{"run_number": index, "start_time": value} for index, value in enumerate(TIMESTAMPS)]
    assert RunTable.build_options(["run_number", "start_time"], rows)["rowData"] == rows


# -- widget tests: live element via the user simulation -----------------------


async def test_runtable_renders(user: User) -> None:
    await user.open("/runtable")
    await user.should_see(kind=RunTable)


async def test_runtable_element_options_wired(user: User) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))
    opts = grid.options
    assert opts["defaultColDef"]["editable"] is False
    assert opts["defaultColDef"]["sortable"] is True
    assert opts["suppressRowDrag"] is True
    assert opts["rowSelection"]["mode"] == "multiRow"
    assert opts["rowSelection"]["enableClickSelection"] is True
    assert opts["rowSelection"]["checkboxes"] is False
    assert opts["columnDefs"][0]["field"] == "run_number"
    assert opts["columnDefs"][0]["lockPosition"] == "left"
    assert len(opts["rowData"]) == 3


async def test_runtable_forces_key_column_first(user: User) -> None:
    await user.open("/runtable-keylast")
    grid = next(iter(user.find(RunTable).elements))
    assert grid.options["columnDefs"][0]["field"] == "run_number"


async def test_runtable_empty_renders(user: User) -> None:
    await user.open("/runtable-empty")
    grid = next(iter(user.find(RunTable).elements))
    assert grid.options["rowData"] == []


async def test_runtable_set_rows_preserves_order(user: User) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))
    grid.set_rows([{"run_number": 9}, {"run_number": 7}, {"run_number": 8}])
    assert [r["run_number"] for r in grid.options["rowData"]] == [9, 7, 8]


async def test_runtable_set_rows_classifies_the_columns_again(user: User) -> None:
    await user.open("/runtable-empty")
    grid = next(iter(user.find(RunTable).elements))
    assert grid.options["columnDefs"][0][":comparator"] == TEXT_COMPARATOR
    grid.set_rows([{"run_number": 9}, {"run_number": 10}])
    assert grid.options["columnDefs"][0][":comparator"] == NUMBER_COMPARATOR
    assert grid.options["columnDefs"][0]["sort"] == "desc"
    grid.set_rows([{"run_number": "9"}, {"run_number": "10"}])
    assert grid.options["columnDefs"][0][":comparator"] == TEXT_COMPARATOR
    assert grid.options["columnDefs"][0]["sort"] == "desc"


def _column(grid: RunTable, field: str) -> dict:
    return next(definition for definition in grid.options["columnDefs"] if definition["field"] == field)


async def test_runtable_shows_a_column_of_timestamps_in_local_time(user: User) -> None:
    await user.open("/runtable-timestamps")
    grid = next(iter(user.find(RunTable).elements))
    assert _column(grid, "start_time")[":comparator"] == TIMESTAMP_COMPARATOR
    assert _column(grid, "start_time")[":valueFormatter"] == TIMESTAMP_FORMATTER
    assert ":valueFormatter" not in _column(grid, "run_number")
    # The row values stay as the strings that were given.
    assert [row["start_time"] for row in grid.options["rowData"]] == [
        "2026-10-18T12:30:47.880349123-05:00",
        "2026-01-15T17:00:00Z",
        "2026-07-15T12:00:00-04:00",
    ]


def test_the_minimum_width_of_a_column_of_timestamps_is_set_and_removed_with_the_formatter() -> None:
    column_def = {"field": "when"}
    timestamps = [{"when": "2026-01-15T17:00:00Z"}]
    RunTable._classify(column_def, timestamps)
    assert column_def["minWidth"] == TIMESTAMP_MIN_WIDTH
    RunTable._classify(column_def, [{"when": "later"}])
    assert "minWidth" not in column_def
    assert ":valueFormatter" not in column_def


def test_the_minimum_width_that_the_caller_set_is_kept() -> None:
    timestamps = [{"when": "2026-01-15T17:00:00Z"}]
    column_def = {"field": "when", "minWidth": 90}
    RunTable._classify(column_def, timestamps)
    assert column_def["minWidth"] == 90
    RunTable._classify(column_def, [{"when": "later"}])
    assert column_def["minWidth"] == 90


def test_a_column_with_a_formatter_of_the_caller_gets_no_minimum_width() -> None:
    column_def = {"field": "when", ":valueFormatter": "(params) => params.value"}
    RunTable._classify(column_def, [{"when": "2026-01-15T17:00:00Z"}])
    assert "minWidth" not in column_def


@pytest.mark.parametrize("key", ["valueFormatter", ":valueFormatter"])
def test_a_formatter_that_the_caller_set_under_either_key_is_not_replaced(key: str) -> None:
    # NiceGUI turns the key ":valueFormatter" into "valueFormatter", replacing any plain "valueFormatter" of the column.
    column_def = {"field": "when", key: "(params) => params.value"}
    RunTable._classify(column_def, [{"when": "2026-01-15T17:00:00Z"}])
    assert column_def == {"field": "when", key: "(params) => params.value", ":comparator": TIMESTAMP_COMPARATOR}


async def test_runtable_set_rows_adds_and_removes_its_value_formatter(user: User) -> None:
    await user.open("/runtable-timestamps")
    grid = next(iter(user.find(RunTable).elements))
    grid.set_rows([{"run_number": 2, "start_time": "2026-01-15 17:00"}, {"run_number": 1, "start_time": "later"}])
    assert ":valueFormatter" not in _column(grid, "start_time")
    assert _column(grid, "start_time")[":comparator"] == TEXT_COMPARATOR
    grid.set_rows([{"run_number": 1, "start_time": "2026-01-15T17:00:00Z"}])
    assert _column(grid, "start_time")[":valueFormatter"] == TIMESTAMP_FORMATTER
    assert _column(grid, "start_time")[":comparator"] == TIMESTAMP_COMPARATOR


def test_a_plain_formatter_that_the_caller_sets_on_a_formatted_column_replaces_the_one_of_the_table() -> None:
    timestamps = [{"when": "2026-01-15T17:00:00Z"}]
    column_def: dict = {"field": "when"}
    RunTable._classify(column_def, timestamps)
    assert column_def[":valueFormatter"] == TIMESTAMP_FORMATTER
    column_def["valueFormatter"] = "(params) => params.value"
    RunTable._classify(column_def, timestamps)
    # NiceGUI would replace the plain key with the colon key, so the table removes its own and its width.
    assert column_def == {
        "field": "when",
        "valueFormatter": "(params) => params.value",
        ":comparator": TIMESTAMP_COMPARATOR,
    }


async def test_runtable_set_rows_takes_the_plain_value_formatter_that_the_caller_set(user: User) -> None:
    await user.open("/runtable-timestamps")
    grid = next(iter(user.find(RunTable).elements))
    assert _column(grid, "start_time")[":valueFormatter"] == TIMESTAMP_FORMATTER
    _column(grid, "start_time")["valueFormatter"] = "(params) => params.value.toUpperCase()"
    grid.set_rows([{"run_number": 1, "start_time": "2026-01-15T17:00:00Z"}])
    assert ":valueFormatter" not in _column(grid, "start_time")
    assert _column(grid, "start_time")["valueFormatter"] == "(params) => params.value.toUpperCase()"
    assert _column(grid, "start_time")[":comparator"] == TIMESTAMP_COMPARATOR


@pytest.mark.parametrize(
    ("start_time", "comparator"),
    [("2026-01-15T17:00:00Z", TIMESTAMP_COMPARATOR), ("2026-01-15 17:00", TEXT_COMPARATOR)],
)
async def test_runtable_set_rows_keeps_the_value_formatter_that_the_caller_set(
    user: User, start_time: str, comparator: str
) -> None:
    await user.open("/runtable-timestamps")
    grid = next(iter(user.find(RunTable).elements))
    own_formatter = "(params) => params.value.toUpperCase()"
    _column(grid, "start_time")[":valueFormatter"] = own_formatter
    grid.set_rows([{"run_number": 1, "start_time": start_time}])
    assert _column(grid, "start_time")[":valueFormatter"] == own_formatter
    assert _column(grid, "start_time")[":comparator"] == comparator


async def test_runtable_set_columns_classifies_the_columns_again_on_the_kept_rows(user: User) -> None:
    await user.open("/runtable-timestamps")
    grid = next(iter(user.find(RunTable).elements))
    _column(grid, "start_time")[":valueFormatter"] = "(params) => params.value"
    grid.set_columns(["start_time", "run_number"])
    assert _column(grid, "start_time")[":valueFormatter"] == TIMESTAMP_FORMATTER
    assert _column(grid, "start_time")[":comparator"] == TIMESTAMP_COMPARATOR


async def test_runtable_selected_rows_keep_the_timestamps_as_the_strings_that_were_given(
    user: User, monkeypatch
) -> None:
    await user.open("/runtable-timestamps")
    grid = next(iter(user.find(RunTable).elements))
    rows = [dict(row) for row in grid.options["rowData"]]

    async def fake_run_grid_method(name: str):
        assert name == "getSelectedRows"
        return rows[:2]

    monkeypatch.setattr(grid, "run_grid_method", fake_run_grid_method)
    assert [row["start_time"] for row in await grid.get_selected_rows()] == [
        "2026-10-18T12:30:47.880349123-05:00",
        "2026-01-15T17:00:00Z",
    ]


async def test_runtable_set_rows_keeps_the_properties_added_to_the_column_definitions(user: User) -> None:
    await user.open("/runtable-empty")
    grid = next(iter(user.find(RunTable).elements))
    grid.options["columnDefs"][0].update({"flex": 1, "tooltipField": "run_number"})
    grid.set_rows([{"run_number": 9}, {"run_number": 10}])
    column_def = grid.options["columnDefs"][0]
    assert column_def["flex"] == 1
    assert column_def["tooltipField"] == "run_number"
    assert column_def[":comparator"] == NUMBER_COMPARATOR
    assert column_def["sort"] == "desc"


async def test_runtable_on_selection_change_fires_handler(user: User, monkeypatch) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))

    # Spy on the public registration surface (grid.on) rather than NiceGUI's
    # private listener internals: capture the handler AG Grid would invoke.
    captured: dict[str, object] = {}

    def fake_on(event, handler):
        captured[event] = handler
        return grid  # preserve chaining

    monkeypatch.setattr(grid, "on", fake_on)

    fired: list[object] = []

    # Registration returns the grid (chainable) and wires the selectionChanged event.
    assert grid.on_selection_change(lambda: fired.append(True)) is grid
    assert "selectionChanged" in captured

    # Invoke the registered handler to confirm it actually runs.
    captured["selectionChanged"]()
    assert fired == [True]


async def test_runtable_get_selected_rows_reads_client_data(user: User, monkeypatch) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))

    selected = [{"run_number": 7}, {"run_number": 8}]

    async def fake_run_grid_method(name: str):
        assert name == "getSelectedRows"
        return selected

    # Stub the AG Grid client round-trip so the real get_selected_rows body runs
    # headlessly and returns the client's selection.
    monkeypatch.setattr(grid, "run_grid_method", fake_run_grid_method)
    assert await grid.get_selected_rows() == selected


async def test_runtable_clear_selection_deselects_all_rows(user: User, monkeypatch) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))

    calls = []

    async def fake_run_grid_method(name: str):
        calls.append(name)

    monkeypatch.setattr(grid, "run_grid_method", fake_run_grid_method)
    assert await grid.clear_selection() is None
    assert calls == ["deselectAll"]


async def test_runtable_bad_key_column_reports_error(user: User) -> None:
    await user.open("/runtable-badkey")
    await user.should_see("error:")


async def test_runtable_set_columns_replaces_the_columns_and_keeps_the_rows(user: User) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))
    rows = [dict(row) for row in grid.options["rowData"]]
    grid.set_columns(["run_number", "run_title"])
    assert [definition["field"] for definition in grid.options["columnDefs"]] == ["run_number", "run_title"]
    assert grid.options["rowData"] == rows


async def test_runtable_set_columns_keeps_the_key_column_first_and_sorted(user: User) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))
    grid.set_columns(["run_title", "start_time", "run_number"])
    first = grid.options["columnDefs"][0]
    assert [definition["field"] for definition in grid.options["columnDefs"]] == [
        "run_number",
        "run_title",
        "start_time",
    ]
    assert first["lockPosition"] == "left"
    assert first["sort"] == "desc"


@pytest.mark.parametrize("columns", [["run_title"], ["run_number", "run_title", "run_title"]])
async def test_runtable_set_columns_rejects_a_missing_key_column_or_duplicates(user: User, columns: list) -> None:
    await user.open("/runtable")
    grid = next(iter(user.find(RunTable).elements))
    before = [dict(definition) for definition in grid.options["columnDefs"]]
    with pytest.raises(ValueError):
        grid.set_columns(columns)
    assert grid.options["columnDefs"] == before
