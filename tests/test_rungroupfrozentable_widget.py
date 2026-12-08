"""Tests for the RunGroupFrozenTable widget.

Two layers (mirroring ``test_runtable_widget.py``):

* **Unit tests** on the pure helpers (``run_id``,
  ``validate_group_column``, ``validate_rows``, ``compute_group_keys``,
  ``build_groups``, ``build_group_rows``, ``column_names``), which need no UI
  context.
* **Widget tests** via NiceGUI's in-process ``user`` simulation. AG Grid cells
  are rendered client-side, so the data is verified through the inner
  RunTable's ``options``. Tests that need their own input rows build the widget
  inside the page's client context (``with user:``).
"""

import asyncio
import copy
from types import MappingProxyType

import pytest
from nicegui.testing import User

from pyoncatng import DEFAULT_SUMMARY_COLUMNS, by_pv, max_id, min_id, value_of_first
from pyoncatng.widgets.rungroupfrozentable import (
    GROUP_INDEX_KEY,
    RunGroupFrozenTable,
    build_group_rows,
    build_groups,
    build_runview_rows,
    column_names,
    compute_group_keys,
    resolve_runview_columns,
    run_id,
    runview_column_names,
    validate_group_column,
    validate_grouping_function,
    validate_rows,
    validate_show_runview,
    validate_summary_columns,
)
from pyoncatng.widgets.runtable import RunTable
from pyoncatng.widgets.sorting import NUMBER_COMPARATOR, TEXT_COMPARATOR
from pyoncatng.widgets.titledruntable import TitledRunTable

# Title "A" at indexes 0, 1, 3 (IDs out of order and non-consecutive); Title "B"
# at index 2 with a str ID.
ROWS = [
    {"ID": 124, "Title": "A", "Run": "r124"},
    {"ID": 129, "Title": "A", "Run": "r129"},
    {"ID": "125", "Title": "B", "Run": "r125"},
    {"ID": 123, "Title": "A", "Run": "r123"},
]


def _groups(rows, column: str = "Title"):
    """Group ``rows`` by the value of ``column``, as the widget does with ``by_pv``."""
    return build_groups(compute_group_keys(rows, by_pv(column)))[0]


def _group_rows(rows, column: str = "Title", summary_columns=DEFAULT_SUMMARY_COLUMNS):
    """Build the grid rows of ``rows`` grouped by the value of ``column``."""
    groups, group_keys = build_groups(compute_group_keys(rows, by_pv(column)))
    return build_group_rows(rows, groups, group_keys, column, summary_columns=summary_columns)


# -- unit tests: grouping -----------------------------------------------------


def test_build_groups_by_matching_values() -> None:
    assert _groups(ROWS) == ((0, 1, 3), (2,))


def test_build_groups_is_tuple_of_int_tuples() -> None:
    groups = _groups(ROWS)
    assert isinstance(groups, tuple)
    assert all(isinstance(group, tuple) for group in groups)
    assert all(isinstance(index, int) for group in groups for index in group)


def test_build_groups_key_is_configurable() -> None:
    rows = [
        {"ID": 1, "Title": "A", "Sample": "S2"},
        {"ID": 2, "Title": "A", "Sample": "S1"},
        {"ID": 3, "Title": "B", "Sample": "S2"},
    ]
    assert _groups(rows, "Sample") == ((0, 2), (1,))


def test_build_groups_follow_first_occurrence() -> None:
    rows = [{"ID": 1, "Title": "Z"}, {"ID": 2, "Title": "A"}, {"ID": 3, "Title": "Z"}]
    assert _groups(rows) == ((0, 2), (1,))


def test_build_groups_use_exact_equality() -> None:
    rows = [{"ID": 1, "Title": "A"}, {"ID": 2, "Title": "A "}, {"ID": 3, "Title": "a"}]
    assert _groups(rows) == ((0,), (1,), (2,))


def test_build_groups_store_indexes_not_rows() -> None:
    groups = _groups(ROWS)
    assert not any(isinstance(item, dict) for group in groups for item in group)


# -- unit tests: visible rows and columns -------------------------------------


def test_group_rows_size_first_last() -> None:
    assert _group_rows(ROWS) == [
        {"Title": "A", "First": 123, "Last": 129, "Size": 3, GROUP_INDEX_KEY: 0},
        {"Title": "B", "First": 125, "Last": 125, "Size": 1, GROUP_INDEX_KEY: 1},
    ]


def test_group_rows_first_last_independent_of_order() -> None:
    rows = [{"ID": 9, "Title": "A"}, {"ID": 2, "Title": "A"}, {"ID": 5, "Title": "A"}]
    (row,) = _group_rows(rows)
    assert (row["First"], row["Last"]) == (2, 9)


def test_group_rows_cast_str_ids_to_int() -> None:
    rows = [{"ID": "10", "Title": "A"}, {"ID": "9", "Title": "A"}]
    (row,) = _group_rows(rows)
    # Compared as ints (9 < 10), not as strings ("10" < "9").
    assert (row["First"], row["Last"]) == (9, 10)


def test_group_rows_run_idkey_is_configurable() -> None:
    rows = [{"run_number": 7, "Title": "A"}, {"run_number": 3, "Title": "A"}]
    columns = (("First", min_id("run_number")), ("Last", max_id("run_number")))
    (row,) = _group_rows(rows, summary_columns=columns)
    assert (row["First"], row["Last"]) == (3, 7)


def test_group_rows_have_no_sequence_or_range() -> None:
    for row in _group_rows(ROWS):
        assert set(row) == {"Title", "First", "Last", "Size", GROUP_INDEX_KEY}
        assert not any(isinstance(value, str) and "-" in value for value in row.values())


def test_column_names_exclude_group_index() -> None:
    assert column_names("Title") == ["Title", "First", "Last", "Size"]
    assert GROUP_INDEX_KEY not in column_names("Title")


def test_column_names_follow_the_summary_columns() -> None:
    assert column_names("Title", (("Seq", len), ("Early", min_id()))) == ["Title", "Seq", "Early"]
    assert column_names("Title", ()) == ["Title"]


def test_group_rows_use_custom_columns_in_the_order_given() -> None:
    columns = (("Count", len), ("Sample", value_of_first("Title")), ("Last", max_id()))
    assert _group_rows(ROWS, summary_columns=columns) == [
        {"Title": "A", "Count": 3, "Sample": "A", "Last": 129, GROUP_INDEX_KEY: 0},
        {"Title": "B", "Count": 1, "Sample": "B", "Last": 125, GROUP_INDEX_KEY: 1},
    ]


def test_group_rows_without_summary_columns_hold_only_the_group_key() -> None:
    assert _group_rows(ROWS, summary_columns=()) == [
        {"Title": "A", GROUP_INDEX_KEY: 0},
        {"Title": "B", GROUP_INDEX_KEY: 1},
    ]


def test_group_rows_keep_the_type_of_a_result() -> None:
    (row,) = _group_rows([{"ID": 1, "Title": "A"}], summary_columns=(("Value", lambda _rows: 2.5),))
    assert row["Value"] == 2.5


def test_group_rows_keep_none_without_a_record(caplog) -> None:
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        (row,) = _group_rows([{"ID": 1, "Title": "A"}], summary_columns=(("Value", lambda _rows: None),))
    assert row["Value"] is None
    assert caplog.records == []


def test_group_rows_keep_nan_without_a_record(caplog) -> None:
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        (row,) = _group_rows([{"ID": 1, "Title": "A"}], summary_columns=(("Value", lambda _rows: float("nan")),))
    assert row["Value"] != row["Value"]
    assert caplog.records == []


def test_build_group_rows_takes_the_summary_columns_by_keyword() -> None:
    rows = [{"ID": 1, "Title": "A"}]
    groups, group_keys = build_groups(compute_group_keys(rows, by_pv("Title")))
    with pytest.raises(TypeError):
        build_group_rows(rows, groups, group_keys, "Title", "ID")  # type: ignore[misc]


def test_a_failed_cell_is_none_and_logs_one_record(caplog) -> None:
    columns = (("Bad", value_of_first("Missing")), ("Size", len))
    rows = [{"ID": 1, "Title": "A"}]
    groups, group_keys = build_groups(compute_group_keys(rows, by_pv("Title")))
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        group_rows = build_group_rows(rows, groups, group_keys, "Title", summary_columns=columns)
    assert group_rows == [{"Title": "A", "Bad": None, "Size": 1, GROUP_INDEX_KEY: 0}]
    assert [record.getMessage() for record in caplog.records] == [
        "Summary column 'Bad', group 'A': KeyError: 'Missing'"
    ]


@pytest.mark.parametrize("result", [(1, 2), [1, 2], {"a": 1}, b"ab", MappingProxyType({"a": 1}), object()])
def test_an_unshowable_result_is_none_and_logs_one_record(result, caplog) -> None:
    columns = (("Value", lambda _rows: result),)
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        (row,) = _group_rows([{"ID": 1, "Title": "A"}], summary_columns=columns)
    assert row["Value"] is None
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert "Summary column 'Value', group 'A'" in message
    assert "<lambda>" in message
    assert repr(result)[:40] in message
    assert "cannot be shown" in message


def test_an_unshowable_result_whose_repr_raises_is_none_and_names_its_type(caplog) -> None:
    class Unprintable:
        def __repr__(self):
            raise RuntimeError("no repr")

    columns = (("Value", lambda _rows: Unprintable()),)
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        (row,) = _group_rows([{"ID": 1, "Title": "A"}], summary_columns=columns)
    assert row["Value"] is None
    assert len(caplog.records) == 1
    assert "returned Unprintable, which cannot be shown" in caplog.records[0].getMessage()


def test_value_of_first_on_a_list_valued_key_is_none(caplog) -> None:
    rows = [{"ID": 1, "Title": "A", "Meta": [1, 2]}]
    columns = (("Meta", value_of_first("Meta")),)
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        (row,) = _group_rows(rows, summary_columns=columns)
    assert row["Meta"] is None
    assert len(caplog.records) == 1


# -- unit tests: run view -----------------------------------------------------


def _runview_rows(rows, group_indexes, columns, column: str = "Title", run_idkey: str = "ID"):
    """Build the run view rows of ``group_indexes``, with ``rows`` grouped by the value of ``column``."""
    groups, group_keys = build_groups(compute_group_keys(rows, by_pv(column)))
    return build_runview_rows(rows, groups, group_keys, group_indexes, columns, column, run_idkey)


def test_runview_columns_default_to_every_key_with_the_group_column_first() -> None:
    assert resolve_runview_columns(ROWS, None, "Run", "ID") == ("Run", "Title")
    assert resolve_runview_columns(ROWS, None, "Title", "ID") == ("Title", "Run")


def test_runview_columns_drop_the_run_idkey_and_move_the_group_column_first() -> None:
    assert resolve_runview_columns(ROWS, ["Run", "ID", "Title"], "Title", "ID") == ("Title", "Run")
    assert resolve_runview_columns(ROWS, ["Run"], "Title", "ID") == ("Title", "Run")


def test_runview_columns_of_a_group_column_equal_to_the_run_idkey_have_no_entry_for_it() -> None:
    assert resolve_runview_columns(ROWS, None, "ID", "ID") == ("Title", "Run")


def test_runview_columns_may_be_empty_and_rows_may_be_empty() -> None:
    assert resolve_runview_columns(ROWS, [], "Title", "ID") == ("Title",)
    assert resolve_runview_columns([], None, "Title", "ID") == ("Title",)
    assert resolve_runview_columns([], ["Run"], "Title", "ID") == ("Title", "Run")


def test_runview_columns_keep_group_index_and_a_missing_key() -> None:
    assert resolve_runview_columns(ROWS, ["_group_index", "Absent", "Run"], "Title", "ID") == (
        "Title",
        "_group_index",
        "Absent",
        "Run",
    )


@pytest.mark.parametrize("name", ["Run", "Bad"])
def test_a_repeated_runview_column_raises_before_anything_is_logged(name, caplog) -> None:
    rows = [{"ID": 1, "Title": "A", "Run": "r1", "Bad": [1]}]
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        with pytest.raises(ValueError, match="repeat"):
            resolve_runview_columns(rows, ["Bad", name, name], "Title", "ID")
    assert caplog.records == []


@pytest.mark.parametrize("value", [[1, 2], {"a": 1}, object()])
def test_a_runview_column_with_an_unshowable_value_is_left_out_and_logged_once(value, caplog) -> None:
    rows = [
        {"ID": 1, "Title": "A", "Bad": 1},
        {"ID": 2, "Title": "A", "Bad": value},
        {"ID": 3, "Title": "A", "Bad": value},
    ]
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        columns = resolve_runview_columns(rows, ["Bad", "Title"], "Title", "ID")
    assert columns == ("Title",)
    assert [record.getMessage() for record in caplog.records] == [
        f"Run view column 'Bad': run 2 holds a value of type {type(value).__name__} that cannot be shown; "
        "the column is left out."
    ]


def test_runview_column_names_start_with_the_run_idkey() -> None:
    assert runview_column_names(("Title", "Run"), "ID") == ["ID", "Title", "Run"]


def test_runview_rows_show_the_run_id_as_int_and_the_group_key_of_each_run() -> None:
    rows = _runview_rows(ROWS, [0, 1], ("Title", "Run"))
    assert rows == [
        {"ID": 124, "Title": "A", "Run": "r124"},
        {"ID": 129, "Title": "A", "Run": "r129"},
        {"ID": 123, "Title": "A", "Run": "r123"},
        {"ID": 125, "Title": "B", "Run": "r125"},
    ]


def test_runview_rows_follow_the_order_of_the_selected_groups() -> None:
    assert [row["ID"] for row in _runview_rows(ROWS, [1, 0], ("Title",))] == [125, 124, 129, 123]


def test_runview_rows_hold_a_none_key_and_replace_a_key_named_as_the_group_column() -> None:
    rows = [{"ID": 1, "Title": "A", "Run": "x"}, {"ID": 2, "Title": None, "Run": "y"}]
    groups, group_keys = build_groups(compute_group_keys(rows, by_pv("Title")))
    result = build_runview_rows(rows, groups, group_keys, [0, 1], ("Run",), "Group", "ID")
    assert result == [{"ID": 1, "Group": "A", "Run": "x"}, {"ID": 2, "Group": None, "Run": "y"}]
    # A key of the row that has the name of the group column is replaced in the new dictionary only.
    result = build_runview_rows(rows, groups, ("G1", "G2"), [0, 1], ("Title",), "Title", "ID")
    assert [row["Title"] for row in result] == ["G1", "G2"]
    assert rows[0]["Title"] == "A"


def test_runview_rows_do_not_modify_the_caller_rows_and_hold_only_the_requested_columns() -> None:
    before = copy.deepcopy(ROWS)
    rows = _runview_rows(ROWS, [0], ("Title",))
    assert ROWS == before
    assert all(set(row) == {"ID", "Title"} for row in rows)


def test_runview_rows_show_the_run_id_once_when_the_group_column_is_the_run_idkey() -> None:
    groups, group_keys = build_groups(compute_group_keys(ROWS, by_pv("ID")))
    result = build_runview_rows(ROWS, groups, group_keys, [0], ("Run",), "ID", "ID")
    assert result == [{"ID": 124, "Run": "r124"}]


# -- unit tests: validation ---------------------------------------------------


def test_validate_rejects_empty_rows() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        validate_rows([])


def test_validate_accepts_empty_rows_when_allowed() -> None:
    validate_rows([], allow_empty=True)


@pytest.mark.parametrize("group_column", ["First", "Last", "Size", GROUP_INDEX_KEY])
def test_validate_rejects_reserved_group_column(group_column: str) -> None:
    with pytest.raises(ValueError, match="is reserved"):
        validate_group_column(group_column)


def test_by_pv_on_a_missing_key_names_the_row() -> None:
    with pytest.raises(ValueError, match=r"rows\[0\].*'Title'"):
        compute_group_keys([{"ID": 1}], by_pv("Title"))


def test_compute_group_keys_wraps_a_failure_and_names_the_row() -> None:
    def fail_on_second_row(row):
        if row["ID"] == 2:
            raise RuntimeError("boom")
        return "A"

    with pytest.raises(ValueError, match=r"rows\[1\].*boom") as excinfo:
        compute_group_keys([{"ID": 1}, {"ID": 2}], fail_on_second_row)
    assert isinstance(excinfo.value.__cause__, RuntimeError)


@pytest.mark.parametrize("result", [1, 2.5, True, "x", None, ""])
def test_compute_group_keys_keeps_the_type_of_the_results(result) -> None:
    keys = compute_group_keys([{"ID": 1}], lambda _row: result)
    assert keys == (result,)
    assert type(keys[0]) is type(result)


def test_compute_group_keys_gives_none_to_a_non_text_iterable_and_logs_it(caplog) -> None:
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        keys = compute_group_keys([{"ID": 1}], lambda _row: {"a": 1})
    assert keys == (None,)
    assert len(caplog.records) == 1


def test_compute_group_keys_of_no_rows_does_not_need_a_function() -> None:
    assert compute_group_keys([], None) == ()


@pytest.mark.parametrize("values", [(1, "1"), (None, "")])
def test_values_with_the_same_string_form_are_separate_groups(values) -> None:
    rows = [{"ID": 1, "v": values[0]}, {"ID": 2, "v": values[1]}]
    groups, keys = build_groups(compute_group_keys(rows, lambda row: row["v"]))
    assert groups == ((0,), (1,))
    assert keys == values


class _FloatSubclass(float):
    pass


def test_none_and_nan_keys_form_one_group_without_a_record(caplog) -> None:
    nan = float("nan")
    values = ["A", None, "B", nan, float("nan"), _FloatSubclass("nan"), "A"]
    rows = [{"ID": index, "v": value} for index, value in enumerate(values)]
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        groups, keys = build_groups(compute_group_keys(rows, lambda row: row["v"]))
    assert keys == ("A", None, "B")
    assert groups == ((0, 6), (1, 3, 4, 5), (2,))
    assert caplog.records == []


def test_an_infinite_key_is_not_a_missing_value() -> None:
    rows = [{"ID": 1, "v": float("inf")}, {"ID": 2, "v": None}, {"ID": 3, "v": float("inf")}]
    groups, keys = build_groups(compute_group_keys(rows, lambda row: row["v"]))
    assert groups == ((0, 2), (1,))
    assert keys == (float("inf"), None)


def test_validate_group_column_rejects_only_the_given_labels() -> None:
    validate_group_column("Size", labels=("Count",))
    with pytest.raises(ValueError, match="is reserved"):
        validate_group_column("Count", labels=("Count",))


def test_validate_summary_columns_returns_the_pairs_in_order() -> None:
    columns = [("B", len), ("A", min_id())]
    assert validate_summary_columns(columns, "Title") == (("B", len), ("A", columns[1][1]))
    assert validate_summary_columns(DEFAULT_SUMMARY_COLUMNS, "Title") == DEFAULT_SUMMARY_COLUMNS
    assert validate_summary_columns((), "Title") == ()


@pytest.mark.parametrize("summary_columns", [None, "First", 3, {("A", len)}, [("A",)], [("A", len, 1)], ["AB"]])
def test_validate_summary_columns_rejects_a_malformed_value(summary_columns) -> None:
    with pytest.raises(ValueError, match="summary_columns|summary column"):
        validate_summary_columns(summary_columns, "Title")


@pytest.mark.parametrize(
    ("columns", "match"),
    [
        ([("", len)], "non-empty string"),
        ([(3, len)], "non-empty string"),
        ([("A", len), ("A", len)], "repeated"),
        ([("Title", len)], "reserved"),
        ([(GROUP_INDEX_KEY, len)], "reserved"),
        ([("A", "len")], "must be callable"),
    ],
)
def test_validate_summary_columns_rejects_a_bad_label_or_function(columns, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        validate_summary_columns(columns, "Title")


def test_validate_summary_columns_rejects_a_function_with_another_run_idkey() -> None:
    with pytest.raises(ValueError, match="'ID'.*run_idkey='Run'"):
        validate_summary_columns(DEFAULT_SUMMARY_COLUMNS, "Title", "Run")
    assert validate_summary_columns((("First", min_id("Run")), ("Size", len)), "Title", "Run")


@pytest.mark.parametrize("group_column", ["", 3, None])
def test_validate_rejects_invalid_group_column(group_column) -> None:
    with pytest.raises(ValueError, match="non-empty string"):
        validate_group_column(group_column)


@pytest.mark.parametrize("grouping_function", [None, "Title", 3])
def test_validate_rejects_a_grouping_function_that_is_not_callable(grouping_function) -> None:
    with pytest.raises(ValueError, match="must be callable"):
        validate_grouping_function(grouping_function)


@pytest.mark.parametrize("value", [None, 1.0, "12a", "", True, [1]])
def test_validate_rejects_bad_run_id(value) -> None:
    with pytest.raises(ValueError, match="run ID"):
        validate_rows([{"ID": value, "Title": "A"}])


def test_validate_rejects_missing_run_id() -> None:
    with pytest.raises(ValueError, match="missing the run_idkey"):
        validate_rows([{"Title": "A"}])


def test_run_id_defaults_and_casts() -> None:
    assert run_id({"ID": 5}, "ID") == 5
    assert run_id({"ID": " 42 "}, "ID") == 42


# -- widget tests: live element via the user simulation -----------------------


def _widget(user: User) -> RunGroupFrozenTable:
    return next(iter(user.find(RunGroupFrozenTable).elements))


def _table(user: User) -> RunTable:
    return _widget(user)._table


def _stub_selection(monkeypatch, widget: RunGroupFrozenTable, selected: list) -> None:
    async def fake_get_selected_rows():
        return selected

    monkeypatch.setattr(widget._table, "get_selected_rows", fake_get_selected_rows)


async def test_renders_one_row_per_group(user: User) -> None:
    await user.open("/rungroupfrozentable")
    await user.should_see(kind=RunGroupFrozenTable)
    assert _table(user).options["rowData"] == [
        {"Title": "A", "First": 123, "Last": 129, "Size": 3, GROUP_INDEX_KEY: 0},
        {"Title": "B", "First": 125, "Last": 125, "Size": 1, GROUP_INDEX_KEY: 1},
    ]


async def test_contains_but_is_not_a_runtable(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert not isinstance(widget, RunTable)
    assert isinstance(widget._table, RunTable)
    assert isinstance(widget._group_view, TitledRunTable)
    assert widget._group_view.table is widget._table
    assert widget._group_view.parent_slot.parent is widget._splitter
    assert widget._splitter.parent_slot.parent is widget


async def test_run_view_is_a_runtable_to_the_right_of_the_group_table(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert widget._splitter.value == 40
    assert tuple(widget._splitter.props["limits"]) == (15, 85)
    assert widget._group_view.parent_slot.name == "before"
    assert isinstance(widget._runview, RunTable)
    assert widget._run_view.table is widget._runview
    assert widget._run_view.parent_slot.name == "after"
    assert [column["field"] for column in widget._runview.options["columnDefs"]] == ["ID", "Title"]
    assert widget._runview.options["rowData"] == []


async def test_does_not_expose_data_changing_methods(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    for name in (
        "set_rows",
        "options",
        "load_client_data",
        "run_grid_method",
        "run_row_method",
        "get_selected_rows",
    ):
        assert not hasattr(widget, name), name


async def test_clear_selection_deselects_all_groups(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert hasattr(widget, "clear_selection")

    calls = []

    async def fake_run_grid_method(name: str):
        calls.append(name)

    monkeypatch.setattr(widget._table, "run_grid_method", fake_run_grid_method)
    assert await widget.clear_selection() is None
    assert calls == ["deselectAll"]


@pytest.mark.parametrize("name", ["rows", "groups", "group_keys", "grouping_function", "group_column", "run_idkey"])
async def test_properties_are_read_only(user: User, name: str) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    with pytest.raises(AttributeError):
        setattr(widget, name, None)


async def test_properties_values(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert widget.groups == ((0, 1, 3), (2,))
    assert widget.group_keys == ("A", "B")
    assert widget.grouping_function.__qualname__ == "by_pv('Title')"
    assert widget.group_column == "Title"
    assert widget.run_idkey == "ID"
    assert [row["ID"] for row in widget.rows] == [124, 129, "125", 123]


async def test_locks_group_column_and_keeps_runtable_options(user: User) -> None:
    await user.open("/rungroupfrozentable")
    opts = _table(user).options
    assert [column["field"] for column in opts["columnDefs"]] == ["Title", "First", "Last", "Size"]
    assert opts["columnDefs"][0]["lockPosition"] == "left"
    assert opts["columnDefs"][0]["suppressMovable"] is True
    assert opts["defaultColDef"]["editable"] is False
    assert opts["defaultColDef"]["sortable"] is True
    assert opts["suppressRowDrag"] is True
    assert opts["rowSelection"]["mode"] == "multiRow"
    assert opts["rowSelection"]["enableClickSelection"] is True
    # The group column opens sorted by decreasing key; the integer summary columns sort by number.
    assert opts["columnDefs"][0]["sort"] == "desc"
    assert opts["columnDefs"][0][":comparator"] == TEXT_COMPARATOR
    assert opts["columnDefs"][3][":comparator"] == NUMBER_COMPARATOR


@pytest.mark.usefixtures("logged_errors")
async def test_rows_are_the_callers_dicts(user: User) -> None:
    await user.open("/rungroupfrozentable")
    rows = [{"ID": 1, "Title": "A", "tags": ["x"], "meta": {"k": 1}}, {"ID": 2, "Title": "B"}]
    original = copy.deepcopy(rows)
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
    assert isinstance(widget.rows, tuple)
    assert all(stored is row for stored, row in zip(widget.rows, rows))
    # The widget does not modify the dictionaries, nor add its hidden field to them.
    assert rows == original
    assert all(GROUP_INDEX_KEY not in row for row in widget.rows)


async def test_changes_to_the_callers_list_have_no_effect(user: User) -> None:
    await user.open("/rungroupfrozentable")
    rows = [{"ID": 1, "Title": "A"}, {"ID": 2, "Title": "B"}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
    first, second = rows
    row_data = copy.deepcopy(widget._table.options["rowData"])

    rows.append({"ID": 3, "Title": "C"})
    rows.reverse()
    assert len(widget.rows) == 2
    assert widget.rows[0] is first and widget.rows[1] is second
    rows.clear()

    assert len(widget.rows) == 2
    assert widget.rows[0] is first and widget.rows[1] is second
    assert widget.groups == ((0,), (1,))
    assert widget.group_keys == ("A", "B")
    assert widget._table.options["rowData"] == row_data


async def test_an_added_key_is_visible_through_every_accessor(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    rows = [{"ID": 1, "Title": "A"}, {"ID": 2, "Title": "A"}, {"ID": 3, "Title": "B"}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
    row_data = copy.deepcopy(widget._table.options["rowData"])
    _stub_selection(monkeypatch, widget, [{"Title": "A", GROUP_INDEX_KEY: 0}])

    rows[1]["Extra"] = 42

    assert widget.rows[1]["Extra"] == 42
    assert widget.rows_for_group(0)[1]["Extra"] == 42
    assert (await widget.selected_source_rows())[1]["Extra"] == 42
    assert widget.groups == ((0, 1), (2,))
    assert widget._table.options["rowData"] == row_data


@pytest.mark.usefixtures("logged_errors")
async def test_nested_values_are_shared_and_cells_are_not_recomputed(user: User) -> None:
    await user.open("/rungroupfrozentable")
    rows = [{"ID": 1, "Title": "A", "tags": ["x"]}, {"ID": 2, "Title": "B", "tags": []}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
    row_data = copy.deepcopy(widget._table.options["rowData"])

    rows[0]["tags"].append("y")
    rows[0]["Title"] = "B"

    assert widget.rows[0]["tags"] == ["x", "y"]
    assert widget.rows[0]["Title"] == "B"
    # The keys, the groups, and the cells are computed once, so they keep their construction values.
    assert widget.group_keys == ("A", "B")
    assert widget.groups == ((0,), (1,))
    assert widget._table.options["rowData"] == row_data


async def test_functions_receive_the_callers_dicts(user: User) -> None:
    await user.open("/rungroupfrozentable")
    rows = [{"ID": 1, "Title": "A"}, {"ID": 2, "Title": "A"}]
    grouped, summarized = [], []

    def group_by_title(row):
        grouped.append(row)
        return row["Title"]

    def summarize(members):
        summarized.extend(members)
        return len(members)

    with user:
        RunGroupFrozenTable(
            rows=rows, grouping_function=group_by_title, group_column="Title", summary_columns=(("Count", summarize),)
        )
    # Both rows form one group, so the summary function receives them together, in order.
    assert [id(row) for row in grouped] == [id(row) for row in rows]
    assert [id(row) for row in summarized] == [id(row) for row in rows]


async def test_constructor_validates(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    await user.should_see("error: rows must not be empty.")
    with user, pytest.raises(ValueError, match=r"grouping_function failed for rows\[0\]"):
        RunGroupFrozenTable(rows=[{"ID": 1}], grouping_function=by_pv("Title"), group_column="Title")


async def test_grouping_function_is_called_once_per_row(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    calls: list = []

    def counting(row):
        calls.append(row["ID"])
        return row["Title"]

    with user:
        widget = RunGroupFrozenTable(rows=ROWS, grouping_function=counting, group_column="Title")
    # The grid is already built, and the keys were computed once and reused.
    assert widget._table.options["rowData"][0]["Title"] == "A"
    assert calls == [124, 129, "125", 123]


async def test_constructor_rejects_a_grouping_function_that_is_not_callable(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user, pytest.raises(ValueError, match="must be callable"):
        RunGroupFrozenTable(rows=ROWS, grouping_function="Title", group_column="Title")


async def test_constructor_rejects_a_reserved_group_column(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user, pytest.raises(ValueError, match="is reserved"):
        RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("Title"), group_column="Size")


async def test_first_column_shows_the_group_keys(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert [row["Title"] for row in _table(user).options["rowData"]] == list(widget.group_keys)


async def test_first_column_shows_the_key_not_the_raw_value(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"ID": 1, "v": 1}, {"ID": 2, "v": "1"}, {"ID": 3, "v": None}, {"ID": 4, "v": ""}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("v"), group_column="Value")
    assert widget.group_keys == (1, "1", None, "")
    assert [row["Value"] for row in widget._table.options["rowData"]] == [1, "1", None, ""]


async def test_group_column_may_contain_dots(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"ID": 1, "motor.readX": 2.5}, {"ID": 2, "motor.readX": 2.5}, {"ID": 3, "motor.readX": 7}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("motor.readX"), group_column="motor.readX")
    options = widget._table.options
    assert options["suppressFieldDotNotation"] is True
    assert [column["field"] for column in options["columnDefs"]][0] == "motor.readX"
    assert [row["motor.readX"] for row in options["rowData"]] == [2.5, 7]


async def test_selected_group_indexes(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    _stub_selection(monkeypatch, widget, [{"Title": "B", GROUP_INDEX_KEY: 1}, {"Title": "A", GROUP_INDEX_KEY: 0}])
    assert await widget.selected_group_indexes() == (0, 1)


async def test_selected_group_indexes_empty(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    _stub_selection(monkeypatch, widget, [])
    assert await widget.selected_group_indexes() == ()
    assert await widget.selected_groups() == ()
    assert await widget.selected_source_rows() == ()


async def test_selected_groups(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    _stub_selection(monkeypatch, widget, [{GROUP_INDEX_KEY: 0}])
    assert await widget.selected_groups() == ((0, 1, 3),)


async def test_selected_source_rows(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    _stub_selection(monkeypatch, widget, [{GROUP_INDEX_KEY: 1}, {GROUP_INDEX_KEY: 0}])
    selected = await widget.selected_source_rows()
    # Ordered by group, then by index within the group.
    assert [row["ID"] for row in selected] == [124, 129, 123, "125"]
    assert all(row is widget.rows[index] for row, index in zip(selected, (0, 1, 3, 2), strict=True))


async def test_rows_for_group(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert [row["ID"] for row in widget.rows_for_group(0)] == [124, 129, 123]
    assert [row["ID"] for row in widget.rows_for_group(1)] == ["125"]
    for index in (-1, 2):
        with pytest.raises(IndexError):
            widget.rows_for_group(index)


async def test_on_selection_change_delegates(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    captured: dict[str, object] = {}

    def fake_on_selection_change(callback):
        captured["callback"] = callback
        return widget._table

    monkeypatch.setattr(widget._table, "on_selection_change", fake_on_selection_change)

    def handler() -> None:
        pass

    assert widget.on_selection_change(handler) is widget
    assert captured["callback"] is handler


async def test_empty_has_headers_and_no_rows(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(group_column="Title")
    assert widget.rows == ()
    assert widget.groups == ()
    assert widget.group_column == "Title"
    assert widget.run_idkey == "ID"
    options = widget._table.options
    assert [column["field"] for column in options["columnDefs"]] == ["Title", "First", "Last", "Size"]
    assert options["rowData"] == []


async def test_empty_has_no_grouping_function_and_no_group_keys(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(group_column="Title")
    assert widget.grouping_function is None
    assert widget.run_idkey == "ID"
    assert widget.group_keys == ()


async def test_empty_selection_accessors_return_nothing(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(group_column="Title")
    _stub_selection(monkeypatch, widget, [])
    assert await widget.selected_group_indexes() == ()
    assert await widget.selected_groups() == ()
    assert await widget.selected_source_rows() == ()


async def test_empty_rows_for_group_reports_no_groups(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(group_column="Title")
    with pytest.raises(IndexError, match="the table has no groups"):
        widget.rows_for_group(0)


async def test_empty_rejects_reserved_group_column(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user, pytest.raises(ValueError, match="is reserved"):
        RunGroupFrozenTable.empty(group_column="Size")


# -- widget tests: summary columns -------------------------------------------


async def _make(user: User, **kwargs) -> RunGroupFrozenTable:
    """Create a widget over ``ROWS`` grouped by ``Title``, with the keyword arguments given."""
    await user.open("/rungroupfrozentable-empty")
    with user:
        return RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", **kwargs)


def _fields(widget: RunGroupFrozenTable) -> list:
    return [column["field"] for column in widget._table.options["columnDefs"]]


async def test_default_summary_columns_are_exposed(user: User) -> None:
    widget = await _make(user)
    assert widget.summary_columns == DEFAULT_SUMMARY_COLUMNS
    assert _fields(widget) == ["Title", "First", "Last", "Size"]


async def test_custom_columns_appear_in_the_order_given(user: User) -> None:
    columns = (("Count", len), ("Run", value_of_first("Run")), ("Last", max_id()))
    widget = await _make(user, summary_columns=columns)
    assert _fields(widget) == ["Title", "Count", "Run", "Last"]
    assert widget._table.options["rowData"][0] == {
        "Title": "A",
        "Count": 3,
        "Run": "r123",
        "Last": 129,
        GROUP_INDEX_KEY: 0,
    }
    assert widget.summary_columns == columns


async def test_custom_columns_appear_in_the_empty_table(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(group_column="Title", summary_columns=(("Count", len), ("Early", min_id())))
    assert _fields(widget) == ["Title", "Count", "Early"]
    assert widget._table.options["rowData"] == []


async def test_empty_table_can_have_only_the_group_column(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(group_column="Title", summary_columns=())
    assert _fields(widget) == ["Title"]


async def test_no_summary_columns_gives_a_one_column_table(user: User, monkeypatch) -> None:
    widget = await _make(user, summary_columns=())
    assert _fields(widget) == ["Title"]
    assert [row["Title"] for row in widget._table.options["rowData"]] == ["A", "B"]
    _stub_selection(monkeypatch, widget, [{"Title": "B", GROUP_INDEX_KEY: 1}])
    assert await widget.selected_group_indexes() == (1,)
    assert await widget.selected_groups() == ((2,),)
    assert [row["Run"] for row in await widget.selected_source_rows()] == ["r125"]
    assert [row["Run"] for row in widget.rows_for_group(0)] == ["r124", "r129", "r123"]


async def test_group_column_may_be_a_default_label_that_is_not_a_summary_label(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=ROWS, grouping_function=by_pv("Title"), group_column="Size", summary_columns=(("Count", len),)
        )
    assert _fields(widget) == ["Size", "Count"]
    assert widget._table.options["rowData"][0]["Size"] == "A"


@pytest.mark.parametrize(
    ("summary_columns", "match"),
    [
        (None, "summary_columns"),
        ((("A", len), ("A", len)), "repeated"),
        ((("Title", len),), "reserved"),
        ((("_group_index", len),), "reserved"),
        ((("", len),), "non-empty string"),
        ((("A", 3),), "must be callable"),
        (DEFAULT_SUMMARY_COLUMNS, "run_idkey='Run'"),
    ],
)
async def test_constructor_rejects_bad_summary_columns(user: User, summary_columns, match: str) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"Run": 1, "Title": "A"}]
    with user, pytest.raises(ValueError, match=match):
        RunGroupFrozenTable(
            rows=rows,
            grouping_function=by_pv("Title"),
            group_column="Title",
            run_idkey="Run",
            summary_columns=summary_columns,
        )


@pytest.mark.parametrize(
    ("summary_columns", "match"),
    [(None, "summary_columns"), ((("A", len), ("A", len)), "repeated"), ((("Title", len),), "reserved")],
)
async def test_empty_rejects_bad_summary_columns(user: User, summary_columns, match: str) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user, pytest.raises(ValueError, match=match):
        RunGroupFrozenTable.empty(group_column="Title", summary_columns=summary_columns)


async def test_custom_run_idkey_works_with_columns_built_for_it(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"Run": 7, "Title": "A"}, {"Run": 3, "Title": "A"}]
    with user:
        widget = RunGroupFrozenTable(
            rows=rows,
            grouping_function=by_pv("Title"),
            group_column="Title",
            run_idkey="Run",
            summary_columns=(("First", min_id("Run")), ("Last", max_id("Run")), ("Size", len)),
        )
    assert widget._table.options["rowData"][0]["First"] == 3


async def test_a_failing_function_leaves_empty_cells_and_logs_each_cell(user: User, logged_errors) -> None:
    columns = (("Bad", value_of_first("Missing")), ("Size", len))
    widget = await _make(user, summary_columns=columns)
    grid = widget._table.options["rowData"]
    assert [(row["Bad"], row["Size"]) for row in grid] == [(None, 3), (None, 1)]
    assert [record.getMessage() for record in logged_errors.records] == [
        "Summary column 'Bad', group 'A': KeyError: 'Missing'",
        "Summary column 'Bad', group 'B': KeyError: 'Missing'",
    ]


async def test_summary_columns_are_read_only_and_the_error_channels_are_gone(user: User) -> None:
    widget = await _make(user)
    with pytest.raises(AttributeError):
        widget.summary_columns = ()  # type: ignore[misc]
    assert not hasattr(widget, "errors")
    for column_def in widget._table.options["columnDefs"]:
        assert "cellClassRules" not in column_def
    assert all("_errors" not in row for row in widget._table.options["rowData"])


async def test_the_errors_name_is_not_reserved(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        as_column = RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("Title"), group_column="_errors")
        as_label = RunGroupFrozenTable(
            rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", summary_columns=(("_errors", len),)
        )
    assert as_column.group_column == "_errors"
    assert [column["field"] for column in as_label._table.options["columnDefs"]] == ["Title", "_errors"]


async def test_empty_accepts_a_custom_run_idkey(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable.empty(
            group_column="Title", run_idkey="Run", summary_columns=(("First", min_id("Run")),)
        )
    assert widget.run_idkey == "Run"
    assert _fields(widget) == ["Title", "First"]


async def test_empty_rejects_columns_built_for_another_run_idkey(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user, pytest.raises(ValueError, match="'ID'.*run_idkey='Run'"):
        RunGroupFrozenTable.empty(group_column="Title", run_idkey="Run")


def test_group_rows_survive_an_exception_whose_text_cannot_be_computed(caplog) -> None:
    class UnprintableError(Exception):
        def __str__(self) -> str:
            raise RuntimeError("no text")

    def fail(_rows):
        raise UnprintableError()

    with caplog.at_level("ERROR", logger="PYONCATNG"):
        (row,) = _group_rows([{"ID": 1, "Title": "A"}], summary_columns=(("Bad", fail), ("Size", len)))
    assert (row["Bad"], row["Size"]) == (None, 1)
    assert [record.getMessage() for record in caplog.records] == ["Summary column 'Bad', group 'A': UnprintableError"]


def _records_of_the_grouping_function(caplog) -> list:
    """Return the log records that are not about a column of the run view (it also leaves out unshowable columns)."""
    return [record for record in caplog.records if not record.getMessage().startswith("Run view column")]


async def test_a_function_that_returns_a_list_sends_the_run_to_the_none_group(user: User, logged_errors) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"ID": 1, "v": "a"}, {"ID": 2, "v": [1, 2]}, {"ID": 3, "v": "a"}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=lambda row: row["v"], group_column="Value")
    assert widget.group_keys == ("a", None)
    assert widget.groups == ((0, 2), (1,))
    assert len(_records_of_the_grouping_function(logged_errors)) == 1


async def test_by_pv_on_a_tuple_value_logs_one_record(user: User, logged_errors) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"ID": 1, "v": (1, 2)}, {"ID": 2, "v": "a"}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("v"), group_column="Value")
    assert widget.group_keys == (None, "a")
    (record,) = _records_of_the_grouping_function(logged_errors)
    assert "by_pv('v')" in record.getMessage()


# -- widget tests: run view content -------------------------------------------


async def _select(monkeypatch, widget: RunGroupFrozenTable, group_indexes: list) -> None:
    """Simulate the user selecting groups: the group grid holds them and the widget reacts."""
    _stub_selection(monkeypatch, widget, [{GROUP_INDEX_KEY: index} for index in group_indexes])
    await widget._on_group_selection()


def _runview_ids(widget: RunGroupFrozenTable) -> list:
    return [row["ID"] for row in widget._runview.options["rowData"]]


async def test_run_view_is_empty_without_a_selection(user: User) -> None:
    await user.open("/rungroupfrozentable")
    assert _widget(user)._runview.options["rowData"] == []


async def test_run_view_shows_the_runs_of_one_group(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0])
    assert _runview_ids(widget) == [124, 129, 123]
    await _select(monkeypatch, widget, [1])
    assert _runview_ids(widget) == [125]


async def test_run_view_shows_the_runs_of_two_groups(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0, 1])
    assert sorted(_runview_ids(widget)) == [123, 124, 125, 129]


async def test_deselecting_or_clearing_the_selection_empties_the_run_view(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0])
    await _select(monkeypatch, widget, [])
    assert widget._runview.options["rowData"] == []

    await _select(monkeypatch, widget, [0, 1])
    calls = []

    async def fake_run_grid_method(name: str):
        calls.append(name)

    monkeypatch.setattr(widget._table, "run_grid_method", fake_run_grid_method)
    await widget.clear_selection()
    assert calls == ["deselectAll"]
    assert widget._runview.options["rowData"] == []


async def test_run_view_shows_a_str_run_id_as_int_and_sorts_by_number(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0, 1])
    ids = _runview_ids(widget)
    assert 125 in ids and all(type(run_id) is int for run_id in ids)
    assert widget._runview.options["columnDefs"][0][":comparator"] == NUMBER_COMPARATOR
    assert widget._runview.options["columnDefs"][0]["sort"] == "desc"


async def test_each_run_shows_the_key_of_its_group(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [
        {"ID": 1, "Title": "kept?", "g": "a"},
        {"ID": 2, "Title": "kept?", "g": None},
        {"ID": 3, "g": "b"},
    ]
    original = copy.deepcopy(rows)
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("g"), group_column="Title")
    await _select(monkeypatch, widget, [0, 1, 2])
    shown = {row["ID"]: row["Title"] for row in widget._runview.options["rowData"]}
    assert shown == {1: "a", 2: None, 3: "b"}
    assert rows == original


async def test_a_selection_change_resets_the_sort_to_decreasing_run_id(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0])
    widget._runview.options["columnDefs"][0].pop("sort")
    await _select(monkeypatch, widget, [1])
    assert widget._runview.options["columnDefs"][0]["sort"] == "desc"


async def test_selection_accessors_ignore_the_run_view(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0])
    assert await widget.selected_group_indexes() == (0,)
    assert await widget.selected_groups() == ((0, 1, 3),)
    assert await widget.selected_source_rows() == (widget.rows[0], widget.rows[1], widget.rows[3])


async def test_the_group_grid_event_reaches_the_run_view(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    _stub_selection(monkeypatch, widget, [{GROUP_INDEX_KEY: 1}])
    user.find(RunTable).trigger("selectionChanged")
    for _ in range(50):
        if widget._runview.options["rowData"]:
            break
        await asyncio.sleep(0.02)
    assert _runview_ids(widget) == [125]
    assert not [
        listener for listener in widget._runview._event_listeners.values() if listener.type == "selectionChanged"
    ]


async def test_a_selection_change_logs_nothing(user: User, monkeypatch, logged_errors) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"ID": 1, "Title": "A", "Meta": "x"}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
    rows[0]["Meta"] = [1, 2]  # not allowed by the documentation, but a selection change must not log
    await _select(monkeypatch, widget, [0])
    assert logged_errors.records == []


# -- widget tests: show_runview -----------------------------------------------


def test_validate_show_runview_accepts_only_a_bool() -> None:
    assert validate_show_runview(True) is True
    assert validate_show_runview(False) is False
    for value in (1, 0, None, "yes"):
        with pytest.raises(ValueError):
            validate_show_runview(value)


async def test_show_runview_is_true_by_default(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert widget.show_runview is True
    assert widget._run_view.visible is True


async def test_constructor_and_empty_accept_show_runview_false(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", show_runview=False
        )
        empty = RunGroupFrozenTable.empty(group_column="Title", show_runview=False)
    for table in (widget, empty):
        assert table.show_runview is False
        assert table._run_view.visible is False


async def test_hiding_the_run_view_leaves_the_group_table_alone(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    widget.show_runview = False
    assert widget._run_view.visible is False
    # The group folder keeps its width and the separator can no longer be dragged.
    assert widget._splitter.value == 40
    assert tuple(widget._splitter.props["limits"]) == (15, 85)
    assert widget._splitter.props["separator-class"] == "hidden"
    assert widget._splitter.props["disable"] is True


async def test_hiding_the_run_view_keeps_the_dragged_position(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    widget._splitter.value = 55  # the browser sends the position that the user dragged to
    widget.show_runview = False
    widget.show_runview = True
    assert widget._splitter.value == 55
    assert tuple(widget._splitter.props["limits"]) == (15, 85)
    assert "separator-class" not in widget._splitter.props
    assert "disable" not in widget._splitter.props
    assert widget._run_view.visible is True


async def test_showing_the_run_view_gives_the_current_selection(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    widget.show_runview = False
    await _select(monkeypatch, widget, [1])
    widget.show_runview = True
    assert _runview_ids(widget) == [125]


@pytest.mark.parametrize("value", [1, None, "yes"])
async def test_show_runview_rejects_a_value_that_is_not_a_bool(user: User, value) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    with pytest.raises(ValueError):
        widget.show_runview = value
    assert widget.show_runview is True
    with user:
        with pytest.raises(ValueError):
            RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", show_runview=value)
        with pytest.raises(ValueError):
            RunGroupFrozenTable.empty(group_column="Title", show_runview=value)


# -- widget tests: runview_columns --------------------------------------------


def _runview_fields(widget: RunGroupFrozenTable) -> list:
    return [column["field"] for column in widget._runview.options["columnDefs"]]


async def test_run_view_shows_every_showable_key_by_default(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("Title"), group_column="Title")
    assert widget.runview_columns == ("Title", "Run")
    assert _runview_fields(widget) == ["ID", "Title", "Run"]


async def test_runview_columns_select_and_order_the_columns(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=ROWS, grouping_function=by_pv("Title"), group_column="Run", runview_columns=["Title", "ID", "Run"]
        )
    assert widget.runview_columns == ("Run", "Title")
    assert _runview_fields(widget) == ["ID", "Run", "Title"]


async def test_assigning_runview_columns_keeps_the_rows(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    group_defs = copy.deepcopy(widget._table.options["columnDefs"])
    await _select(monkeypatch, widget, [1])
    widget.runview_columns = ["Missing"]
    assert widget.runview_columns == ("Title", "Missing")
    assert widget._runview.options["rowData"] == [{"ID": 125, "Title": "B", "Missing": None}]
    widget.runview_columns = None
    assert widget.runview_columns == ("Title",)
    assert widget._runview.options["rowData"] == [{"ID": 125, "Title": "B"}]
    assert widget._table.options["columnDefs"] == group_defs


async def test_runview_columns_may_be_empty(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", runview_columns=[]
        )
    assert widget.runview_columns == ("Title",)
    assert _runview_fields(widget) == ["ID", "Title"]


async def test_a_column_with_an_unshowable_value_is_left_out_and_logged_once(
    user: User, monkeypatch, logged_errors
) -> None:
    await user.open("/rungroupfrozentable-empty")
    rows = [{"ID": 1, "Title": "A", "Bad": [1], "Good": "x"}, {"ID": 2, "Title": "A", "Bad": "y", "Good": "z"}]
    with user:
        widget = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
    assert widget.runview_columns == ("Title", "Good")
    assert [record.getMessage() for record in logged_errors.records] == [
        "Run view column 'Bad': run 1 holds a value of type list that cannot be shown; the column is left out."
    ]
    widget.runview_columns = ["Bad", "Good"]
    assert widget.runview_columns == ("Title", "Good")
    assert len(logged_errors.records) == 2
    await _select(monkeypatch, widget, [0])
    assert len(logged_errors.records) == 2


async def test_repeated_runview_columns_raise_and_change_nothing(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    await _select(monkeypatch, widget, [0])
    before = (widget.runview_columns, _runview_fields(widget), copy.deepcopy(widget._runview.options["rowData"]))
    with pytest.raises(ValueError):
        widget.runview_columns = ["Missing", "Missing"]
    assert (widget.runview_columns, _runview_fields(widget), widget._runview.options["rowData"]) == before


async def test_empty_accepts_runview_columns(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        with_columns = RunGroupFrozenTable.empty(group_column="Title", runview_columns=["Run"])
        default = RunGroupFrozenTable.empty(group_column="Title")
    assert _runview_fields(with_columns) == ["ID", "Title", "Run"]
    assert with_columns._runview.options["rowData"] == []
    assert _runview_fields(default) == ["ID", "Title"]


async def test_group_column_equal_to_run_idkey_is_shown_once(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("ID"), group_column="ID")
    assert widget.runview_columns == ("Title", "Run")
    assert _runview_fields(widget) == ["ID", "Title", "Run"]
    await _select(monkeypatch, widget, [0])
    assert widget._runview.options["rowData"] == [{"ID": 124, "Title": "A", "Run": "r124"}]


async def test_repeated_runview_columns_at_construction_leave_nothing_on_the_page(user: User) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        before = len(user.client.elements)
        with pytest.raises(ValueError, match="repeat"):
            RunGroupFrozenTable(
                rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", runview_columns=["Run", "Run"]
            )
        assert len(user.client.elements) == before


_UNSHOWABLE_ROWS = [{"ID": 1, "Title": "A", "Bad": [1], "Good": "x"}, {"ID": 2, "Title": "A", "Bad": "y", "Good": "z"}]


async def test_a_hidden_run_view_logs_nothing_until_it_is_shown(user: User, logged_errors) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=_UNSHOWABLE_ROWS, grouping_function=by_pv("Title"), group_column="Title", show_runview=False
        )
    assert widget.runview_columns == ("Title", "Good")
    assert logged_errors.records == []
    widget.show_runview = True
    assert len(logged_errors.records) == 1
    assert "Run view column 'Bad'" in logged_errors.records[0].getMessage()
    assert _runview_fields(widget) == ["ID", "Title", "Good"]
    widget.show_runview = False
    widget.show_runview = True
    assert len(logged_errors.records) == 1


async def test_runview_columns_assigned_while_hidden_are_logged_when_shown(user: User, logged_errors) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=_UNSHOWABLE_ROWS,
            grouping_function=by_pv("Title"),
            group_column="Title",
            show_runview=False,
            runview_columns=["Good"],
        )
    widget.runview_columns = ["Bad", "Good"]
    assert logged_errors.records == []
    assert widget.runview_columns == ("Title", "Good")
    widget.show_runview = True
    assert len(logged_errors.records) == 1


async def test_a_hidden_run_view_is_not_updated_by_the_selection_and_is_when_shown(user: User, monkeypatch) -> None:
    await user.open("/rungroupfrozentable-empty")
    with user:
        widget = RunGroupFrozenTable(
            rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", show_runview=False
        )
    await _select(monkeypatch, widget, [0])
    assert widget._runview.options["rowData"] == []
    widget.show_runview = True
    assert _runview_ids(widget) != []


# -- titles of the two folders --------------------------------------------------


def _build(user: User, **kwargs) -> RunGroupFrozenTable:
    """Build a widget in the client context of the current page."""
    with user:
        return RunGroupFrozenTable(rows=ROWS, grouping_function=by_pv("Title"), group_column="Title", **kwargs)


async def test_the_folders_have_the_default_titles(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert widget.group_title == widget._group_view.title == "Group View"
    assert widget.run_title == widget._run_view.title == "Run View"


async def test_the_constructor_and_empty_take_the_titles_trimmed(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _build(user, group_title="  Samples ", run_title="Runs")
    with user:
        empty = RunGroupFrozenTable.empty(group_column="Title", group_title=" G", run_title="")
    assert (widget.group_title, widget.run_title) == ("Samples", "Runs")
    assert (empty.group_title, empty.run_title) == ("G", "")
    with user:
        default_empty = RunGroupFrozenTable.empty(group_column="Title")
    assert (default_empty.group_title, default_empty.run_title) == ("Group View", "Run View")


@pytest.mark.parametrize("name", ["group_title", "run_title"])
@pytest.mark.parametrize("value", [3, None, b"x"])
async def test_a_title_that_is_not_a_string_raises_type_error(user: User, name: str, value) -> None:
    await user.open("/rungroupfrozentable")
    with pytest.raises(TypeError):
        _build(user, **{name: value})
    with user, pytest.raises(TypeError):
        RunGroupFrozenTable.empty(group_column="Title", **{name: value})


async def test_the_title_properties_are_read_only_and_follow_the_folders(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    for name in ("group_title", "run_title"):
        with pytest.raises(AttributeError):
            setattr(widget, name, "x")
    widget._group_view.title = "Edited group"
    widget._run_view.title = "Edited runs"
    assert widget.group_title == "Edited group"
    assert widget.run_title == "Edited runs"


async def test_hiding_the_run_view_hides_the_whole_run_folder_and_keeps_its_title(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    widget._run_view.title = "Edited runs"
    widget.show_runview = False
    assert widget._run_view.visible is False
    assert widget._group_view.visible is True
    # The folder is hidden, not the grid inside it.
    assert widget._runview.visible is True
    widget.show_runview = True
    assert widget._run_view.visible is True
    assert widget.run_title == "Edited runs"


async def test_the_folders_sit_in_the_panels_and_the_panels_leave_a_gap(user: User) -> None:
    await user.open("/rungroupfrozentable")
    widget = _widget(user)
    assert widget._group_view.parent_slot.name == "before"
    assert widget._run_view.parent_slot.name == "after"
    assert widget._group_view._style["height"] == widget._run_view._style["height"] == "100%"
    assert widget._splitter.props["before-class"] == "q-pr-xs"
    assert widget._splitter.props["after-class"] == "q-pl-xs"
