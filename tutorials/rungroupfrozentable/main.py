"""ONCat grouped-run tutorial: browse runs grouped by title with RunGroupFrozenTable.

Run it with ``pixi run tutorial-rungroupfrozentable`` or
``python tutorials/rungroupfrozentable/main.py``. No ONCat sign-in is needed --
the page generates sample run data locally so you can try the widget:

* The table on the left shows **one row per group** of runs sharing a ``Title``, with
  the group's smallest (``First``) and largest (``Last``) run ID and its ``Size``.
* **Select groups** -- click a row to select it, **Ctrl/Cmd + click** to toggle
  individual rows, and **Shift + click** to select a contiguous range.
* The run view on the right shows the runs of the selected groups, with the
  ``Title`` of each run's group. **Drag the separator** between the two tables to
  change their widths, and **drag the corner** at the bottom right of the widget to
  change its size.
* The caption lists the selected group indexes.
* **Click a header** to sort the groups ascending, and click it again for descending.
  The table opens sorted by ``Title``, descending.
* **Drag a column header** left/right to reorder columns, except ``Title``,
  which is locked to the leftmost position.

The selection is read out via ``RunGroupFrozenTable.on_selection_change``
(register a callback) and the async ``selected_group_indexes`` and
``selected_source_rows`` accessors. The widget shows the runs of the selection itself, in its run view.
"""

import argparse

import argcomplete
from nicegui import ui

from pyoncatng import by_pv
from pyoncatng.widgets.rungroupfrozentable import RunGroupFrozenTable

# Sample run titles, in acquisition order. Repeated titles form groups whose run
# IDs are not consecutive, because other measurements were taken in between.
_TITLES = [
    "Empty cell",
    "Sample A 25C",
    "Sample A 25C",
    "Sample B 25C",
    "Sample A 25C",
    "Sample B 25C",
    "Empty cell",
    "Sample B 40C",
    "Sample B 40C",
    "Sample A 25C",
]


def _sample_rows() -> list[dict]:
    """Build sample run rows standing in for what would be fetched from ONCat."""
    return [
        {
            "ID": 33200 + i,
            "Title": title,
            "Start Time": f"2023-01-01 {7 + i:02d}:00",
            "Total Counts": 250000 + 1000 * i,
        }
        for i, title in enumerate(_TITLES)
    ]


@ui.page("/")
def index() -> None:
    """The single tutorial page: the grouped table and the run view of the selected groups."""
    with ui.column().classes("q-pa-md").style("width: 100%; max-width: 1600px"):
        ui.label("pyoncatng RunGroupFrozenTable demo").classes("text-h5")
        ui.markdown(
            "Runs sharing a **Title** are grouped into one row. **Click** a row to select "
            "it, **Ctrl/Cmd + click** to toggle rows, and **Shift + click** to select a "
            "range. The runs of the selected groups appear in the run view on the right."
        )
        groups = RunGroupFrozenTable(
            rows=_sample_rows(), grouping_function=by_pv("Title"), group_column="Title", show_runview=True
        ).style("height: 380px; resize: both; overflow: auto")

        selection_label = ui.label("No groups selected.").classes("text-caption")

        # Read the selection through the widget's public API: register a callback
        # with on_selection_change, then await the group accessors.
        async def _show_selection() -> None:
            indexes = await groups.selected_group_indexes()
            selection_label.set_text(
                "Selected group index(es): " + ", ".join(str(index) for index in indexes)
                if indexes
                else "No groups selected."
            )

        groups.on_selection_change(_show_selection)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tutorial-rungroupfrozentable",
        description="Run the pyoncatng RunGroupFrozenTable tutorial.",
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
        title="pyoncatng RunGroupFrozenTable",
    )


# ``ui.run`` must be reached at import time for NiceGUI's launcher; guard so the
# module can still be imported without starting a server.
if __name__ in {"__main__", "__mp_main__"}:
    main()
