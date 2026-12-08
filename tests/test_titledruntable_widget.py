"""Tests for the TitledRunTable widget.

Two layers (mirroring ``test_runtable_widget.py``):

* **Unit tests** on ``validate_title`` and the constructor defaults, which need no UI context.
* **Widget tests** via NiceGUI's in-process ``user`` simulation. The simulation renders no CSS, so the tests assert the
  element tree, the props, the classes and the style of the elements. The demo page ``/titledruntable`` shows a widget
  with custom values. A widget with default values is built inside the client context of a page (``with user:``).
"""

import asyncio
import inspect
from typing import List

import pytest
from nicegui import ui
from nicegui.testing import User

from pyoncatng.widgets import titledruntable
from pyoncatng.widgets.runtable import RunTable
from pyoncatng.widgets.titledruntable import (
    BODY_CLASS,
    DEFAULT_BACKGROUND,
    DEFAULT_MARGIN,
    DEFAULT_TITLE,
    DEFAULT_TITLE_FONT_SIZE,
    TAB_CLASS,
    TITLE_CLASS,
    TITLE_PLACEHOLDER,
    TitledRunTable,
    _css_length,
    validate_title,
)

COLUMNS = ["run_number", "run_title"]
ROWS = [{"run_number": 1, "run_title": "one"}, {"run_number": 2, "run_title": "two"}]

# -- unit tests ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "expected"),
    [("Run View", "Run View"), ("  Run View \n", "Run View"), ("", ""), ("   ", ""), ("x" * 5000, "x" * 5000)],
)
def test_validate_title_trims_and_accepts_any_string(title: str, expected: str) -> None:
    assert validate_title(title) == expected


@pytest.mark.parametrize("title", [None, 5, b"x", ["a"]])
def test_validate_title_rejects_a_value_that_is_not_a_string(title) -> None:
    with pytest.raises(TypeError):
        validate_title(title)


def test_css_length_turns_an_int_into_pixels_and_keeps_a_string() -> None:
    assert _css_length(6) == "6px"
    assert _css_length("1rem") == "1rem"


def test_constructor_defaults_are_the_module_constants() -> None:
    parameters = inspect.signature(TitledRunTable.__init__).parameters
    assert parameters["title"].default == DEFAULT_TITLE == "Table"
    assert parameters["margin"].default == DEFAULT_MARGIN == "6px"
    assert parameters["background"].default == DEFAULT_BACKGROUND == "#e4e7ec"
    assert parameters["title_font_size"].default == DEFAULT_TITLE_FONT_SIZE == "16px"
    assert parameters["on_title_change"].default is None


def test_styling_values_have_no_setters() -> None:
    for name in ("margin", "background", "title_font_size"):
        assert not hasattr(TitledRunTable, name)


# -- widget tests -------------------------------------------------------------


def _demo(user: User) -> TitledRunTable:
    return next(iter(user.find(TitledRunTable).elements))


async def _build(user: User, **kwargs) -> TitledRunTable:
    """Build a widget in the client context of the demo page and mark its title input as ``title``."""
    await user.open("/titledruntable")
    with user:
        widget = TitledRunTable(columns=COLUMNS, rows=ROWS, **kwargs)
    widget._title_input.mark("title")
    return widget


def _trigger(user: User, event: str) -> None:
    user.find(marker="title").trigger(event)


def _blur_requests(widget: TitledRunTable, monkeypatch: pytest.MonkeyPatch) -> List[str]:
    """Record the ``blur`` requests that the widget makes to its title input, and drop them instead of running them."""
    requested: List[str] = []

    def record(name: str, *_args, **_kwargs) -> None:
        # The input itself runs other methods, such as ``updateValue``, when its value changes.
        if name == "blur":
            requested.append(name)

    monkeypatch.setattr(widget._title_input, "run_method", record)
    return requested


async def test_the_demo_page_shows_a_titled_run_table(user: User) -> None:
    await user.open("/titledruntable")
    widget = _demo(user)
    assert not isinstance(widget, RunTable)
    assert isinstance(widget.table, RunTable)
    fields = [column["field"] for column in widget.table.options["columnDefs"]]
    assert fields == ["run_number", "run_title", "start_time", "LambdaRequest"]
    assert len(widget.table.options["rowData"]) == 3
    assert widget.title == "Run View"


async def test_the_table_is_inside_the_body_and_the_title_is_inside_the_tab(user: User) -> None:
    await user.open("/titledruntable")
    widget = _demo(user)
    body = widget.table.parent_slot.parent
    assert BODY_CLASS in body.classes
    assert body.parent_slot.parent is widget
    tab = widget._title_input.parent_slot.parent
    assert TAB_CLASS in tab.classes
    assert tab.parent_slot.parent is widget
    assert TITLE_CLASS in widget._title_input.classes


async def test_custom_values_are_css_custom_properties_of_the_container(user: User) -> None:
    await user.open("/titledruntable")
    style = _demo(user)._style
    assert style["--folder-margin"] == "12px"
    assert style["--folder-background"] == "#dfe8f1"
    assert style["--folder-title-size"] == "18px"


async def test_default_values_title_and_custom_properties(user: User) -> None:
    widget = await _build(user)
    assert widget.title == "Table"
    assert widget._style["--folder-margin"] == "6px"
    assert widget._style["--folder-background"] == "#e4e7ec"
    assert widget._style["--folder-title-size"] == "16px"
    assert widget._title_input.value == "Table"
    assert widget._title_input.props["placeholder"] == TITLE_PLACEHOLDER


async def test_a_non_string_title_is_rejected_by_the_constructor(user: User) -> None:
    await user.open("/titledruntable")
    with user, pytest.raises(TypeError):
        TitledRunTable(columns=COLUMNS, title=3)


async def test_an_empty_title_is_accepted_by_the_constructor(user: User) -> None:
    widget = await _build(user, title="  ")
    assert widget.title == ""
    assert widget._tooltip.visible is False


async def test_enter_commits_the_trimmed_title_and_leaves_the_input(user: User, monkeypatch) -> None:
    changes: List[str] = []
    widget = await _build(user, on_title_change=changes.append)
    requested = _blur_requests(widget, monkeypatch)
    widget._title_input.value = "  New  "
    _trigger(user, "keydown.enter")
    assert widget.title == "New"
    assert widget._title_input.value == "New"
    assert changes == ["New"]
    assert requested == ["blur"]
    # The blur that follows Enter finds nothing new to commit.
    _trigger(user, "blur")
    assert changes == ["New"]


async def test_blur_commits_the_title(user: User) -> None:
    changes: List[str] = []
    widget = await _build(user, on_title_change=changes.append)
    widget._title_input.value = "Blurred "
    _trigger(user, "blur")
    assert widget.title == "Blurred"
    assert changes == ["Blurred"]
    _trigger(user, "blur")
    assert changes == ["Blurred"]


async def test_escape_restores_the_title_that_the_edit_started_from(user: User, monkeypatch) -> None:
    changes: List[str] = []
    widget = await _build(user, title="Start", on_title_change=changes.append)
    requested = _blur_requests(widget, monkeypatch)
    _trigger(user, "focus")
    widget._title_input.value = "Typed"
    _trigger(user, "keydown.escape")
    assert widget._title_input.value == "Start"
    assert requested == ["blur"]
    # The blur that follows Escape finds the starting title.
    _trigger(user, "blur")
    assert widget.title == "Start"
    assert changes == []


async def test_erasing_the_title_is_a_change_to_an_empty_title(user: User) -> None:
    changes: List[str] = []
    widget = await _build(user, title="Start", on_title_change=changes.append)
    widget._title_input.value = "   "
    _trigger(user, "blur")
    assert widget.title == ""
    assert widget._title_input.value == ""
    assert changes == [""]
    assert widget._tooltip.visible is False
    # The placeholder is a prop of the input, not the title.
    assert widget._title_input.props["placeholder"] == TITLE_PLACEHOLDER


async def test_the_tooltip_shows_the_full_title(user: User) -> None:
    widget = await _build(user, title="A long title")
    assert widget._tooltip.visible is True
    assert widget._tooltip.text == "A long title"
    widget.title = "Other"
    assert widget._tooltip.text == "Other"
    widget.title = ""
    assert widget._tooltip.visible is False
    widget.title = "Back"
    assert widget._tooltip.visible is True


async def test_the_setter_trims_updates_the_input_and_calls_the_callback_once(user: User) -> None:
    changes: List[str] = []
    widget = await _build(user, on_title_change=changes.append)
    widget.title = "  X "
    assert widget.title == "X"
    assert widget._title_input.value == "X"
    assert changes == ["X"]
    widget.title = "X"
    widget.title = " X"
    assert changes == ["X"]


async def test_the_setter_rejects_a_value_that_is_not_a_string(user: User) -> None:
    widget = await _build(user)
    with pytest.raises(TypeError):
        widget.title = 3
    assert widget.title == "Table"


async def test_the_table_property_is_read_only(user: User) -> None:
    widget = await _build(user)
    assert widget.table.options["rowData"] == ROWS
    with pytest.raises(AttributeError):
        widget.table = None  # type: ignore[misc]


async def test_a_run_table_argument_reaches_the_inner_table(user: User) -> None:
    await user.open("/titledruntable")
    with user:
        widget = TitledRunTable(columns=["a", "b"], rows=[{"a": 1, "b": 2}], key_column="b")
    assert widget.table.options["columnDefs"][0]["field"] == "b"
    assert isinstance(widget.table, ui.aggrid)


async def test_two_folders_on_one_page_add_the_style_sheet_once(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    await user.open("/runtable-empty")
    added: List[str] = []
    monkeypatch.setattr(titledruntable.ui, "add_css", added.append)
    with user:
        TitledRunTable(columns=COLUMNS)
        TitledRunTable(columns=COLUMNS)
    assert len(added) == 1
    assert titledruntable.FOLDER_CLASS in added[0]


async def test_each_page_gets_the_style_sheet(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    added: List[str] = []
    monkeypatch.setattr(titledruntable.ui, "add_css", added.append)
    for _ in range(2):
        await user.open("/titledruntable")
    assert len(added) == 2


async def test_escape_returns_to_a_title_that_the_application_set_during_the_edit(user: User, monkeypatch) -> None:
    changes: List[str] = []
    widget = await _build(user, title="A", on_title_change=changes.append)
    _blur_requests(widget, monkeypatch)
    _trigger(user, "focus")
    widget.title = "B"
    assert changes == ["B"]
    _trigger(user, "keydown.escape")
    _trigger(user, "blur")
    assert widget.title == "B"
    assert widget._title_input.value == "B"
    assert changes == ["B"]


async def test_enter_that_confirms_an_input_method_composition_does_not_commit(user: User, monkeypatch) -> None:
    changes: List[str] = []
    widget = await _build(user, title="Start", on_title_change=changes.append)
    requested = _blur_requests(widget, monkeypatch)
    _trigger(user, "focus")
    widget._title_input.value = "ni"
    user.find(marker="title").trigger("keydown.enter", args={"isComposing": True})
    assert widget.title == "Start"
    assert changes == []
    assert requested == []
    # The next Enter, outside a composition, keeps the title.
    user.find(marker="title").trigger("keydown.enter", args={"isComposing": False})
    assert widget.title == "ni"
    assert changes == ["ni"]
    assert requested == ["blur"]


async def test_the_tooltip_is_hidden_while_the_title_is_edited(user: User) -> None:
    widget = await _build(user, title="Start")
    assert widget._tooltip.visible is True
    _trigger(user, "focus")
    assert widget._tooltip.visible is False
    # A title that the application sets during the edit does not bring the tooltip back.
    widget.title = "Other"
    assert widget._tooltip.visible is False
    assert widget._tooltip.text == "Other"
    _trigger(user, "blur")
    assert widget._tooltip.visible is True
    assert widget._tooltip.text == "Other"


async def test_the_tooltip_returns_after_enter_and_after_escape(user: User, monkeypatch) -> None:
    widget = await _build(user, title="Start")
    _blur_requests(widget, monkeypatch)
    _trigger(user, "focus")
    widget._title_input.value = "New"
    _trigger(user, "keydown.enter")
    assert (widget._tooltip.visible, widget._tooltip.text) == (True, "New")
    _trigger(user, "focus")
    widget._title_input.value = "Typed"
    _trigger(user, "keydown.escape")
    _trigger(user, "blur")
    assert (widget._tooltip.visible, widget._tooltip.text) == (True, "New")


async def test_an_empty_title_has_no_tooltip_after_an_edit(user: User) -> None:
    widget = await _build(user, title="Start")
    _trigger(user, "focus")
    widget._title_input.value = ""
    _trigger(user, "blur")
    assert widget.title == ""
    assert widget._tooltip.visible is False


async def test_an_async_callback_runs_as_a_background_task(user: User) -> None:
    changes: List[str] = []

    async def on_change(title: str) -> None:
        changes.append(title)

    widget = await _build(user, on_title_change=on_change)
    widget.title = "Async"
    await asyncio.sleep(0.05)
    assert changes == ["Async"]
    # A user edit calls it in the same way.
    widget._title_input.value = "Edited"
    _trigger(user, "blur")
    await asyncio.sleep(0.05)
    assert changes == ["Async", "Edited"]


async def test_an_async_callback_can_create_elements(user: User) -> None:
    async def on_change(title: str) -> None:
        await asyncio.sleep(0)
        ui.label(f"renamed to {title}")

    widget = await _build(user, on_title_change=on_change)
    widget.title = "Setter"
    await user.should_see("renamed to Setter")
    # A user edit calls it in the same way.
    widget._title_input.value = "Typed"
    _trigger(user, "blur")
    await user.should_see("renamed to Typed")


async def test_an_async_callback_can_notify_the_user(user: User) -> None:
    async def on_change(title: str) -> None:
        await asyncio.sleep(0)
        ui.notify(f"saved {title}")

    widget = await _build(user, on_title_change=on_change)
    widget.title = "Notified"
    await user.should_see("saved Notified")
    # A user edit calls it in the same way.
    widget._title_input.value = "Typed"
    _trigger(user, "blur")
    await user.should_see("saved Typed")


async def test_a_sync_callback_returning_a_value_is_not_scheduled(user: User) -> None:
    changes: List[str] = []
    widget = await _build(user, on_title_change=lambda title: changes.append(title) or title)
    widget.title = "Sync"
    assert changes == ["Sync"]
