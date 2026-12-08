"""A run table in a folder-shaped container with an editable title.

:class:`TitledRunTable` is a :class:`nicegui.ui.column` that holds a
:class:`~pyoncatng.widgets.runtable.RunTable` (composition, not inheritance). A title in a tab above the table says
what the table is for, and the user edits it in place:

* **Click** the title to edit it.
* **Enter** or leaving the title (blur) keeps the new title.
* **Escape** cancels the edit and restores the title that the edit started from.
* Whitespace around the title is removed, and the title may be empty. An empty title shows a grey placeholder that is
  not part of the title.
* Pointing at the title shows it in full in a tooltip, except while it is edited, because the tooltip shows the title
  that was last kept.

The inner table is available as :attr:`TitledRunTable.table`. The widget does not forward the methods of the table.

The margin around the table, the colour of the folder and the size of the title are constructor arguments. They are
stored as CSS custom properties of the container, and there are no setters.
"""

import inspect
import weakref
from typing import Any, Callable, Optional, Sequence

from nicegui import Client, background_tasks, context, ui

from pyoncatng.widgets.runtable import DEFAULT_KEY_COLUMN, Row, RunTable

DEFAULT_TITLE = "Table"
DEFAULT_MARGIN = "6px"
DEFAULT_BACKGROUND = "#e4e7ec"
DEFAULT_TITLE_FONT_SIZE = "16px"
TITLE_PLACEHOLDER = "Title"

# CSS classes of the parts of the folder. The style sheet of the folder is keyed by these names.
FOLDER_CLASS = "pyoncatng-folder"
TAB_CLASS = "pyoncatng-folder-tab"
TITLE_CLASS = "pyoncatng-folder-title"
BODY_CLASS = "pyoncatng-folder-body"


# The shape of the folder. The tab and the body share one colour and have no border, so they read as one folder: the
# body has no rounded corner at the top-left, where the tab continues down its left edge, and a skewed strip with the
# same colour, drawn behind the title, gives the tab its slanted right edge. The margin, the colour and the size of the
# title come from the custom properties of the container.
_TAB_RADIUS = "12px"
_BODY_RADIUS = "14px"
_SLANT_WIDTH = "22px"
_SLANT_ANGLE = "24deg"
_FOLDER_CSS = f"""
.{FOLDER_CLASS} {{
  align-items: stretch;
  width: 100%;
  min-width: 0;
  min-height: 0;
}}
.{TAB_CLASS} {{
  position: relative;
  isolation: isolate;
  align-self: flex-start;
  box-sizing: border-box;
  max-width: calc(100% - {_SLANT_WIDTH});
  min-width: 0;
  padding: 2px 0 2px var(--folder-margin);
  background: var(--folder-background);
  border-radius: {_TAB_RADIUS} 0 0 0;
}}
.{TAB_CLASS}::after {{
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: 100%;
  width: {_SLANT_WIDTH};
  z-index: -1;
  background: var(--folder-background);
  border-top-right-radius: {_TAB_RADIUS};
  transform: skewX({_SLANT_ANGLE});
  transform-origin: bottom left;
}}
.{TITLE_CLASS} {{
  max-width: 100%;
  min-width: 0;
  font-size: var(--folder-title-size);
  font-weight: bold;
}}
.{TITLE_CLASS} .q-field__control {{
  height: auto;
  min-height: 0;
  padding: 0;
  background: transparent;
}}
.{TITLE_CLASS} .q-field__control::before,
.{TITLE_CLASS} .q-field__control::after {{
  display: none;
}}
.{TITLE_CLASS} .q-field__native {{
  field-sizing: content;
  width: auto;
  min-width: 6ch;
  max-width: 100%;
  padding: 2px 4px;
  border-radius: 4px;
  font-weight: bold;
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.{TITLE_CLASS} .q-field__native:focus {{
  background: rgba(255, 255, 255, 0.55);
  text-overflow: clip;
}}
.{TITLE_CLASS} .q-field__native::placeholder {{
  color: rgba(0, 0, 0, 0.4);
  font-weight: normal;
  opacity: 1;
}}
.{BODY_CLASS} {{
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  align-self: stretch;
  box-sizing: border-box;
  min-height: 0;
  padding: var(--folder-margin);
  background: var(--folder-background);
  border-radius: 0 {_BODY_RADIUS} {_BODY_RADIUS} {_BODY_RADIUS};
}}
"""

# The clients that already hold the style sheet, so that several folders on one page add it once.
_styled_clients: "weakref.WeakSet[Client]" = weakref.WeakSet()


def _add_folder_css() -> None:
    """Add the style sheet of the folder to the current page, once."""
    client = context.client
    if client not in _styled_clients:
        _styled_clients.add(client)
        ui.add_css(_FOLDER_CSS)


def validate_title(title: Any) -> str:
    """Check that ``title`` is a string and return it without leading and trailing whitespace.

    An empty title is valid, and a title has no maximum length.

    Raises
    ------
    TypeError
        If ``title`` is not a ``str``.
    """
    if not isinstance(title, str):
        raise TypeError(f"title must be a str, got {title!r}.")
    return title.strip()


def _css_length(value: Any) -> str:
    """Return ``value`` as a CSS length: an ``int`` is a number of pixels, and a string is used as it is."""
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value}px"
    return str(value)


class TitledRunTable(ui.column):
    """A :class:`~pyoncatng.widgets.runtable.RunTable` in a folder with an editable title.

    Parameters
    ----------
    columns : sequence of str
        Ordered PV names of the inner table, as for :class:`~pyoncatng.widgets.runtable.RunTable`.
    rows : sequence of dict, optional
        One dict per run, as for :class:`~pyoncatng.widgets.runtable.RunTable`.
    key_column : str, optional
        The PV pinned to the leftmost column of the inner table. Defaults to ``"run_number"``.
    title : str, optional
        The title in the tab. It is stripped of surrounding whitespace and may be empty. Defaults to ``"Table"``.
    on_title_change : callable, optional
        Called with the new title, a plain string, whenever the title changes to a value that differs from the current
        one. The user's edits and assignments to :attr:`title` both call it. It may be a function or an ``async``
        function, which runs as a background task.
    margin : str or int, optional
        Gap between the edge of the folder and the table, as a CSS length. An ``int`` is a number of pixels.
        Defaults to ``"6px"``.
    background : str, optional
        Colour of the folder, tab and body, as a CSS colour. Defaults to ``"#e4e7ec"``.
    title_font_size : str or int, optional
        Size of the bold title, as a CSS length. An ``int`` is a number of pixels. Defaults to ``"16px"``.

    Raises
    ------
    TypeError
        If ``title`` is not a ``str``.
    """

    def __init__(
        self,
        *,
        columns: Sequence[str],
        rows: Optional[Sequence[Row]] = None,
        key_column: str = DEFAULT_KEY_COLUMN,
        title: str = DEFAULT_TITLE,
        on_title_change: Optional[Callable[[str], Any]] = None,
        margin: Any = DEFAULT_MARGIN,
        background: str = DEFAULT_BACKGROUND,
        title_font_size: Any = DEFAULT_TITLE_FONT_SIZE,
    ) -> None:
        title = validate_title(title)
        super().__init__()
        _add_folder_css()
        self._title = title
        self._on_title_change = on_title_change
        # The title that an edit started from; Escape restores it.
        self._edit_start = title
        # Whether the user is editing. The tooltip shows the committed title, which the input no longer holds then.
        self._editing = False
        self.classes(f"{FOLDER_CLASS} no-wrap").style(
            f"gap: 0; --folder-margin: {_css_length(margin)}; --folder-background: {background}; "
            f"--folder-title-size: {_css_length(title_font_size)}"
        )
        with self:
            with ui.element("div").classes(TAB_CLASS):
                self._title_input = ui.input(value=title, placeholder=TITLE_PLACEHOLDER).props("borderless dense")
                self._title_input.classes(TITLE_CLASS)
                with self._title_input:
                    self._tooltip = ui.tooltip(title)
                self._update_tooltip()
            with ui.element("div").classes(BODY_CLASS):
                self._table = RunTable(columns=columns, rows=rows, key_column=key_column).style(
                    "flex: 1 1 auto; min-height: 0"
                )
        self._title_input.on("focus", self._start_edit)
        self._title_input.on("keydown.enter", self._on_enter, args=["isComposing"])
        self._title_input.on("keydown.escape", self._on_escape)
        self._title_input.on("blur", self._commit)

    # -- properties ---------------------------------------------------------

    @property
    def table(self) -> RunTable:
        """The inner :class:`~pyoncatng.widgets.runtable.RunTable`."""
        return self._table

    @property
    def title(self) -> str:
        """The title in the tab.

        Assigning a string stores it without surrounding whitespace and calls ``on_title_change`` when it differs from
        the current title. Assigning another type raises :class:`TypeError`.
        """
        return self._title

    @title.setter
    def title(self, title: str) -> None:
        self._set_title(validate_title(title))

    # -- editing ------------------------------------------------------------

    def _start_edit(self, _event: Any = None) -> None:
        self._edit_start = self._title
        self._editing = True
        self._update_tooltip()

    def _on_enter(self, event: Any) -> None:
        # ``event`` has no default value, because NiceGUI passes the event only to a handler that requires it.
        # The Enter key that confirms a text composition of an input method is not a request to keep the title.
        args = getattr(event, "args", None)
        if isinstance(args, dict) and args.get("isComposing"):
            return
        self._commit()
        self._title_input.run_method("blur")

    def _on_escape(self, _event: Any = None) -> None:
        self._title_input.value = self._edit_start
        self._title_input.run_method("blur")

    def _commit(self, _event: Any = None) -> None:
        """Keep the text of the input as the title, without surrounding whitespace."""
        self._editing = False
        self._set_title(validate_title(self._title_input.value or ""))
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        """Show the tooltip with the title, unless the title is empty or the user is editing it."""
        self._tooltip.text = self._title
        self._tooltip.set_visibility(bool(self._title) and not self._editing)

    def _set_title(self, title: str) -> None:
        """Store ``title``, show it in the input and the tooltip, and call the callback when it changed."""
        # Trimmed text goes back to the input, also when the title is unchanged.
        if self._title_input.value != title:
            self._title_input.value = title
        if title == self._title:
            return
        self._title = title
        # A title that the application sets is committed, so Escape returns to it and not to an older title.
        self._edit_start = title
        self._update_tooltip()
        if self._on_title_change is not None:
            result = self._on_title_change(title)
            # An ``async def`` callback returns a coroutine, which runs as a background task in the slot of the
            # widget, as NiceGUI does for its own handlers, so that the callback can create elements and notify.
            if inspect.isawaitable(result):
                slot = self.parent_slot or self.client.layout.default_slot
                background_tasks.create(result, name="on_title_change", context=slot)
