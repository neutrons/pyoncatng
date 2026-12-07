# RunGroupFrozenTable tutorial

Demonstrates the [`RunGroupFrozenTable`](../../src/pyoncatng/widgets/rungroupfrozentable.py)
widget: a read-only NiceGUI table that groups run dictionaries by a key (here
`Title`) and shows **one row per group**, with the columns `Title`, `First`,
`Last`, and `Size`. To its right, a **run view** lists the runs of the selected
groups. No ONCat sign-in is required — the page generates sample
run data locally so you can focus on the widget's behavior.

## Prerequisites
- The project's pixi environment (`pixi install`).

## Run it

```console
pixi run tutorial-rungroupfrozentable
```

or directly, with options:

```console
python tutorials/rungroupfrozentable/main.py --port 8080   # change the port
python tutorials/rungroupfrozentable/main.py --native      # native desktop window
```

Then open the printed URL (default <http://127.0.0.1:8080>).

## What to try

1. **Read the summary columns** — `First` and `Last` are the smallest and
   largest run IDs in a group, and `Size` is the number of runs in the group.
   Runs with the same title are not consecutive, so `First`–`Last` is not a
   range of the group's runs.
2. **Select groups** — click a row to select it, **Ctrl/Cmd + click** to toggle
   individual rows, and **Shift + click** to select a contiguous range. The
   caption lists the selected group indexes (from `selected_group_indexes`), and
   the run view on the right lists the runs of those groups, with the `Title` of
   each run's group in its second column.
3. **Resize the tables** — drag the separator between the group table and the
   run view to change their widths.
4. **Resize the widget** — drag the corner at the bottom right of the widget to
   change its width and height.
5. **Reorder columns** — drag a column header left or right. `Title` is locked
   to the leftmost position.
6. **Sort by a column** — click a column header to sort ascending, and click it
   again for descending. The table opens sorted by `Title`, descending.
7. **Cells are read-only** and **rows cannot be dragged**, as in `RunTable`.

## Notes

- The page creates the widget with `show_runview=True`, which is the default.
  Pass `show_runview=False` to show only the group table, and `runview_columns`
  to choose the columns of the run view.
- The order and the number of the rows, the groups, and the summary cells are
  fixed after the widget is created, and the widget does not expose methods that
  replace the table's data. Keys that the application adds to the run
  dictionaries remain visible through `rows`.
- Fetching data from ONCat is intentionally out of scope here. In a real
  application you would build the `rows` (a list of per-run dicts) from an
  ONCat query and pass them to `RunGroupFrozenTable(...)`.
