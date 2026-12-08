Testing
=======

Running the Tests
-----------------

.. code-block:: bash

   pixi run test

Testing Without Signing In to ONCat
-----------------------------------

The tests never contact ONCat. Two fake agents stand in for ``pyoncat.ONCat``, and each has a fixture that wires it
in place of the real agent:

* ``FakeAgent`` (fixture ``fake_agent``) is scripted by the test: set ``run_result`` to the runs that ``Run.list``
  returns, or ``run_error`` to make it fail.
* ``RecordedAgent`` (fixture ``recorded_agent``) answers ``Run.list`` from recordings of real ONCat responses, kept
  in a directory of the application. This repository keeps its recordings in ``tests/data/oncat``. Each application
  defines the fixture with the directory it needs, as described in `Using the Recordings in an Application`_.

A test that needs realistic runs asks for the runs of an instrument and IPTS, as the widgets do:

.. code-block:: python

   from pathlib import Path

   from pyoncatng.core.records import RecordedAgent

   agent = RecordedAgent(Path(__file__).parent / "data" / "oncat")
   runs = agent.Run.list(
       facility="SNS",
       instrument="USANS",
       experiment="IPTS-24703",
       projection=["datafiles.raw.metadata.entry.title"],
       sort_direction="DESCENDING",
   )
   runs[0]["id"]  # the highest run number
   runs[0].get("datafiles.raw.metadata.entry.title")

The runs are ``pyoncat.ONCatObject`` instances. Each holds only the projected paths, plus ``id``, ``object``, and
``type``, as the real service returns them. A path that a run does not have gives ``None`` from ``get``. A path
that the recording does not hold raises ``ValueError``: a recording stores the projection it was made with, and only
those paths and the paths below them can be requested. The runs
are sorted by ``id`` according to ``sort_direction``. The arguments ``sort_by``, ``page_size``, and ``since_id`` are
not supported and raise ``TypeError``.

Missing Recordings
------------------

A request for an experiment without a recording raises an error that names the facility, instrument, and
experiment. The error is a ``pyoncat.NotFoundError``, so a mistyped IPTS fails the test instead of looking like an
experiment without runs. The same error is raised when the experiment is not written exactly as ``IPTS-<number>``,
for example the bare number ``24703``, because ONCat finds no runs for it. A widget that accepts a bare number must
add the prefix before it calls ``Run.list``.

The real service answers an unknown experiment with an empty list, and an unknown instrument or facility with
``pyoncat.NotFoundError``. To test how a widget handles an experiment without runs, create the agent with
``RecordedAgent(directory, on_missing="empty")``: a missing recording then returns an empty list.

Recording an Experiment
-----------------------

To add an experiment, sign in to ONCat and record it:

.. code-block:: bash

   pixi run record-oncat SNS USANS IPTS-24703

The task runs ``python -m pyoncatng.core.records --directory tests/data/oncat``. An application defines a task of
the same name that runs this command with its own directory, as described in `Using the Recordings in an
Application`_. The error for a missing recording names this task, so the task has to exist.

Write the experiment with its ``IPTS-`` prefix. A bare number such as ``24703`` is refused, so that it cannot be
taken for a run number.

The command prints a URL and a code for the sign-in, then fetches the metadata of each run, but no neutron event
data. It reports the number of runs and the size of the file. Recording an experiment again replaces its file. An
experiment without runs is refused, because ONCat also answers an unknown experiment with an empty list; add
``--allow-empty`` to record it anyway.

The recorder signs in with the ``oncat_url`` and ``client_id`` of the ``login.oncat`` section of
``~/.pyoncatng/configuration.ini``, the same settings as the login widget, so that a recording comes from the ONCat
server that the application uses. An application that needs other settings passes its own signed-in agent to
``main(argv, agent=...)``, which is importable from ``pyoncatng.core.records``.

By default the command records ``datafiles.raw.metadata``, which holds every processing variable of a run, and
``datafiles.raw.statistics``, which holds the first and last value of each log of a run. The command has no option
to record other paths. A script that needs them, for example a top-level field such as ``location`` that a widget
requests, calls ``record`` of ``pyoncatng.core.records`` with ``projection=[*DEFAULT_PROJECTION, "location"]``;
``DEFAULT_PROJECTION`` is a public name of the module and must not be changed in place. ONCat returns no statistics
for the runs of IPTS-24703, so their ``statistics`` section is empty.

A recording is a compressed JSON file in the directory that was given with ``--directory``. The recordings of this
repository are in ``tests/data/oncat``: about 1.2 MB for the 278 runs of IPTS-24703 and about 0.7 MB for the 104 runs
of IPTS-38077. Its name is a hash of the facility, instrument, and IPTS, so that the experiment is not obvious from a
directory listing. This hides the name only; it is not encryption. The name of a recording is computed with:

.. code-block:: python

   from pyoncatng.core.records import recording_name

   recording_name("SNS", "USANS", "IPTS-24703")

A recording holds the metadata and the statistics of the experiment but leaves out the neutron event data and
leaves out the ``user1``, ``user2``, ... metadata entries.
Record only experiments whose metadata may be published. Inspect a new recording for names, user IDs, and email
addresses before committing it.

A recording must not be larger than 8 MiB, which the ``check-added-large-files`` hook of ``pre-commit`` enforces.
Above about 3 MB, narrow the projection before committing, by calling ``record`` with a shorter ``projection``. Each version of a recording stays
in the git history, so do not record an experiment again without need.

What the Fake Does Not Simulate
-------------------------------

The recorded agent does not simulate authentication or token refresh, pagination, or sorting by anything other than
the run number. Use ``FakeAgent`` to script a failure such as an expired session.

Trying the Widgets Offline
--------------------------

The test application serves pages that use the recordings, so the widgets can be tried without signing in. Some pages
show sample data instead. Start it:

.. code-block:: bash

   pixi run python tests/nicegui_main.py

The application has no page at its root address, so the message ``http://127.0.0.1:8080/ not found`` in the output
(and a "not found" page if a browser opens there) is expected. Open one of these pages in a browser instead:

* ``http://localhost:8080/iptstable-recorded`` shows the runs of an experiment in a table.
* ``http://localhost:8080/iptsrungroupfrozentable-recorded`` shows the same runs grouped by title.
* ``http://localhost:8080/titledruntable`` shows a table of sample runs in a folder with an editable title.

Enter ``IPTS-24703`` or ``IPTS-38077`` in the ``IPTS:`` field and press Load. The widgets also accept the bare
number, for example ``24703``. An IPTS without a recording shows the message "Could not load runs for IPTS-...: No
recording for ...".

Using the Recordings in an Application
--------------------------------------

An application that reuses the widgets of ``pyoncatng`` imports the recording tooling from ``pyoncatng.core.records``
instead of copying it. The module serves tests and offline use, not production code. Its public names are
``FakeAgent``, ``RecordedAgent``, ``RecordingStore``, ``RecordingNotFoundError``, ``recording_name``,
``read_recording``, ``write_recording``, ``patch_build_agent``, and ``DEFAULT_PROJECTION``. The recordings stay in the
repository of the application, which records the experiments that it needs.

Define the ``recorded_agent`` fixture in the ``conftest.py`` of the application. ``patch_build_agent`` wires the agent
in place of the real one; it also keeps the arguments of ``build_agent`` in ``agent.built``, and the token getter, the
token setter, and the verification handler in the agent:

.. code-block:: python

   from pathlib import Path

   import pytest

   from pyoncatng.core.records import RecordedAgent, patch_build_agent

   RECORDINGS_DIRECTORY = Path(__file__).parent / "data" / "oncat"


   @pytest.fixture
   def recorded_agent(monkeypatch):
       return patch_build_agent(monkeypatch, RecordedAgent(RECORDINGS_DIRECTORY))

Define the task that records an experiment in the ``pyproject.toml`` of the application, with its own directory:

.. code-block:: toml

   [tool.pixi.tasks]
   record-oncat = { description = "Record the runs of an ONCat experiment for the tests", cmd = "python -m pyoncatng.core.records --directory tests/data/oncat" }

Then record an experiment with ``pixi run record-oncat SNS USANS IPTS-24703``.

The format of a recording is numbered. A newer ``pyoncatng`` reads the recordings of older formats, and a change of
the layout of a recording raises the number, so recordings made with an earlier version keep working after an
upgrade.
