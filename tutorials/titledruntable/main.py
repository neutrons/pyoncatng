"""Titled run-table tutorial: a RunTable in a folder with a title that you edit.

Run it with ``pixi run tutorial-titledruntable`` or ``python tutorials/titledruntable/main.py``.
No ONCat sign-in is needed -- the page generates sample run data locally so you
can try the widget's interactions:

* **Click the title** to edit it. **Enter** or clicking elsewhere keeps the new
  title, and **Escape** cancels the edit.
* **Empty the title** to see the grey placeholder. An empty title is allowed.
* **Type a long title** until it no longer fits to see it end with "..." and to
  read it in full by pointing at it.
* The caption under the folders shows each title that the application is told about
  through ``on_title_change``.
"""

import argparse

import argcomplete
from nicegui import ui

from pyoncatng.widgets.titledruntable import TitledRunTable

COLUMNS = ["run_number", "run_title", "start_time", "duration", "counts"]

_TITLES = ["Bohemian Rhapsody", "Hotel California", "Imagine", "Wonderwall", "Billie Jean", "Hallelujah"]


def _sample_rows() -> list[dict]:
    """Build sample run rows keyed by the columns of the table."""
    rows = []
    for i, title in enumerate(_TITLES):
        duration = 3600 + 900 * i
        rows.append(
            {
                "run_number": 47775 + i,
                "run_title": title,
                "start_time": f"2023-01-01 {7 + i:02d}:00",
                "duration": duration,
                "counts": duration * 100,
            }
        )
    return rows


@ui.page("/")
def index() -> None:
    """The single tutorial page: two titled folders and a caption with the last title change."""
    with ui.column().classes("q-pa-md").style("width: 100%; max-width: 1000px"):
        ui.label("pyoncatng TitledRunTable demo").classes("text-h5")
        ui.markdown(
            "**Click** a title to edit it. **Enter** or clicking elsewhere keeps it, and **Escape** cancels. "
            "The second folder sets its colour, margin and title size through the constructor."
        )
        caption = ui.label("No title changed yet.").classes("text-caption")

        def _show(title: str) -> None:
            caption.set_text(f'The title is now "{title}".' if title else "The title is now empty.")

        TitledRunTable(columns=COLUMNS, rows=_sample_rows(), title="Run View", on_title_change=_show).style(
            "height: 300px; width: 100%"
        )
        TitledRunTable(
            columns=COLUMNS,
            rows=_sample_rows(),
            title="Custom folder",
            on_title_change=_show,
            margin=12,
            background="#dfe8f1",
            title_font_size="18px",
        ).style("height: 300px; width: 100%")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tutorial-titledruntable", description="Run the pyoncatng TitledRunTable tutorial."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8080, help="Port to serve on (default: 8080).")
    parser.add_argument(
        "--native",
        action="store_true",
        help="Open in a native desktop window instead of a browser tab.",
    )
    return parser


def main() -> None:
    """Parse arguments (with shell completion) and start the NiceGUI server."""
    parser = _build_parser()
    argcomplete.autocomplete(parser)
    args = parser.parse_args()
    ui.run(
        host=args.host,
        port=args.port,
        native=args.native,
        reload=False,
        title="pyoncatng TitledRunTable",
    )


# ``ui.run`` must be reached at import time for NiceGUI's launcher; guard so the
# module can still be imported without starting a server.
if __name__ in {"__main__", "__mp_main__"}:
    main()
