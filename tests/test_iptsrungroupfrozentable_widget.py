"""Tests for the IPTSRunGroupFrozenTable widget.

Two layers (mirroring ``test_iptstable_widget.py``):

* **Unit tests** on the construction validation, which need no UI context.
* **Widget tests** via NiceGUI's in-process ``user`` simulation. The test page
  builds the widget with a scriptable fake agent, which a test reaches through
  ``widget._agent`` before calling ``widget._on_load()``.
"""

import asyncio

import pytest
from nicegui import app, context
from nicegui.events import GenericEventArguments, handle_event
from nicegui.testing import User

from pyoncatng import DEFAULT_SUMMARY_COLUMNS, by_pv, max_id, min_id, value_of_first
from pyoncatng.widgets.iptsrungroupfrozentable import IPTSRunGroupFrozenTable, _validate_construction
from pyoncatng.widgets.iptstable import DEFAULT_PROCESSING_VARIABLES, IPTSTable
from pyoncatng.widgets.rungroupfrozentable import GROUP_INDEX_KEY, RunGroupFrozenTable
from pyoncatng.widgets.runtable import RunTable
from pyoncatng.widgets.sorting import TIMESTAMP_COMPARATOR, TIMESTAMP_FORMATTER

TITLE = ("Title", "datafiles.raw.metadata.entry.title")
START = ("Start Time", "datafiles.raw.metadata.entry.start_time")
BY_TITLE = by_pv("Title")
# A deliberately mistyped variable name.
MISTYPED_TITLE = "Titel"  # codespell:ignore

# Runs as ONCat returns them (newest first) with a flat, dot-path projection.
# Title "A" is repeated at indexes 0, 1, and 3, and is not adjacent.
RUNS = [
    {"id": 130, "datafiles.raw.metadata.entry.title": "A"},
    {"id": 128, "datafiles.raw.metadata.entry.title": "A"},
    {"id": 129, "datafiles.raw.metadata.entry.title": "B"},
    {"id": 127, "datafiles.raw.metadata.entry.title": "A"},
]

# Runs of a second IPTS, with other titles and run IDs.
RUNS_OTHER = [
    {"id": 140, "datafiles.raw.metadata.entry.title": "C"},
    {"id": 139, "datafiles.raw.metadata.entry.title": "C"},
    {"id": 138, "datafiles.raw.metadata.entry.title": "D"},
]


def test_valid_construction_returns_pairs() -> None:
    assert _validate_construction(
        [TITLE, [" Start Time ", " datafiles.raw.metadata.entry.start_time "]], BY_TITLE, "Title"
    ) == [
        TITLE,
        START,
    ]


def test_default_processing_variables_accept_title() -> None:
    assert _validate_construction(DEFAULT_PROCESSING_VARIABLES, BY_TITLE, "Title") == list(DEFAULT_PROCESSING_VARIABLES)


def test_group_column_need_not_be_a_label() -> None:
    assert _validate_construction([TITLE, START], BY_TITLE, "Sample") == [TITLE, START]


def test_group_column_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="'ID' is reserved"):
        _validate_construction([TITLE], BY_TITLE, "ID")


@pytest.mark.parametrize("group_column", ["First", "Last", "Size", GROUP_INDEX_KEY])
def test_reserved_group_column_is_rejected(group_column: str) -> None:
    with pytest.raises(ValueError, match="is reserved"):
        _validate_construction([TITLE, (group_column, "datafiles.raw.metadata.entry.other")], BY_TITLE, group_column)


def test_grouping_function_must_be_callable() -> None:
    with pytest.raises(ValueError, match="must be callable"):
        _validate_construction([TITLE], "Title", "Title")


def test_reserved_label_is_accepted_when_it_is_not_the_group_column() -> None:
    assert (
        _validate_construction([TITLE, ("Size", "datafiles.raw.metadata.entry.size")], BY_TITLE, "Title")[1][0]
        == "Size"
    )


def test_id_label_is_rejected() -> None:
    with pytest.raises(ValueError, match="'ID' is reserved"):
        _validate_construction([TITLE, ("ID", "datafiles.raw.metadata.entry.id")], BY_TITLE, "Title")


def test_duplicate_labels_are_rejected() -> None:
    with pytest.raises(ValueError, match="labels must be unique"):
        _validate_construction([TITLE, ("Title", "other.path")], BY_TITLE, "Title")


@pytest.mark.parametrize("value", [("Title",), ("Title", ""), ("Title", 1), "ab", None])
def test_malformed_pair_is_rejected(value) -> None:
    with pytest.raises(ValueError, match="must be a .label, path. pair"):
        _validate_construction([value], BY_TITLE, "Title")


# -- widget tests: live element via the user simulation -----------------------


def _widget(user: User) -> IPTSRunGroupFrozenTable:
    return next(iter(user.find(IPTSRunGroupFrozenTable).elements))


def _inner(user: User) -> RunGroupFrozenTable:
    return next(iter(user.find(RunGroupFrozenTable).elements))


async def test_renders_with_an_empty_table(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    await user.should_see(kind=IPTSRunGroupFrozenTable)
    await user.should_see("IPTS:")
    await user.should_see("Load")
    assert _inner(user).rows == ()
    assert _inner(user).groups == ()


async def test_load_groups_the_runs(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"

    await widget._on_load()

    kwargs = widget._agent.run_kwargs
    assert kwargs["experiment"] == "IPTS-24703"
    assert kwargs["facility"] == "SNS"
    assert kwargs["instrument"] == "USANS"
    assert kwargs["projection"] == IPTSTable.build_projection(widget._column_spec)
    assert kwargs["sort_direction"] == "DESCENDING"
    inner = _inner(user)
    assert inner.groups == ((0, 1, 3), (2,))
    assert [row["ID"] for row in inner.rows] == [130, 128, 129, 127]
    assert inner._table.options["rowData"] == [
        {"Title": "A", "First": 127, "Last": 130, "Size": 3, "_group_index": 0},
        {"Title": "B", "First": 129, "Last": 129, "Size": 1, "_group_index": 1},
    ]


async def test_load_button_triggers_fetch(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._ipts_input.value = "24703"  # run_result defaults to empty

    user.find("Load").click()

    await user.should_see("No runs found for IPTS-24703.")
    assert widget._agent.run_calls == 1


async def test_no_runs_shows_an_empty_table_and_a_message(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._ipts_input.value = "24703"

    await widget._on_load()

    assert _inner(user).groups == ()
    assert _inner(user)._table.options["rowData"] == []
    await user.should_see("No runs found for IPTS-24703.")


async def test_failed_load_shows_an_empty_table_and_a_message(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_error = RuntimeError("no session")
    widget._ipts_input.value = "24703"

    await widget._on_load()

    assert _inner(user).groups == ()
    await user.should_see("Could not load runs for IPTS-24703: no session")


async def test_failed_load_clears_the_previous_groups(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert _inner(user).groups == ((0, 1, 3), (2,))

    widget._agent.run_error = RuntimeError("no session")
    await widget._on_load()

    assert _inner(user).groups == ()
    assert _inner(user).rows == ()


async def test_empty_input_leaves_the_table_unchanged(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"
    await widget._on_load()
    before = _inner(user)
    calls = widget._agent.run_calls

    widget._ipts_input.value = "   "
    await widget._on_load()

    assert widget._agent.run_calls == calls
    assert _inner(user) is before
    await user.should_see("Please enter a valid IPTS number, such as '1234', 'IPTS-1234', or 'ipts-1234'.")


async def test_reload_replaces_the_inner_table(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"
    await widget._on_load()
    first = _inner(user)

    widget._agent.run_result = RUNS[:2]
    await widget._on_load()

    second = _inner(user)
    assert second is not first
    assert second.groups == ((0, 1),)
    assert list(widget._container.default_slot.children) == [second]


async def _load(widget: IPTSRunGroupFrozenTable, runs=RUNS) -> None:
    widget._agent.run_result = runs
    widget._ipts_input.value = "24703"
    await widget._on_load()


async def test_rows_are_the_inner_tables_dicts_until_the_next_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    await _load(widget)
    assert all(isinstance(row, dict) for row in widget.rows)

    widget.rows[0]["Extra"] = 1
    assert widget.rows[0]["Extra"] == 1
    assert widget.rows_for_group(0)[0]["Extra"] == 1

    await _load(widget)
    assert all("Extra" not in row for row in widget.rows)


async def test_callbacks_fire_after_a_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    calls: list = []

    def without_arguments() -> None:
        calls.append("no arguments")

    def with_event(event: GenericEventArguments) -> None:
        calls.append(event)

    assert widget.on_selection_change(without_arguments) is widget
    widget.on_selection_change(with_event)

    await _load(widget)

    assert calls[0] == "no arguments"
    assert isinstance(calls[1], GenericEventArguments)
    assert calls[1].sender is widget
    assert calls[1].args == {}
    assert len(calls) == 2


async def test_callbacks_are_registered_on_every_new_table(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    registered: list = []
    called: list = []

    def record(self, handler):
        registered.append((self, handler))
        return self

    monkeypatch.setattr(RunGroupFrozenTable, "on_selection_change", record)

    def first() -> None:
        called.append("first")

    def second() -> None:
        called.append("second")

    def forwarded() -> list:
        """Call every registered handler with an event of the inner grid; return the callbacks that ran."""
        called.clear()
        for table, handler in registered:
            handler(GenericEventArguments(sender=table._table, client=widget.client, args={}))
        return list(called)

    widget.on_selection_change(first).on_selection_change(second)
    assert [table for table, _ in registered] == [_inner(user)] * 2
    assert forwarded() == ["first", "second"]

    for _ in range(3):
        registered.clear()
        await _load(widget)
        assert [table for table, _ in registered] == [_inner(user)] * 2
        assert forwarded() == ["first", "second"]


async def test_empty_input_sends_no_event(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    calls: list = []
    widget.on_selection_change(lambda: calls.append("event"))
    await _load(widget)
    assert calls == ["event"]

    widget._ipts_input.value = "   "
    await widget._on_load()

    assert calls == ["event"]


@pytest.fixture(autouse=True)
def _answer_grid_selection(monkeypatch) -> None:
    """Answer ``get_selected_rows``: the inner table reads the selection on every ``selectionChanged``."""

    async def get_selected_rows(grid):
        return getattr(grid, "fake_selection", [])

    monkeypatch.setattr(RunTable, "get_selected_rows", get_selected_rows)


def _model_grid_selection(monkeypatch) -> list:
    """Model the browser, where each grid keeps its own selection.

    ``get_selected_rows`` returns the ``fake_selection`` attribute of the grid it
    is called on. Calls to ``run_grid_method`` are recorded and returned, so that
    a test can check that the widget never asks a grid to restore a selection.
    """
    grid_calls: list = []

    async def get_selected_rows(grid):
        return getattr(grid, "fake_selection", [])

    def run_grid_method(grid, name, *args, **kwargs):
        grid_calls.append((grid, name, args, kwargs))
        return asyncio.sleep(0)

    monkeypatch.setattr(RunTable, "get_selected_rows", get_selected_rows)
    monkeypatch.setattr(RunTable, "run_grid_method", run_grid_method)
    return grid_calls


def _select(user: User, group_indexes: list[int]) -> None:
    """Simulate the user selecting groups: the grid holds them and emits ``selectionChanged``."""
    grid = _inner(user)._table
    grid.fake_selection = [{GROUP_INDEX_KEY: index} for index in group_indexes]
    user.find(RunTable).trigger("selectionChanged")


async def _next(queue: asyncio.Queue):
    """Return the next item that an async callback put on ``queue``, which the event loop runs as a task."""
    async with asyncio.timeout(2):
        return await queue.get()


async def test_the_run_view_shows_the_start_times_in_local_time(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    _model_grid_selection(monkeypatch)
    seen: asyncio.Queue = asyncio.Queue()

    async def on_change(event: GenericEventArguments) -> None:
        await seen.put(event)

    widget.on_selection_change(on_change)
    runs = [{**run, START[1]: f"2026-01-15T1{index}:00:00-05:00"} for index, run in enumerate(RUNS)]
    await _load(widget, runs)
    await _next(seen)

    _select(user, [0])
    await _next(seen)

    start_time = next(
        definition for definition in _inner(user)._runview.options["columnDefs"] if definition["field"] == "Start Time"
    )
    assert start_time[":valueFormatter"] == TIMESTAMP_FORMATTER
    assert start_time[":comparator"] == TIMESTAMP_COMPARATOR


async def test_loading_another_ipts_clears_the_selection(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    grid_calls = _model_grid_selection(monkeypatch)
    seen: asyncio.Queue = asyncio.Queue()

    async def on_change(event: GenericEventArguments) -> None:
        await seen.put(
            {
                "sender": event.sender,
                "args": event.args,
                "indexes": await widget.selected_group_indexes(),
                "ids": [row["ID"] for row in await widget.selected_source_rows()],
            }
        )

    widget.on_selection_change(on_change)

    # IPTS 24703: the Load event arrives with an empty selection.
    await _load(widget)
    assert (await _next(seen))["indexes"] == ()

    # The user selects the first group; a real selectionChanged event reaches the callback.
    first_table = _inner(user)
    _select(user, [0])
    selected = await _next(seen)
    assert selected["sender"] is widget
    assert selected["indexes"] == (0,)
    assert selected["ids"] == [130, 128, 127]

    # IPTS 24704: the callback is called again, and it reads an empty selection.
    widget._agent.run_result = RUNS_OTHER
    widget._ipts_input.value = "24704"
    await widget._on_load()
    cleared = await _next(seen)
    assert widget._agent.run_kwargs["experiment"] == "IPTS-24704"
    assert cleared["sender"] is widget
    assert cleared["args"] == {}
    assert cleared["indexes"] == ()
    assert cleared["ids"] == []
    assert seen.empty()

    # The accessors read the new table. The first grid still holds its selection,
    # and the widget did not ask the new grid to restore one.
    assert _inner(user) is not first_table
    assert first_table._table.fake_selection == [{GROUP_INDEX_KEY: 0}]
    assert await widget.selected_group_indexes() == ()
    assert await widget.selected_groups() == ()
    assert await widget.selected_source_rows() == ()
    assert [row["ID"] for row in widget.rows] == [140, 139, 138]
    assert widget.groups == ((0, 1), (2,))
    assert all(grid is not _inner(user)._table for grid, *_ in grid_calls)


def _model_deselect_all(user: User, monkeypatch) -> list:
    """Model the browser's ``deselectAll``, as AG Grid does it.

    The grid empties its selection and emits ``selectionChanged`` on itself only when it held a selection.
    Return the list of grids on which ``deselectAll`` was requested.
    """
    deselected: list = []

    async def run_grid_method(grid, name):
        assert name == "deselectAll"
        deselected.append(grid)
        changed = bool(getattr(grid, "fake_selection", []))
        grid.fake_selection = []
        if changed:
            with user.client:
                for listener in grid._event_listeners.values():
                    if listener.type == "selectionChanged":
                        handle_event(listener.handler, GenericEventArguments(sender=grid, client=user.client, args={}))

    monkeypatch.setattr(RunTable, "run_grid_method", run_grid_method)
    return deselected


async def test_clear_selection_acts_on_the_table_of_the_latest_load(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    _model_grid_selection(monkeypatch)
    await _load(widget)
    first_grid = _inner(user)._table
    await _load(widget, RUNS_OTHER)
    second_grid = _inner(user)._table
    assert second_grid is not first_grid

    deselected = _model_deselect_all(user, monkeypatch)
    assert await widget.clear_selection() is None
    assert deselected == [second_grid]


async def test_clear_selection_with_nothing_selected_does_not_raise_or_notify(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    _model_grid_selection(monkeypatch)
    deselected = _model_deselect_all(user, monkeypatch)
    calls: list = []
    widget.on_selection_change(lambda: calls.append("event"))

    await widget.clear_selection()
    await _load(widget)
    assert len(calls) == 1  # the event that every Load sends
    await widget.clear_selection()

    assert len(deselected) == 2
    assert len(calls) == 1
    assert await widget.selected_group_indexes() == ()


async def test_callbacks_fire_after_a_clear(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    _model_grid_selection(monkeypatch)
    seen: asyncio.Queue = asyncio.Queue()

    async def on_change(event: GenericEventArguments) -> None:
        await seen.put({"sender": event.sender, "indexes": await widget.selected_group_indexes()})

    widget.on_selection_change(on_change)
    await _load(widget)
    assert (await _next(seen))["indexes"] == ()
    await _load(widget, RUNS_OTHER)  # the callback must reach the table of the second Load
    assert (await _next(seen))["indexes"] == ()
    _select(user, [0])
    assert (await _next(seen))["indexes"] == (0,)

    _model_deselect_all(user, monkeypatch)
    await widget.clear_selection()

    cleared = await _next(seen)
    assert cleared["sender"] is widget
    assert cleared["indexes"] == ()
    assert seen.empty()


async def test_callbacks_fire_after_every_load_and_on_real_events(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    calls: list = []
    widget.on_selection_change(lambda: calls.append("event"))

    for expected in (1, 2, 3):
        await _load(widget)
        assert len(calls) == expected

    user.find(RunTable).trigger("selectionChanged")
    assert len(calls) == 4


async def test_each_new_grid_listens_once_per_callback(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    calls: list = []
    widget.on_selection_change(lambda: calls.append("first")).on_selection_change(lambda: calls.append("second"))

    def listeners() -> list:
        grid = _inner(user)._table
        return [listener for listener in grid._event_listeners.values() if listener.type == "selectionChanged"]

    # One listener per callback, and the one of the inner table that updates its run view.
    assert len(listeners()) == 3
    for _ in range(3):
        await _load(widget)
        assert len(listeners()) == 3
        calls.clear()
        user.find(RunTable).trigger("selectionChanged")
        assert calls == ["first", "second"]


async def test_every_event_has_the_widget_as_sender_and_the_same_context(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    seen: list = []

    def on_change(event: GenericEventArguments) -> None:
        seen.append((event, context.slot))

    widget.on_selection_change(on_change)
    payload = {"source": "grid"}

    user.find(RunTable).trigger("selectionChanged", args=payload)  # a change made by the user
    await _load(widget)  # a Load clears the selection

    (real, real_slot), (loaded, loaded_slot) = seen
    for event in (real, loaded):
        assert event.sender is widget
        assert event.client is widget.client
    assert real.args == payload
    assert loaded.args == {}
    # Callbacks run next to the widget for both events, not inside the private inner table.
    assert real_slot is widget.parent_slot
    assert loaded_slot is widget.parent_slot


async def test_accessors_reflect_the_latest_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    await _load(widget)
    assert widget.groups == ((0, 1, 3), (2,))

    await _load(widget, RUNS[:3])

    assert [row["ID"] for row in widget.rows] == [130, 128, 129]
    assert widget.groups == ((0, 1), (2,))
    assert [row["ID"] for row in widget.rows_for_group(1)] == [129]
    assert widget.group_column == "Title"
    assert widget.group_keys == ("A", "B")
    assert widget.grouping_function.__qualname__ == "by_pv('Title')"


async def test_reserved_group_column_leaves_no_partial_widget(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    before = len(user.find(IPTSRunGroupFrozenTable).elements)

    with user, pytest.raises(ValueError, match="is reserved"):
        IPTSRunGroupFrozenTable(
            agent=widget._agent,
            grouping_function=by_pv("Size"),
            group_column="Size",
            processing_variables=[("Size", "datafiles.raw.metadata.entry.size")],
        )

    assert len(user.find(IPTSRunGroupFrozenTable).elements) == before


async def test_a_custom_function_groups_the_runs(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    runs = [
        {"id": 3, "datafiles.raw.metadata.entry.title": "Sample X 1"},
        {"id": 2, "datafiles.raw.metadata.entry.title": "Sample X 2"},
        {"id": 1, "datafiles.raw.metadata.entry.title": "Blank 1"},
    ]
    with user:
        widget = IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent,
            grouping_function=lambda row: row["Title"].split()[0],
            group_column="Sample",
        )
    await _load(widget, runs)

    assert widget.groups == ((0, 1), (2,))
    assert widget.group_keys == ("Sample", "Blank")
    assert [row["Sample"] for row in widget._table._table.options["rowData"]] == ["Sample", "Blank"]


async def test_runs_without_a_title_form_one_group_with_a_blank_key(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    await _load(widget, [RUNS[0], {"id": 126}, {"id": 125}])

    assert widget.groups == ((0,), (1, 2))
    assert widget.group_keys == ("A", None)
    assert _inner(user)._table.options["rowData"][1]["Title"] is None


async def test_a_mistyped_variable_is_reported_by_the_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user:
        widget = IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent, grouping_function=by_pv(MISTYPED_TITLE), group_column=MISTYPED_TITLE
        )
    await _load(widget)

    assert widget.groups == ()
    for text in ("Could not load runs for IPTS-24703:", "rows[0]", f"'{MISTYPED_TITLE}'"):
        assert text in widget._message.text


async def test_a_failing_grouping_function_clears_the_previous_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user:
        widget = IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent,
            grouping_function=lambda row: row["Title"].upper(),
            group_column="Title",
        )
    calls: list = []
    widget.on_selection_change(lambda: calls.append("event"))
    await _load(widget)
    assert widget.groups == ((0, 1, 3), (2,))

    # A run without a title gives None, so the function raises inside the inner table.
    await _load(widget, [{"id": 1}])

    assert widget.rows == ()
    assert widget.groups == ()
    assert widget.group_keys == ()
    for text in ("Could not load runs for IPTS-24703:", "rows[0]"):
        assert text in widget._message.text
    # The failed replacement sends exactly one event, not one per attempt to build a table.
    assert calls == ["event", "event"]


async def test_container_and_inner_table_grow_with_the_widget(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    # A height set by the caller reaches the grid only if every level of the layout grows.
    assert widget._container._style["flex"] == "1 1 auto"
    assert widget._container._style["min-height"] == "300px"
    assert _inner(user)._style["flex"] == "1 1 auto"

    await _load(widget)

    assert _inner(user)._style["flex"] == "1 1 auto"


async def test_no_message_is_shown_before_the_first_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    assert widget._message.text == ""
    assert widget._message.visible is False


async def test_load_is_ignored_while_another_load_runs(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._ipts_input.value = "24703"
    widget._set_message("kept")
    before = _inner(user)

    widget._busy = True
    await widget._on_load()

    assert widget._agent.run_calls == 0
    assert _inner(user) is before
    assert widget._message.text == "kept"

    widget._busy = False
    await widget._on_load()

    assert widget._agent.run_calls == 1
    assert widget._busy is False
    assert widget._load_button.enabled


async def test_callbacks_fire_after_a_failed_load_and_a_load_without_runs(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    events: list = []
    widget.on_selection_change(lambda event: events.append(event))
    widget._ipts_input.value = "24703"

    widget._agent.run_error = RuntimeError("no session")
    await widget._on_load()
    assert len(events) == 1

    widget._agent.run_error = None
    widget._agent.run_result = []
    await widget._on_load()

    assert len(events) == 2
    assert all(event.sender is widget and event.args == {} for event in events)


# -- summary columns ----------------------------------------------------------


@pytest.mark.parametrize(
    ("summary_columns", "match"),
    [
        (None, "summary_columns"),
        ((("A", len), ("A", len)), "repeated"),
        ((("Title", len),), "reserved"),
        ((("A", 3),), "must be callable"),
    ],
)
def test_bad_summary_columns_are_rejected(summary_columns, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        _validate_construction([TITLE], BY_TITLE, "Title", summary_columns)


def test_summary_columns_built_for_another_run_idkey_are_rejected() -> None:
    with pytest.raises(ValueError, match="'Run'.*run_idkey='ID'"):
        _validate_construction([TITLE], BY_TITLE, "Title", (("First", min_id("Run")),))


def test_group_column_may_be_a_default_label_that_is_not_a_summary_label() -> None:
    assert _validate_construction([TITLE], BY_TITLE, "Size", (("Count", len),)) == [TITLE]


async def _make(user: User, **kwargs) -> IPTSRunGroupFrozenTable:
    """Create a widget with a fake agent that returns ``RUNS``, with the keyword arguments given."""
    await user.open("/iptsrungroupfrozentable")
    agent = _widget(user)._agent
    agent.run_result = RUNS
    kwargs.setdefault("group_column", "Title")
    with user:
        return IPTSRunGroupFrozenTable(agent=agent, grouping_function=BY_TITLE, **kwargs)


def _fields(widget: IPTSRunGroupFrozenTable) -> list:
    return [column["field"] for column in widget._table._table.options["columnDefs"]]


async def test_default_summary_columns_are_exposed(user: User) -> None:
    widget = await _make(user)
    assert widget.summary_columns == DEFAULT_SUMMARY_COLUMNS
    assert _fields(widget) == ["Title", "First", "Last", "Size"]


async def test_custom_columns_appear_in_the_empty_and_the_loaded_table(user: User) -> None:
    columns = (("Count", len), ("Early", min_id()), ("Late", max_id()))
    widget = await _make(user, summary_columns=columns)
    assert widget.summary_columns == columns
    assert _fields(widget) == ["Title", "Count", "Early", "Late"]
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert _fields(widget) == ["Title", "Count", "Early", "Late"]
    assert widget._table._table.options["rowData"][0] == {
        "Title": "A",
        "Count": 3,
        "Early": 127,
        "Late": 130,
        GROUP_INDEX_KEY: 0,
    }


async def test_a_column_can_show_a_value_of_the_first_run(user: User) -> None:
    widget = await _make(user, summary_columns=(("Sequence title", value_of_first("Title")),))
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert [row["Sequence title"] for row in widget._table._table.options["rowData"]] == ["A", "B"]


async def test_no_summary_columns_gives_a_one_column_table(user: User) -> None:
    widget = await _make(user, summary_columns=())
    assert _fields(widget) == ["Title"]
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert _fields(widget) == ["Title"]
    assert widget.group_keys == ("A", "B")
    assert [row["ID"] for row in widget.rows_for_group(1)] == [129]


@pytest.mark.parametrize("summary_columns", [None, (("A", len), ("A", len)), (("Title", len),)])
async def test_constructor_rejects_bad_summary_columns(user: User, summary_columns) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user, pytest.raises(ValueError):
        IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent,
            grouping_function=BY_TITLE,
            group_column="Title",
            summary_columns=summary_columns,
        )


async def test_failed_cells_leave_the_message_area_empty_and_are_logged(user: User, logged_errors) -> None:
    widget = await _make(user, summary_columns=(("Bad", value_of_first("Missing")), ("Size", len)))
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert widget._message.text == ""
    assert not widget._message.visible
    assert [row["Bad"] for row in widget._table._table.options["rowData"]] == [None, None]
    assert [row["Size"] for row in widget._table._table.options["rowData"]] == [3, 1]
    assert [record.getMessage() for record in logged_errors.records] == [
        "Summary column 'Bad', group 'A': KeyError: 'Missing'",
        "Summary column 'Bad', group 'B': KeyError: 'Missing'",
    ]


async def test_each_failed_cell_of_a_large_load_is_logged(user: User, logged_errors) -> None:
    runs = [{"id": number, "datafiles.raw.metadata.entry.title": f"T{number}"} for number in range(10, 18)]
    widget = await _make(user, summary_columns=(("Bad", value_of_first("Missing")),))
    widget._agent.run_result = runs
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert widget._message.text == ""
    assert len(logged_errors.records) == 8


async def test_the_message_area_still_reports_a_load_with_no_runs(user: User) -> None:
    widget = await _make(user)
    widget._agent.run_result = []
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert widget._message.text == "No runs found for IPTS-24703."


async def test_the_message_area_stays_below_the_table(user: User) -> None:
    # Without ``no-wrap`` a flex column of fixed height moves the message to a new column on the right.
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    assert "no-wrap" in widget.classes
    assert "no-wrap" in widget._container.classes
    # The container keeps the height of the inner table, so that the message never overlaps the grid.
    assert widget._container._style["min-height"] == "300px"


async def test_summary_columns_are_stored_as_validated_tuples(user: User) -> None:
    pairs = [["Count", len]]
    widget = await _make(user, summary_columns=pairs)
    pairs[0][0] = "Title"  # a later change by the caller must not reach the widget
    assert widget.summary_columns == (("Count", len),)
    widget._ipts_input.value = "24703"
    await widget._on_load()
    assert _fields(widget) == ["Title", "Count"]
    assert widget._message.text == ""


# -- remembering the last loaded IPTS number ---------------------------------


def _stored() -> object:
    return app.storage.user.get("ipts_last")


@pytest.mark.parametrize("typed", ["38077", "IPTS-38077", "ipts-38077"])
async def test_successful_load_remembers_the_bare_number(user: User, typed: str) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = typed

    await widget._on_load()

    assert _stored() == "38077"


async def test_load_without_runs_remembers_the_number(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._ipts_input.value = "24703"

    await widget._on_load()

    await user.should_see("No runs found for IPTS-24703.")
    assert _stored() == "24703"


async def test_failed_load_does_not_change_the_remembered_number(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._ipts_input.remember("11111")
    widget._agent.run_error = RuntimeError("no session")
    widget._ipts_input.value = "24703"

    await widget._on_load()

    assert _stored() == "11111"


@pytest.mark.parametrize("typed", ["", "   ", "abc", "IPTS-12x", "IPTS-"])
async def test_invalid_input_makes_no_request_and_stores_nothing(user: User, typed: str) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._ipts_input.remember("11111")
    widget._ipts_input.value = typed

    await widget._on_load()

    assert widget._agent.run_calls == 0
    assert _stored() == "11111"
    await user.should_see("Please enter a valid IPTS number, such as '1234', 'IPTS-1234', or 'ipts-1234'.")


async def test_load_with_the_default_key_is_shared_with_iptstable(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"
    await widget._on_load()

    await user.open("/iptstable")

    table = next(iter(user.find(IPTSTable).elements))
    assert table._ipts_input.props["placeholder"] == "24703"


async def test_widgets_with_different_keys_keep_separate_numbers(user: User) -> None:
    def keyed() -> dict:
        return {widget._ipts_storage_key: widget for widget in user.find(IPTSRunGroupFrozenTable).elements}

    await user.open("/iptsrungroupfrozentable-keyed")
    widget = keyed()["ipts_a"]
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"

    await widget._on_load()

    assert app.storage.user.get("ipts_a") == "24703"
    assert app.storage.user.get("ipts_b") is None
    assert _stored() is None  # the default key is untouched
    await user.open("/iptsrungroupfrozentable-keyed")
    assert keyed()["ipts_a"]._ipts_input.props.get("placeholder") == "24703"
    assert keyed()["ipts_b"]._ipts_input.props.get("placeholder") is None


@pytest.mark.usefixtures("storage_unavailable")
async def test_loads_without_storage(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    widget._agent.run_result = RUNS
    widget._ipts_input.value = "24703"

    await widget._on_load()

    assert _inner(user).groups == ((0, 1, 3), (2,))
    assert widget._message.text == ""
    assert widget._ipts_input.props.get("placeholder") is None


# -- widget tests: run view ---------------------------------------------------


def _runview_fields(table: RunGroupFrozenTable) -> list:
    return [column["field"] for column in table._runview.options["columnDefs"]]


@pytest.mark.parametrize("show_runview", [True, False])
async def test_show_runview_reaches_every_inner_table(user: User, show_runview: bool) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user:
        widget = IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent, grouping_function=BY_TITLE, group_column="Title", show_runview=show_runview
        )
    assert widget._table.show_runview is show_runview
    await _load(widget)
    assert widget._table.show_runview is show_runview
    widget._agent.run_error = RuntimeError("no session")
    await widget._on_load()
    assert widget._table.show_runview is show_runview
    widget._agent.run_error = None
    await _load(widget, [])
    assert widget._table.show_runview is show_runview


async def test_run_view_shows_the_processing_variables(user: User, monkeypatch) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    assert _runview_fields(_inner(user)) == ["ID", "Title", "Start Time", "Total Counts"]
    await _load(widget)
    inner = _inner(user)
    assert inner.runview_columns == ("Title", "Start Time", "Total Counts")
    assert _runview_fields(inner) == ["ID", "Title", "Start Time", "Total Counts"]

    _model_grid_selection(monkeypatch)
    _select(user, [1])
    for _ in range(50):
        if inner._runview.options["rowData"]:
            break
        await asyncio.sleep(0.02)
    assert [row["ID"] for row in inner._runview.options["rowData"]] == [129]


async def test_the_group_column_need_not_be_a_label_of_the_run_view(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user:
        widget = IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent,
            grouping_function=BY_TITLE,
            group_column="Sample",
            processing_variables=[TITLE, START],
        )
    assert _runview_fields(widget._table) == ["ID", "Sample", "Title", "Start Time"]
    await _load(widget)
    assert _runview_fields(widget._table) == ["ID", "Sample", "Title", "Start Time"]


@pytest.mark.parametrize("value", [1, None, "yes"])
async def test_show_runview_rejects_a_value_that_is_not_a_bool(user: User, value) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user:
        with pytest.raises(ValueError, match="show_runview must be a bool"):
            IPTSRunGroupFrozenTable(
                agent=_widget(user)._agent, grouping_function=BY_TITLE, group_column="Title", show_runview=value
            )


async def test_has_no_public_run_view_attributes(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    assert not hasattr(widget, "show_runview")
    assert not hasattr(widget, "runview_columns")
    with user:
        with pytest.raises(TypeError):
            IPTSRunGroupFrozenTable(
                agent=widget._agent, grouping_function=BY_TITLE, group_column="Title", runview_columns=["Title"]
            )


# -- titles of the two folders --------------------------------------------------


async def test_the_default_titles_reach_the_inner_table(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    assert (widget.group_title, widget.run_title) == ("Group View", "Run View")
    assert (_inner(user).group_title, _inner(user).run_title) == ("Group View", "Run View")


async def test_custom_titles_reach_the_empty_and_the_loaded_table(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user:
        widget = IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent,
            grouping_function=BY_TITLE,
            group_column="Title",
            group_title=" Samples ",
            run_title="Runs",
        )
    assert (widget.group_title, widget.run_title) == ("Samples", "Runs")
    await _load(widget)
    assert (widget.group_title, widget.run_title) == ("Samples", "Runs")
    assert (widget._table._group_view.title, widget._table._run_view.title) == ("Samples", "Runs")


@pytest.mark.parametrize("name", ["group_title", "run_title"])
@pytest.mark.parametrize("value", [3, None])
async def test_a_title_that_is_not_a_string_raises_type_error(user: User, name: str, value) -> None:
    await user.open("/iptsrungroupfrozentable")
    with user, pytest.raises(TypeError):
        IPTSRunGroupFrozenTable(
            agent=_widget(user)._agent, grouping_function=BY_TITLE, group_column="Title", **{name: value}
        )


async def test_edited_titles_persist_across_every_load(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    # The load of runs replaces the empty table, and a load without runs replaces the table of runs.
    for runs in (RUNS, [], RUNS_OTHER):
        first = _inner(user)
        first._group_view.title = f"Groups {len(runs)}"
        first._run_view.title = f"Runs {len(runs)}"
        await _load(widget, runs)
        assert _inner(user) is not first
        assert (widget.group_title, widget.run_title) == (f"Groups {len(runs)}", f"Runs {len(runs)}")
        assert (_inner(user)._group_view.title, _inner(user)._run_view.title) == (
            f"Groups {len(runs)}",
            f"Runs {len(runs)}",
        )


async def test_titles_that_the_user_edits_after_a_load_persist_in_the_next_one(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    await _load(widget)
    _inner(user)._group_view.title = "Edited"
    await _load(widget, RUNS_OTHER)
    assert widget.group_title == "Edited"
    assert widget.run_title == "Run View"


async def test_the_title_properties_are_read_only(user: User) -> None:
    await user.open("/iptsrungroupfrozentable")
    widget = _widget(user)
    for name in ("group_title", "run_title"):
        with pytest.raises(AttributeError):
            setattr(widget, name, "x")
