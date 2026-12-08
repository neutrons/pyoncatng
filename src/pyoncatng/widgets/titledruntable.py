"""A run table in a folder-shaped container with an editable title.

:class:`TitledRunTable` is a :class:`nicegui.ui.column` that holds a
:class:`~pyoncatng.widgets.runtable.RunTable` (composition, not inheritance). A title in a tab above the table says
what the table is for, and the user edits it in place:

* **Click** the title to edit it.
* **Enter** or leaving the title (blur) keeps the new title.
* **Escape** cancels the edit and restores the title that the edit started from.
* Whitespace around the title is removed, and the title may be empty. An empty title shows a grey placeholder that is
  not part of the title.

The inner table is available as :attr:`TitledRunTable.table`. The widget does not forward the methods of the table.

The margin around the table, the colour of the folder and the size of the title are constructor arguments. They are
stored as CSS custom properties of the container, and there are no setters.
"""

from typing import Any, Callable, Optional, Sequence

from nicegui import ui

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
        one. The user's edits and assignments to :attr:`title` both call it.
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
        self._title = title
        self._on_title_change = on_title_change
        # The title that an edit started from; Escape restores it.
        self._edit_start = title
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
                self._tooltip.set_visibility(bool(title))
            with ui.element("div").classes(BODY_CLASS):
                self._table = RunTable(columns=columns, rows=rows, key_column=key_column).style(
                    "flex: 1 1 auto; min-height: 0"
                )
        self._title_input.on("focus", self._start_edit)
        self._title_input.on("keydown.enter", self._on_enter)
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

    def _on_enter(self, _event: Any = None) -> None:
        self._commit()
        self._title_input.run_method("blur")

    def _on_escape(self, _event: Any = None) -> None:
        self._title_input.value = self._edit_start
        self._title_input.run_method("blur")

    def _commit(self, _event: Any = None) -> None:
        """Keep the text of the input as the title, without surrounding whitespace."""
        self._set_title(validate_title(self._title_input.value or ""))

    def _set_title(self, title: str) -> None:
        """Store ``title``, show it in the input and the tooltip, and call the callback when it changed."""
        # Trimmed text goes back to the input, also when the title is unchanged.
        if self._title_input.value != title:
            self._title_input.value = title
        if title == self._title:
            return
        self._title = title
        self._tooltip.text = title
        self._tooltip.set_visibility(bool(title))
        if self._on_title_change is not None:
            self._on_title_change(title)
