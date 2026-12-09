# Widgets

Reusable NiceGUI widgets provided by `pyoncatng`. Each widget can be dropped into
any NiceGUI page; see the [Tutorials](tutorials.md) for runnable examples.

## OncatLogin

### Using the widget

```{figure} media/login-widget-overview.png
:alt: ONCat login widget in row and column orientations, disconnected and connected states, plus sign-in dialog
:width: 100%

The login widget with its buttons side by side or stacked, in the disconnected
(empty circle) and connected (green circle) states, and the sign-in dialog.
```

The login card signs you in to ONCat through your browser; it has no username
or password fields.

1. Click **Connect**. A dialog shows a link and a one-time code.
2. Open the link, sign in with your ONCat credentials, and approve the request.
   Enter the code if you are asked for it.
3. The circle turns green when you are connected. Hover over the circle to see
   the connection status in words.

Click **Log out** to end the session; the circle becomes an empty ring again. A
yellow circle means that a sign-in, status check, or log-out is in progress.
Errors appear as short messages at the edge of the page. Your session is
remembered by the browser, so you usually stay signed in when you open the page
again.

### Implementation Details

`OncatLogin` drives the OAuth 2.0 Device Authorization Grant. Supply either an
explicit `client_id` or a `key`, which looks up the client ID as `<key>_id` in
the `[login.oncat]` section of the configuration file. Arrange the
**Connect** and **Log out** buttons with `orientation="row"` (side by side, the
default) or `orientation="column"` (stacked).

Once connected, the authenticated `pyoncat.ONCat` agent is available as
`agent`, for example to pass to [`IPTSTable`](#ipts-run-table). Check the state
with `is_connected`, or register a callback with `on_connection_change`, which
receives `True` or `False`. The token is stored per browser in
`app.storage.user`, so set a `storage_secret` in `ui.run` to keep sessions
across restarts; without one the widget still works but does not persist the
token. See the [login tutorial](tutorials.md) for a runnable example.

```{eval-rst}
.. autoclass:: pyoncatng.widgets.login.OncatLogin
   :members:
```

## Run Table

### Using the table

```{figure} media/runtable.png
:alt: RunTable widget showing one row per run and one column per processing variable
:width: 100%

The run table, with one row per run and one column per processing variable
(here `run_number`, `run_title`, `start_time`, `duration`, `counts`, and
`LambdaRequest`).
```

The run table lists runs, one per row, with one column per run property.

Select runs by clicking: click a row to select it, `Ctrl`/`Cmd` + click to add
or remove individual rows, and `Shift` + click to select a contiguous range. The
application then uses the selected runs.

Click a column header to sort the rows by that column in ascending order, and
click it again for descending order. One column sorts at a time. A column whose
values are all numbers sorts by value, a column whose values are all dates and
times sorts by time (see below), and any other column sorts as text, with upper
case before lower case, so `10` comes before `9` and `B` comes before `a`. Empty
cells come last in both directions. A new table opens sorted by the leftmost column
in descending order, and loading new rows clears any sort that you chose. A
column whose cells hold lists or other nested values is not meant for sorting,
and its order is not specified.

A column whose non-empty values are all dates and times with a time zone, such as
`2026-10-18T12:30:47.880349-05:00`, shows them in the time zone of your browser,
without the seconds, and sorts them by time. A browser in New York shows that
example as `2026-10-18 01:30 PM` (Eastern daylight time), and a browser in Chicago
shows it as `2026-10-18 12:30 PM`. The column is wide enough to show the whole
value. Empty cells are ignored when the table decides how to show the column, and
come last when sorting. A value that is not a real date, such as
`2026-02-30T10:00:00Z`, is shown as written and comes last, like an empty cell. A
column with any other non-empty value, or with dates and times without a time zone,
is shown and sorted as text. Viewers in different time
zones see different times for the same run.

Columns can be reordered by dragging their headers, except the leftmost column
(the run number, by default), which stays in place. Cells cannot be edited, and
rows cannot be dragged.

### Implementation Details

`RunTable` is a `ui.aggrid` subclass. Fetching the data from ONCat is out of
scope for the widget: a caller builds the ordered list of column names and the
rows (a list of per-run dicts keyed by processing-variable name) and passes
them to the constructor. The column name, header label, and row-dict key are
all the same string. Each row is a flat dict, so a column name that contains a
dot, such as `motor.readX`, is a plain key of the row, not a path into nested
data. The `key_column` (`run_number` by default) is locked to
the leftmost position and must be one of the columns. `set_rows` replaces the
displayed rows, clears the selection and any sort that the user chose, and shows
the rows by decreasing value of `key_column`; the rows that you pass are never
reordered. A value counts as a number when it is a number other than a `bool`,
including NumPy numbers and `Decimal`, and as empty when it is `None`, `NaN`, an
infinite value, or text with only whitespace. A value counts as a date and time
when it has the form `YYYY-MM-DDTHH:mm[:ss[.fraction]]` followed by `Z` or an
offset such as `-05:00`; the `T` and the colon in the offset are required. Only
the display changes: `rows`, the rows of the grid, and the selected rows keep
the strings that you passed. A `valueFormatter` or `:valueFormatter` that you set
on a column definition takes precedence over the one that the table adds, and the
table then leaves the `minWidth` of the column alone too, until `set_columns`
replaces the column definitions and drops the formatter. On an existing table, a
plain `valueFormatter` that you set takes effect when `set_rows` runs next. Otherwise the table sets `minWidth`
of a column of timestamps to 180 pixels, unless the definition already has one.

React to the selection by registering a callback with `on_selection_change` and
reading the selected rows with the inherited async `get_selected_rows` (see the
[RunTable tutorial](tutorials.md) for a runnable version):

```python
table = RunTable(columns=columns, rows=rows)

async def on_change() -> None:
    selected = await table.get_selected_rows()
    print("selected run numbers:", [row["run_number"] for row in selected])

table.on_selection_change(on_change)
```

Call the async `clear_selection()` to deselect every row, for example from a
button. The callbacks registered with `on_selection_change` run afterwards.

```{eval-rst}
.. autoclass:: pyoncatng.widgets.runtable.RunTable
   :members:
```

## Titled Run Table

### Using the Table

```{figure} media/titledRunTable.png
:alt: TitledRunTable widget showing a run table in a folder whose tab holds the title "Run View"
:width: 100%

The titled run table: a [run table](#run-table) in a folder whose tab holds the
title, here "Run View".
```

The titled run table is a [run table](#run-table) in a folder. The tab of the
folder holds a title that says what the table is for. The table inside behaves
as described for the run table: you select, sort, and reorder its columns in
the same way.

Click the title to edit it. Press `Enter`, or click elsewhere, to keep the new
title, and press `Escape` to cancel the edit and restore the previous title.
Spaces before and after the title are removed. The title may be empty, in which
case the tab shows a grey "Title" until you type one. The tab grows with the
title. A title that does not fit in the width of the folder ends with "...".
Pointing at the title shows it in full, except while you edit it. Where the
browser does not support sizing a field to its text, such as Firefox, the tab
keeps a fixed width instead of growing with the title.

### Implementation Details

`TitledRunTable` is a `ui.column` that holds a `RunTable`, which is available
as the read-only property `table`. Use `table` for the selection and the rows,
as for any run table. The widget does not forward the methods of the table.

The constructor takes the arguments of `RunTable` (`columns`, `rows`, and
`key_column`) and these:

| Argument | Default | Meaning |
|---|---|---|
| `title` | `"Table"` | The title in the tab. It must be a string, or `TypeError` is raised. |
| `on_title_change` | `None` | Called with the new title, a plain string, when the title changes. It may be a function or an `async` function. |
| `margin` | `"6px"` | Gap between the edge of the folder and the table, as a CSS length. An `int` is a number of pixels. |
| `background` | `"#e4e7ec"` | Colour of the folder, as a CSS colour. |
| `title_font_size` | `"16px"` | Size of the bold title, as a CSS length. An `int` is a number of pixels. |

The property `title` returns the current title, and assigning a string to it
changes the title. `on_title_change` runs only when the new title differs from
the current one, whether the user or the application changed it. The margin,
the colour, and the size of the title are set when the widget is created and
cannot be changed afterwards.

```python
folder = TitledRunTable(
    columns=columns,
    rows=rows,
    title="Run View",
    on_title_change=lambda title: print("new title:", title),
)
folder.table.on_selection_change(on_change)
```

```{eval-rst}
.. autoclass:: pyoncatng.widgets.titledruntable.TitledRunTable
   :members:
```

## IPTS Run Table

### Using the table

```{figure} media/iptstable.png
:alt: IPTSTable widget showing an IPTS input, a Load button, and a run table with ID, Title, Start Time, and Total Counts columns
:width: 100%

The IPTS run table showing the runs of IPTS-24703 on SNS / USANS, one row per
run.
```

The IPTS run table lists the runs of one experiment. Type the experiment's IPTS
number, either as a bare number such as `24703` or as `IPTS-24703`, and click
**Load** or press `Enter`. The table then shows one row per run, sorted by the
run `ID` in the leftmost column with the most recent run first.

The field suggests the IPTS number that you loaded last as its grey placeholder text.
The field shows no suggestion before you have loaded one. The number is remembered per
browser after every successful **Load**, including a **Load** that finds no runs,
and the placeholder shows it the next time you open the page. Enter the
number as digits, for example `1234`, `IPTS-1234`, or `ipts-1234`; any other
text shows a message and changes nothing. The browser keeps the number only
if the application sets a `storage_secret` in `ui.run`.

You must be signed in to ONCat first, usually with the [login card](#oncatlogin)
on the same page. If the runs cannot be loaded, for example because you are not
signed in or the IPTS number does not exist, a message appears below the table.

Select, sort, reorder, and browse the rows as in the [run table](#run-table).

### Implementation Details

`IPTSTable` is a `ui.card` that composes an IPTS input and a **Load** button
over a [`RunTable`](#run-table). It fetches the experiment's runs from ONCat for
a fixed facility and instrument (`"SNS"` and `"USANS"` by default) and normalizes
a bare number such as `24703` to `IPTS-24703`. Pass `ipts_storage_key` to choose
the key under which the last loaded number is remembered; it defaults to
`"ipts_last"`, and widgets that use the same key share one number. The default columns are `ID`,
`Title`, `Start Time`, and `Total Counts`. The `ID` column is always first. Pass
ordered `(display label, ONCat metadata path)` pairs through
`processing_variables` to choose the remaining columns; for example:

```python
IPTSTable(
    agent=login.agent,
    processing_variables=[("Title", "datafiles.raw.metadata.entry.title")],
)
```

The authenticated agent is supplied by the caller — typically
`OncatLogin.agent` — so the widget does not create or manage the connection. The
agent may be disconnected when passed; problems (no live session, a non-existent
IPTS number, or a request failure) are reported in an inline message area below
the table. Blocking ONCat I/O runs off the event loop.

Rows are selectable just as in [`RunTable`](#run-table); `IPTSTable` exposes the
selection through its own `selected_rows()` (async) and `on_selection_change()`
methods, which delegate to the underlying table.

```{eval-rst}
.. autoclass:: pyoncatng.widgets.iptstable.IPTSTable
   :members:
```

## Grouped Run Table

### Using the table

```{figure} media/runGroupFrozenTable.png
:alt: RunGroupFrozenTable widget with a Group View folder on the left holding a table of groups with Title, First, Last, and Size columns, with the Sample A 25C group selected, and a Run View folder on the right listing that group's four runs
:width: 100%

The grouped run table from the tutorial, with runs grouped by title. The
selected group, `Sample A 25C`, holds four runs; the "Run View" folder to the
right of the "Group View" folder lists them.
```

The grouped run table summarizes a list of runs by showing **one row per group**
of related runs, for example all runs that share the same title. How the runs are
grouped is described in {doc}`Grouping Runs <grouping>`. Each row has these
columns:

- The group key, such as the run title. This column is always the leftmost one.
  A blank cell means that the runs of the group have no value.
- By default, `First` and `Last` — the smallest and largest run numbers in the
  group. The runs in a group are not necessarily consecutive, so the group does
  not contain every run number between `First` and `Last`.
- By default, `Size` — the number of runs in the group.

The application can replace these columns with
{ref}`other summary columns <summary-columns>`.

Select groups to work with their runs: click a row to select it, `Ctrl`/`Cmd` +
click to add or remove individual rows, and `Shift` + click to select a
contiguous range. The application then uses the runs of the selected groups;
the run view, described below, lists them.

Each table is in a folder with a title, "Group View" for the groups and "Run
View" for the run view by default. Click a title to rename it, as in the
[titled run table](#titled-run-table): press `Enter` to keep the new title and
`Escape` to cancel the edit. The application can choose the titles that the
folders start with and read the titles that you chose.

Click a column header to sort the groups as in the [run table](#run-table). The
table opens sorted by the leftmost column, the group key, in descending order,
with blank keys last. Columns other than the leftmost one can be reordered by
dragging their headers. The table's contents are fixed: cells cannot be edited,
and rows cannot be dragged.

### Run View

To the right of the groups, in the "Run View" folder, the run view lists the runs of
the selected groups. It is empty while no group is selected, and it follows every change of the selection.
Its first column is the run number, locked to the left, and its second column is
the group key of each run, so that you can tell which group a run belongs to, even
when you select several groups. The other columns are the values of the runs. Click
a header to sort the runs, which the run view otherwise shows by decreasing run
number; the next change of the selection restores that order. A row of the run view
can be highlighted, but doing so changes nothing. Drag the separator between the
two folders to change their widths.

The application controls the run view when it creates the table:

- `show_runview` is `True` by default. With `False`, the whole "Run View" folder,
  with its title, is hidden. The "Group View" folder keeps its width, the space of
  the run view stays empty, and the separator is hidden. Set the attribute
  `show_runview` to hide or show the run view later; showing it again gives back the
  separator and the title that the folder had.
- `runview_columns` is the list of the columns that follow the run number, in display
  order. By default the run view shows every value of the runs. The column of the
  group key always comes first, whether or not the list names it. A column with a
  value that cannot be shown, such as a list, is left out, and one error message per
  column goes to the `PYONCATNG` log. Reading `runview_columns` returns the columns
  that are shown, and assigning a new list updates the run view.

The run view reads the values of the runs when the selection changes, so a value that
the application uses in a grouping or summary function, or that appears in a column
of the run view, must not be changed after the table is created.

### Implementation Details

`RunGroupFrozenTable` groups run dictionaries with a grouping function and shows
one row per group, where [`RunTable`](#run-table) shows one row per run. Unlike `RunTable`,
its data cannot be replaced after it is created: it is a `ui.card` that holds two
[`TitledRunTable`](#titled-run-table) folders, each wrapping a `RunTable`, and it does
not expose the methods that replace the table's data
(such as `set_rows()`, `options`, or `run_grid_method()`). The wrapped tables
keep every `RunTable` interaction rule: read-only cells, a locked first column,
movable remaining columns, sortable columns, no row dragging, and multi-row
selection. The name refers to the data: the order and the number of the rows,
the groups, and the cells never change, although you can add keys to the run
dictionaries and sort and reorder the displayed rows. The selection
returns the same groups whatever the displayed order.

```python
from pyoncatng import by_pv

rows = [
    {"ID": 123, "Title": "A"},
    {"ID": 124, "Title": "A"},
    {"ID": "125", "Title": "B"},
    {"ID": 129, "Title": "A"},
]
table = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title")
table.groups  # ((0, 1, 3), (2,))
table.group_keys  # ("A", "B")
```

Constructor arguments:

- `rows` — a non-empty sequence of run dictionaries. Each must contain
  `run_idkey`.
- `grouping_function` — a function that receives the dictionary of one
  run and returns the key of its group. It is called once per run. Rows with
  equal keys form one group; comparison is exact, with no whitespace or case
  normalization. A key keeps the type that the function returns, so a number
  stays a number. A key that is `None` or `NaN` joins the group whose key is
  `None`, shown with a blank cell. So does a list, tuple, dictionary, or other
  value that cannot serve as a key, and the table logs it. The empty string is a
  different key and forms its own group, which also looks blank.
  `by_pv(name)` builds the function that groups by the value of one key. The
  function must not modify the dictionary that it receives, which is yours.
- `group_column` — the name of the leftmost column, which shows the key of each
  group. It must be a non-empty string that is not the label of a summary column,
  or `_group_index`.
- `run_idkey` — the run-dict key holding the run ID. Defaults to `"ID"`. Values
  must be `int`, or `str` values that `int()` accepts; `str` values are cast to
  `int`.
- `summary_columns` — the `(label, function)` pairs of the columns that follow
  the group column; see {ref}`Summary Columns <summary-columns>`. Defaults to
  `DEFAULT_SUMMARY_COLUMNS`, the `First`, `Last`, and `Size` columns. `None` is
  not accepted. A function must not modify the rows that it receives, which are
  your dictionaries.
- `group_title` and `run_title` — the titles that the "Group View" and "Run View"
  folders start with. They default to `"Group View"` and `"Run View"`, are stripped
  of surrounding whitespace, and may be empty. A value that is not a string raises
  `TypeError`. The read-only properties `group_title` and `run_title` return the
  current titles, including an edit by the user. `RunGroupFrozenTable.empty()` takes
  the same two arguments.

The constructor raises `ValueError` if `rows` is empty, `grouping_function` is not
callable or fails for a run (the message names the run), `group_column` or
`summary_columns` is invalid, or a run ID is missing or cannot be converted to
`int`.

`rows` is a tuple that holds the input run dictionaries themselves, not
copies. The tuple is a snapshot of the sequence that was passed, so appending,
removing, or reordering the caller's list afterwards has no effect, and the
indexes in `groups` keep identifying the same runs. The widget never modifies
the dictionaries. You may add keys to them, and the new keys appear in `rows`,
`rows_for_group()`, and `selected_source_rows()`. Nested values are shared with
you as well. The group keys and the summary cells are computed once, when the
table is created, so do not change a value that the grouping function or a
summary function reads. `groups` is a `tuple[tuple[int, ...], ...]`: one
tuple of ascending indexes into `rows` per group, ordered by the first
occurrence of the group's key, whatever order the table displays. `group_keys`
is a tuple with the key of each group, aligned with `groups`: it is the value in
the first cell of the group's row, with the type that the grouping function
returned. `rows`, `groups`,
`group_keys`, `grouping_function`, `group_column`, `run_idkey`, and
`summary_columns` are read-only properties.

A summary cell keeps the value that its function returns, so `First`, `Last`, and
`Size` are integers. A cell whose function fails, or returns a list or another
value that the grid cannot show, is empty. The table does not mark it. Each such
cell writes one error record to the `"PYONCATNG"` logger, which the application
configures.

The visible columns are the group column followed by the summary columns,
`[group_column, "First", "Last", "Size"]` by default. Each grid row also carries an
internal `"_group_index"` field. It is hidden and is not a column.

Register a callback with `on_selection_change` and read the selection with the
async accessors `selected_group_indexes()`, `selected_groups()`, and
`selected_source_rows()`; `rows_for_group(group_index)` returns the rows of any
one group (see the [RunGroupFrozenTable tutorial](tutorials.md) for a runnable
version):

```python
async def on_change() -> None:
    print("selected groups:", await table.selected_group_indexes())
    print("selected run IDs:", [row["ID"] for row in await table.selected_source_rows()])

table.on_selection_change(on_change)
```

Call the async `clear_selection()` to deselect every group, for example from a
button. The callbacks registered with `on_selection_change` run afterwards.

```{eval-rst}
.. autoclass:: pyoncatng.widgets.rungroupfrozentable.RunGroupFrozenTable
   :members:
```

## IPTS Grouped Run Table

### Using the table

```{figure} media/iptsRunGroupFrozenTable.png
:alt: IPTSRunGroupFrozenTable widget with an IPTS input, a Load button, a Group View folder on the left holding a table of run groups with Title, First, Last, and Size columns, with one group selected, and a Run View folder on the right listing the three runs of that group
:width: 100%

The IPTS grouped run table from the tutorial, showing the runs of IPTS-24703
on SNS / USANS grouped by title. The selected group, `Align:Rheo Empty Instrument`,
holds three runs; the "Run View" folder to the right of the "Group View" folder
lists all three, with their start times in local time.
```

The IPTS grouped run table loads the runs of one experiment and shows them
grouped, one row per group. Type the experiment's IPTS number, either as a bare
number such as `24703` or as `IPTS-24703`, and click **Load** or press `Enter`.
Runs that have the same group key, for example the same title, form one group.
The application chooses the grouping when it creates the widget, either by the
value of one variable or by a value computed from the run; see
{doc}`Grouping Runs <grouping>`. Runs that have no value for the variable form
one group whose leftmost cell is blank. The table opens with the groups sorted by
their key in descending order, with blank keys last; click a column header to sort
them differently.

The columns are those of the [grouped run table](#grouped-run-table): the
group key in the leftmost column, then `First`, `Last`, and `Size`. Select
groups by clicking a row, `Ctrl`/`Cmd` + click to add or remove individual rows,
`Shift` + click to select a contiguous range, or `Space` to add or remove the row
that has the keyboard focus. Move the focus with the arrow keys.

The runs of the selected groups appear in the "Run View" folder to the right of the
"Group View" folder, as in the [grouped run table](#run-view). Its columns are the
run number, the group key, and the variables that the application asks for, in their
order, and they are shown before the first **Load** as well. Pass `show_runview=False`
when you create the widget to show only the groups. Every **Load** returns the
separator between the tables to its initial position.

Click the title of a folder to rename it, as in the grouped run table. A title that
you chose is kept by every **Load**.

Every **Load** of an IPTS number replaces the table and clears the selection and
any sort that you chose, including a reload of the same IPTS. The application
is told that the selection changed, so what it shows for the selected groups is
cleared too. If the IPTS
field is empty, **Load** only shows a message and leaves the table and the
selection as they are.

To deselect every group of the current table, for example from a **Clear
Selection** button, call the async `clear_selection()`. It acts on the table
that the latest **Load** created, and it does nothing when no group is selected.
The callbacks registered with `on_selection_change` run afterwards, as they do
for a change made by the user.

You must be signed in to ONCat first, usually with the [login card](#oncatlogin)
on the same page. If the runs cannot be loaded, for example because you are not
signed in or the IPTS number does not exist, a message appears below an empty
table. The same happens if the IPTS has no runs.

The IPTS field suggests the IPTS number that you loaded last as its grey placeholder text.
The field shows no suggestion before you have loaded one. The number is remembered per
browser after every successful **Load**, including a **Load** that finds no runs,
and the placeholder shows it the next time you open the page. Enter the
number as digits, for example `1234`, `IPTS-1234`, or `ipts-1234`; any other
text shows a message and changes nothing. The browser keeps the number only
if the application sets a `storage_secret` in `ui.run`.

### Implementation Details

`IPTSRunGroupFrozenTable` is a `ui.card` that composes an IPTS input and a
**Load** button with a [`RunGroupFrozenTable`](#grouped-run-table), as
[`IPTSTable`](#ipts-run-table) composes them with a `RunTable`. Each **Load**
fetches the complete run list of the experiment and replaces the inner
`RunGroupFrozenTable` with a new instance. The inner table is never changed, and
it is not public. The helpers of `IPTSTable` (`build_projection` and
`rows_from_runs`) are reused as they are, so the facility,
the instrument, the sort order, and the messages match `IPTSTable`.

Constructor arguments:

- `agent` — the authenticated ONCat agent, typically `OncatLogin.agent`. It may
  be disconnected when passed.
- `grouping_function` — a function that receives the dictionary of one
  run, with `ID` and the labels of `processing_variables` as keys, and returns
  the key of its group; for example `by_pv("Title")`. See
  [`RunGroupFrozenTable`](#grouped-run-table) for how the keys are handled.
- `group_column` — the name of the leftmost column, which shows the key of each
  group. `ID` is reserved and cannot be used because it is the run identifier,
  and neither can the label of a summary column or `_group_index`.
- `facility` and `instrument` — default to `"SNS"` and `"USANS"`.
- `processing_variables` — ordered `(display label, ONCat metadata path)` pairs,
  as in `IPTSTable`. The default labels are `Title`, `Start Time`, and
  `Total Counts`.
- `group_title` and `run_title` — the titles that the two folders start with, as in
  the [grouped run table](#grouped-run-table). They default to `"Group View"` and
  `"Run View"`. Every **Load** passes the current titles, including an edit by the
  user, to the new inner table. The read-only properties `group_title` and
  `run_title` return them.
- `ipts_storage_key` — the key under which the last loaded IPTS number is
  remembered, as in `IPTSTable`. Defaults to `"ipts_last"`.
- `summary_columns` — the `(label, function)` pairs of the columns that follow
  the group column; see {ref}`Summary Columns <summary-columns>`. Defaults to
  `DEFAULT_SUMMARY_COLUMNS`. A summary cell that could not be computed is empty,
  and the problem is written to the `"PYONCATNG"` logger, not to the message area.

The constructor raises `ValueError` if `processing_variables` is malformed,
contains the label `ID` or a repeated label, `grouping_function` is not callable,
`group_column` is empty or a reserved name, or `summary_columns` is invalid. It
raises `TypeError` if `group_title` or `run_title` is not a string. An
error in the grouping function, such as a mistyped label in `by_pv`, is not detected at construction: the first **Load**
reports it in the message area, naming the row that failed. All
arguments are fixed for the lifetime of the widget, except that the user can
edit the titles.

The widget stores only what must outlive one inner table: the callbacks
registered with `on_selection_change`. It registers them again on each new inner
table, and the live selection stays in the grid. After every **Load** of an IPTS
number, it also calls each callback with a selection-changed event, because the
new table has no selection. A callback that takes no arguments is called without
them. Otherwise it receives an event whose `sender` is the widget. This holds for
every event, whether the user changed the selection or a **Load** cleared it, so
the inner table is never passed to a callback. After a **Load**, `args` is empty;
for a change made by the user, `args` holds the arguments that the grid sent.

The members that read the table always use the current inner table. They have the
names and meanings of `RunGroupFrozenTable`: the properties `rows`, `groups`,
`group_keys`, `grouping_function`, and `group_column`, the async methods
`selected_group_indexes()`, `selected_groups()`, `selected_source_rows()` and
`clear_selection()`, and the method `rows_for_group()`. Here `rows` holds one
dictionary per run, keyed by the display labels and `ID`. Keys that you add to
them stay visible until the next **Load**, which creates new rows.

Group indexes and row indexes are valid only until the next **Load**, because new
runs move existing rows and groups.

```python
from pyoncatng import by_pv

table = IPTSRunGroupFrozenTable(agent=login.agent, grouping_function=by_pv("Title"), group_column="Title")

async def on_change() -> None:
    print("selected groups:", await table.selected_group_indexes())
    print("selected run IDs:", [row["ID"] for row in await table.selected_source_rows()])

table.on_selection_change(on_change)
```

See the [IPTSRunGroupFrozenTable tutorial](tutorials.md) for a runnable version.

```{eval-rst}
.. autoclass:: pyoncatng.widgets.iptsrungroupfrozentable.IPTSRunGroupFrozenTable
   :members:
```
