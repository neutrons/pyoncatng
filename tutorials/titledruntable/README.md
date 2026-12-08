# TitledRunTable tutorial

Demonstrates the [`TitledRunTable`](../../src/pyoncatng/widgets/titledruntable.py)
widget: a [`RunTable`](../../src/pyoncatng/widgets/runtable.py) in a folder-shaped
container whose title you edit in place. The title tells the user what the table
is for. No ONCat sign-in is required — the page generates sample run data locally
so you can focus on the widget's behavior.

## Prerequisites

- The project's pixi environment (`pixi install`).

## Run it

```console
pixi run tutorial-titledruntable
```

or directly, with options:

```console
python tutorials/titledruntable/main.py --port 8080   # change the port
python tutorials/titledruntable/main.py --native      # native desktop window
```

Then open the printed URL (default <http://127.0.0.1:8080>).

## What to try

1. **Edit a title** — click it, type, and press **Enter** or click elsewhere to
   keep it. The caption under the heading shows each title that the application
   is told about, through `on_title_change`.
2. **Cancel an edit** — press **Escape** to return to the title that the edit
   started from.
3. **Empty title** — delete all the text. The tab shows a grey "Title" until you
   type one, and the title is empty.
4. **Long title** — type a title that is longer than the folder. It ends with
   "..." when it does not fit, and pointing at it shows it in full.
5. **Appearance** — the second folder, "Custom folder", passes `margin`, `background` and
   `title_font_size` to the constructor. The table inside works as a
   `RunTable`: select rows, drag columns and sort.

## Notes

- `TitledRunTable.table` is the inner `RunTable`, and `TitledRunTable.title`
  reads and sets the title. Spaces around a title are removed.
- In `RunGroupFrozenTable` and `IPTSRunGroupFrozenTable`, two of these folders
  are titled "Group View" and "Run View" by default.
