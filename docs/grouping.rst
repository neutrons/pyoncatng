=============
Grouping Runs
=============

Purpose
=======

An experiment often has runs the user wants to group according to one (or more) processing variables (PV).
The :doc:`grouped run tables <widgets>` show **one row per group** of related runs
instead of one row per run. Each row shows the key of the group, the smallest and
largest run number in the group (``First`` and ``Last``), and the number of runs
(``Size``), unless you choose other :ref:`summary columns <summary-columns>`. You select
groups, and the application then works with all the runs of the selected groups.

The application decides which runs belong together when it creates the table.
Two arguments describe the grouping:

``grouping_function``
   A function that receives one run and returns the key of its group. Runs with
   the same key form one group.

``group_column``
   The name of the leftmost column, which shows the key of each group.

Grouping by a Processing Variable
=================================

To group the runs by the value of one processing variable, such as the title,
use ``by_pv``. It builds the grouping function for you.
In the example below, the table groups the runs by the value of the ``Title`` PV.

.. code-block:: python

   from pyoncatng import by_pv
   from pyoncatng.widgets.iptsrungroupfrozentable import IPTSRunGroupFrozenTable

   IPTSRunGroupFrozenTable(agent=login.agent, grouping_function=by_pv("Title"), group_column="Title")

The value of the variable is the key, exactly as it is: capital letters and
spaces make a difference, and a number stays a number. This is what ``by_pv``
returns for a run:

.. testcode::

   from pyoncatng import by_pv

   group_key = by_pv("Title")
   print(repr(group_key({"ID": 1, "Title": "Sample A 25C"})))
   print(repr(group_key({"ID": 2, "Title": None})))

.. testoutput::

   'Sample A 25C'
   None

If the name does not match a column of the table, for example ``by_pv("Subject")``
for a table that has no ``Subject`` column, the table cannot group the runs.
The IPTS table reports this in a message area just
below the table widget, the first time you click **Load**, and names the row that failed.

Grouping by a Computed Value
============================

A grouping function can compute the key from the run in any way. It receives the
dictionary of the run and returns the key. In the IPTS table, the dictionary
holds ``ID`` and one entry per processing variable. In ``RunGroupFrozenTable``,
it is the run dictionary that you passed in ``rows``. It does not hold ``First``, ``Last``, or
``Size``, which the table computes for each group. This function groups the runs by the first word of the title, so that
``Sample X 25C`` and ``Sample X 50C`` fall in one group called ``Sample``:

.. code-block:: python

   IPTSRunGroupFrozenTable(
       agent=login.agent,
       grouping_function=lambda row: (row["Title"] or "").split(" ")[0],
       group_column="Sample",
   )

A run can have no value for a variable. The title is then ``None``, and the
function above handles it with ``or ""``, which puts such runs in the group
whose key is the empty text, separate from the group whose key is ``None``.
The same function written as a regular function can be tried without a table:

.. testcode::

   def first_word(row):
       return (row["Title"] or "").split(" ")[0]

   print(repr(first_word({"ID": 1, "Title": "Sample X 25C"})))
   print(repr(first_word({"ID": 2, "Title": None})))

.. testoutput::

   'Sample'
   ''

The Group Column and Group Keys
===============================

``group_column`` is the header of the column that shows the value returned by the grouping function, for instance, ``"Title"``.
It can be any text, and it does not have to match the variable that
the function reads. For instance, ``by_pv("Title")`` with ``group_column="Sample"`` is accepted,
and the column storing the titles is then headed ``Sample``. It cannot be the label of one of the
:ref:`summary columns <summary-columns>` (``First``, ``Last``, and ``Size`` by default), or ``_group_index``,
which the table uses itself. The IPTS table does not accept ``ID`` either.

The table also offers ``group_keys``, the key of each group in the order of the
rows. ``group_keys[i]`` is the value in the first cell of row ``i``, so you can
name the selected groups without calling the function again:

.. code-block:: python

   names = [table.group_keys[index] for index in await table.selected_group_indexes()]

.. _summary-columns:

Summary Columns
===============

By default, the columns that follow the group column are ``First``, ``Last``, and ``Size``. The
``summary_columns`` argument of the grouped run tables changes them. It is a sequence of
``(label, function)`` pairs, one per column, in display order:

``label``
   The header of the column. It must be unique, not empty, and different from ``group_column`` and ``_group_index``.

``function``
   A function that receives the rows of **one group** and returns the value to show. The cell keeps the type of
   the value, so ``First``, ``Last``, and ``Size`` hold integers. A value of ``None`` gives a blank cell, as in
   the group column. A list, a mapping, or another value that the table cannot show also gives a blank cell
   and a log record. The function must not modify the rows that it receives, which are your dictionaries.

The default is the constant ``DEFAULT_SUMMARY_COLUMNS``:

.. code-block:: python

   from pyoncatng import DEFAULT_SUMMARY_COLUMNS, max_id, min_id

   DEFAULT_SUMMARY_COLUMNS == (("First", min_id()), ("Last", max_id()), ("Size", len))

The functions it contains are:

``min_id()`` and ``max_id()``
   The smallest and largest run number in the group.

``len``
   The number of runs in the group.

``value_of_first(key)``
   The value of ``key`` in the run with the smallest run number of the group. The ``KeyError`` that it raises
   when that run has no such key is reported like any other failure (see below).

``min_id``, ``max_id``, and ``value_of_first`` read the run number from the key ``"ID"``. If the table
uses another ``run_idkey``, pass it to them, for example ``min_id("RunNumber")``. A table rejects columns that
read another key than its own. The IPTS table always uses ``"ID"``.

To show only the group column, pass an empty sequence. Selection works as with any other table:

.. code-block:: python

   table = RunGroupFrozenTable(rows=rows, grouping_function=by_pv("Title"), group_column="Title", summary_columns=())

To add a column with a value taken from the runs, for example the title of the first run of each group, add a pair.
This table keeps the default columns and adds one:

.. code-block:: python

   from pyoncatng import DEFAULT_SUMMARY_COLUMNS, value_of_first

   table = IPTSRunGroupFrozenTable(
       agent=login.agent,
       grouping_function=by_pv("Start Time"),
       group_column="Start Time",
       summary_columns=(*DEFAULT_SUMMARY_COLUMNS, ("Sequence title", value_of_first("Title"))),
   )

A function that fails does not stop the table. The cell stays empty, with no mark, and the problem is written to the
``"PYONCATNG"`` logger, which the application configures. One record is written for each failed cell.

Blank Groups
============

A blank cell in the leftmost column means that the runs of that group have **no
value**. A key that is ``None`` or ``NaN`` gives such a group, and all these runs
form one group. A key that cannot serve as a key, such as a list or a
dictionary, is logged once and joins the same group. The empty text is a
different key: it forms its own group, which also looks blank. The number ``1``
and the text ``"1"`` are different keys as well, so they form separate groups.
