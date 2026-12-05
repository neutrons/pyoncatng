"""Recordings of ONCat responses, fake ONCat agents, and the command that creates the recordings.

This module serves tests and offline use, not production code. An application that reuses the pyoncatng widgets
imports it to test them without signing in to ONCat, and to record the experiments that it needs:

* ``RecordedAgent`` answers ``Run.list`` from recordings of real ONCat responses kept in a directory of the
  application, and ``FakeAgent`` is a scriptable agent. ``patch_build_agent`` wires either in place of the real agent.
* ``python -m pyoncatng.core.records --directory <directory> <facility> <instrument> IPTS-<number>`` signs in to
  ONCat and records the runs of one experiment.

A recording holds the runs of one experiment (one facility, instrument, and IPTS) as returned by ONCat. It is a
gzip-compressed JSON file. The file name is the truncated SHA-256 digest of the canonical request text, so that the
experiment is not obvious from a directory listing. This is obfuscation, not encryption: the name cannot be decoded,
but anyone can compute it for a candidate IPTS.
"""

import argparse
import copy
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
import types
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

import pyoncat

__all__ = [
    "DEFAULT_PROJECTION",
    "FakeAgent",
    "RecordedAgent",
    "RecordingNotFoundError",
    "RecordingStore",
    "patch_build_agent",
    "read_recording",
    "recording_name",
    "write_recording",
]

# --- Recordings: naming and file format ---

RECORDING_FORMAT = 2
_NAME_DIGEST_LENGTH = 32
_IPTS_PREFIX = re.compile(r"^IPTS[-_]?", re.IGNORECASE)
# The only experiment form that ONCat matches.
_EXPERIMENT = re.compile(r"IPTS-[0-9]+")
# Top-level keys that ONCat returns for every run, whatever the projection.
_ALWAYS_PROJECTED = ("id", "object", "type")
_SORT_DIRECTIONS = ("ASCENDING", "DESCENDING")


def _canonical_part(value: str, what: str) -> str:
    text = (value or "").strip().upper()
    if not text:
        raise ValueError(f"{what} must be a non-empty string, got {value!r}.")
    return text


def _canonical_experiment(experiment: str) -> str:
    number = _IPTS_PREFIX.sub("", (experiment or "").strip()).strip()
    if not number:
        raise ValueError(f"experiment must name an IPTS, got {experiment!r}.")
    return f"IPTS_{number.upper()}"


def recording_name(facility: str, instrument: str, experiment: str) -> str:
    """The file name of the recording of one experiment.

    ``experiment`` may be a bare number (``"24703"``) or carry the prefix (``"IPTS-24703"``, ``"ipts_24703"``).
    """
    text = "_".join(
        (
            _canonical_part(facility, "facility"),
            _canonical_part(instrument, "instrument"),
            _canonical_experiment(experiment),
        )
    )
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"{digest[:_NAME_DIGEST_LENGTH]}.json.gz"


def write_recording(
    path: Union[str, Path],
    runs: List[Dict[str, Any]],
    *,
    projection: Sequence[str],
    pyoncat_version: str,
    recorded_at: str,
) -> None:
    """Write ``runs`` (a list of run dictionaries) to ``path``.

    ``projection`` is the list of paths that the runs were requested with. The store uses it to refuse a request for
    a path that was not recorded. The output is deterministic: the gzip header carries neither a time stamp nor a file
    name.
    """
    document = {
        "format": RECORDING_FORMAT,
        "recorded_at": recorded_at,
        "pyoncat_version": pyoncat_version,
        "projection": list(projection),
        "runs": runs,
    }
    payload = json.dumps(document, separators=(",", ":")).encode("utf-8")
    # Write next to the destination, then replace it in one step, so that an interrupted write cannot leave a
    # truncated recording in place of a good one.
    path = Path(path)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".partial")
    try:
        with os.fdopen(descriptor, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as packed:
            packed.write(payload)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def read_recording(path: Union[str, Path]) -> Dict[str, Any]:
    """Read a recording written by :func:`write_recording`.

    A newer pyoncatng reads the recordings of older formats, and a change of the layout of a recording raises
    ``RECORDING_FORMAT``.

    Raises
    ------
    ValueError
        If the file does not have the supported ``format``.
    """
    with gzip.open(path, "rb") as packed:
        document = json.loads(packed.read().decode("utf-8"))
    # Raising RECORDING_FORMAT requires accepting the older numbers here, as the documentation promises.
    if document.get("format") != RECORDING_FORMAT:
        raise ValueError(f"Unsupported recording format {document.get('format')!r} in {path}.")
    return document


# --- Store: querying the recordings of a directory ---


class RecordingNotFoundError(pyoncat.NotFoundError):
    """Raised when there is no recording for the requested facility, instrument, and experiment."""


def _uncovered_paths(requested: Sequence[str], recorded: Sequence[str]) -> List[str]:
    """The requested paths that are neither one of the recorded paths nor below one of them."""
    return [
        path
        for path in requested
        if path not in _ALWAYS_PROJECTED
        and not any(path == prefix or path.startswith(prefix + ".") for prefix in recorded)
    ]


def project(content: Dict[str, Any], paths: Sequence[str]) -> Dict[str, Any]:
    """The part of a run that ONCat returns for a projection.

    The result always holds ``id``, ``object``, and ``type``, plus every dot-delimited path of ``paths`` that exists
    in ``content``, either a leaf or a whole branch, nested as in the source. Missing paths are left out. The result
    shares no data with ``content``.
    """
    result = {key: copy.deepcopy(content[key]) for key in _ALWAYS_PROJECTED if key in content}
    for path in paths:
        parts = path.split(".")
        value = content
        for part in parts:
            if not isinstance(value, dict) or part not in value:
                break
            value = value[part]
        else:
            target = result
            for part in parts[:-1]:
                target = target.setdefault(part, {})
            target[parts[-1]] = copy.deepcopy(value)
    return result


class RecordingStore:
    """The recordings in one directory, queried like ``agent.Run.list``."""

    def __init__(self, directory: Union[str, Path]) -> None:
        self._directory = Path(directory)

    def list_runs(
        self,
        *,
        facility: str,
        instrument: str,
        experiment: str,
        projection: Optional[Sequence[str]] = None,
        sort_direction: str = "ASCENDING",
    ) -> List[pyoncat.ONCatObject]:
        """The recorded runs of one experiment, sorted by ``id``, as ``ONCatObject`` instances.

        Without a ``projection`` the runs are returned as recorded. Only the arguments above are supported; any other
        argument of the real ``Run.list`` (``sort_by``, ``page_size``, ``since_id``) raises ``TypeError``.

        Raises
        ------
        RecordingNotFoundError
            If there is no recording for the request, or if ``experiment`` is not written as ``IPTS-<number>``.
        ValueError
            If ``sort_direction`` is neither ``"ASCENDING"`` nor ``"DESCENDING"``, or if ``projection`` asks for a path
            that the recording does not hold (one that is not equal to, or below, a path of its projection).
        """
        if sort_direction not in _SORT_DIRECTIONS:
            raise ValueError(f"sort_direction must be one of {_SORT_DIRECTIONS}, got {sort_direction!r}.")
        # ONCat matches only the exact IPTS-<number> form. Refusing any other form here makes a test fail when the
        # code under test sends, for example, the bare number that a user typed.
        if not isinstance(experiment, str) or _EXPERIMENT.fullmatch(experiment) is None:
            raise RecordingNotFoundError(
                f"ONCat would find no runs for experiment={experiment!r}: the experiment must be written as "
                "IPTS-<number>, for example IPTS-24703."
            )
        path = self._directory / recording_name(facility, instrument, experiment)
        if not path.is_file():
            raise RecordingNotFoundError(
                f"No recording for facility={facility!r}, instrument={instrument!r}, experiment={experiment!r}. "
                "Create it with `pixi run record-oncat <facility> <instrument> IPTS-<number>`."
            )
        document = read_recording(path)
        if projection is not None:
            # Without this check a path that was not recorded would give None, as if the runs did not have it.
            uncovered = _uncovered_paths(projection, document["projection"])
            if uncovered:
                raise ValueError(
                    f"The recording of {facility}/{instrument}/{experiment} does not hold {uncovered}: it was "
                    f"recorded with the projection {document['projection']}. Record it again with a projection "
                    "that covers these paths."
                )
        runs = sorted(document["runs"], key=lambda run: run["id"], reverse=sort_direction == "DESCENDING")
        if projection is not None:
            runs = [project(run, projection) for run in runs]
        return [pyoncat.ONCatObject(content=run) for run in runs]


# --- Fake agents ---


class _Facility:
    """Stand-in for ``agent.Facility`` exposing a scriptable ``list()``."""

    def __init__(self, agent: "FakeAgent") -> None:
        self._agent = agent

    def list(self):  # noqa: A003 - mirrors the pyoncat resource API
        self._agent.facility_calls += 1
        if self._agent.facility_error is not None:
            raise self._agent.facility_error
        return []


class _Run:
    """Stand-in for ``agent.Run`` exposing a scriptable ``list()``."""

    def __init__(self, agent: "FakeAgent") -> None:
        self._agent = agent

    def list(self, **kwargs):  # noqa: A003 - mirrors the pyoncat resource API
        self._agent.run_calls += 1
        self._agent.run_kwargs = kwargs
        if self._agent.run_error is not None:
            raise self._agent.run_error
        return self._agent._list_runs(**kwargs)


class FakeAgent:
    """A scriptable replacement for :class:`pyoncat.ONCat`.

    Knobs (set before opening a page / calling a workflow):
      * ``tokened`` -- what ``has_stored_token()`` reports.
      * ``facility_error`` -- exception raised by ``Facility.list()`` (or None).
      * ``emit_challenge`` -- whether ``login()`` invokes the verification handler.
      * ``login_mode`` -- ``"success"`` | ``"cancel"`` | ``"error"``.
      * ``logout_error`` -- exception raised by ``logout()`` (or None).
      * ``run_result`` -- runs returned by ``Run.list()`` (default empty).
      * ``run_error`` -- exception raised by ``Run.list()`` (or None).
    Observations: ``facility_calls``, ``login_calls``, ``logout_calls``,
    ``login_seen_token`` (token visible to pyoncat at the moment ``login`` ran),
    ``run_calls``, ``run_kwargs`` (the last kwargs passed to ``Run.list()``).
    """

    def __init__(self) -> None:
        self.tokened = False
        self.facility_error = None
        self.emit_challenge = True
        self.login_mode = "success"
        self.logout_error = None
        self.run_result = []
        self.run_error = None

        self.verification_handler = None
        self.token_getter = None
        self.token_setter = None

        self.facility_calls = 0
        self.login_calls = 0
        self.logout_calls = 0
        self.login_seen_token = "unset"
        self.run_calls = 0
        self.run_kwargs = None

        self.challenge = types.SimpleNamespace(
            verification_uri="https://oncat.example/verify",
            verification_uri_complete="https://oncat.example/verify?user_code=WXYZ-1234",
            user_code="WXYZ-1234",
        )

    @property
    def Facility(self) -> _Facility:  # noqa: N802 - mirrors the pyoncat resource API
        return _Facility(self)

    @property
    def Run(self) -> _Run:  # noqa: N802 - mirrors the pyoncat resource API
        return _Run(self)

    def _list_runs(self, **kwargs):  # noqa: ARG002 - the arguments are used by subclasses
        """The runs that ``Run.list`` returns once ``run_error`` has been checked."""
        return list(self.run_result)

    def has_stored_token(self) -> bool:
        return self.tokened

    def login(self, cancel_event=None):
        self.login_calls += 1
        self.login_seen_token = self.token_getter() if self.token_getter else None
        if self.emit_challenge and self.verification_handler is not None:
            self.verification_handler(self.challenge)
        if self.login_mode == "cancel":
            if cancel_event is not None:
                cancel_event.wait(timeout=5)
            raise pyoncat.DeviceAuthorizationCancelled("cancelled")
        if self.login_mode == "error":
            raise pyoncat.DeviceAuthorizationExpired("device code expired")
        # success
        if self.token_setter is not None:
            self.token_setter({"access_token": "fake"})
        self.tokened = True

    def logout(self):
        self.logout_calls += 1
        if self.logout_error is not None:
            raise self.logout_error
        self.tokened = False


class RecordedAgent(FakeAgent):
    """A :class:`FakeAgent` whose ``Run.list`` answers from recordings of real ONCat responses.

    Params
    ------
    directory : str or Path
        Where the recordings are.
    on_missing : str, optional
        What a request without a recording does. ``"raise"`` (the default) raises
        :class:`pyoncatng.core.records.RecordingNotFoundError`, so that a mistyped IPTS fails loudly. ``"empty"``
        returns an empty list, as the real service does for an unknown experiment.

    The login scripting, the facility probe, and the observations of :class:`FakeAgent` work unchanged;
    ``run_result`` is not used. A newer pyoncatng reads the recordings of older formats.
    """

    def __init__(self, directory: Union[str, Path], *, on_missing: str = "raise") -> None:
        if on_missing not in ("raise", "empty"):
            raise ValueError(f"on_missing must be 'raise' or 'empty', got {on_missing!r}.")
        super().__init__()
        self._store = RecordingStore(directory)
        self._on_missing = on_missing

    def _list_runs(self, **kwargs):
        try:
            return self._store.list_runs(**kwargs)
        except RecordingNotFoundError:
            if self._on_missing == "empty":
                return []
            raise


# --- Fixture helper ---


def patch_build_agent(monkeypatch, agent):
    """Patch ``build_agent`` so that the service and the widgets use ``agent``.

    ``monkeypatch`` is the pytest fixture of that name. ``agent`` records the arguments that ``build_agent`` was called
    with (``built``) and captures the token getter, the token setter and the verification handler that the caller wired
    in. Returns ``agent``.
    """

    def _build(oncat_url, client_id, *, token_getter, token_setter, verification_handler, scopes=None, timeout=10.0):
        agent.built = {
            "oncat_url": oncat_url,
            "client_id": client_id,
            "scopes": scopes,
            "timeout": timeout,
        }
        agent.token_getter = token_getter
        agent.token_setter = token_setter
        agent.verification_handler = verification_handler
        return agent

    monkeypatch.setattr("pyoncatng.core.service.build_agent", _build)
    return agent


# --- Recorder ---
#
# The recorder. It records the runs of one ONCat experiment, so that tests can replay them offline. It signs in
# with the device flow, so a browser is needed. Usage:
#
#     pixi run record-oncat SNS USANS IPTS-24703
#
# The recording is written to the directory given by ``--directory`` under an obfuscated name. Recording an
# experiment again replaces its file.

# The projection that returns every processing variable of a run, and the statistics of its logs.
DEFAULT_PROJECTION = ["datafiles.raw.metadata", "datafiles.raw.statistics"]

# Entries such as ``user1`` hold the name and facility user ID of a member of the experiment team. The widgets do not
# read them, and the recordings are public, so they are not recorded.
_PERSONAL_ENTRY_KEY = re.compile(r"user\d+")


def remove_personal_data(content: Dict[str, Any]) -> Dict[str, Any]:
    """Remove the ``datafiles.<category>.metadata.entry.user<n>`` entries of a run dictionary, in place."""
    for datafile in (content.get("datafiles") or {}).values():
        entry = ((datafile or {}).get("metadata") or {}).get("entry")
        if isinstance(entry, dict):
            for key in [key for key in entry if _PERSONAL_ENTRY_KEY.fullmatch(key)]:
                del entry[key]
    return content


def record(
    agent,
    *,
    facility: str,
    instrument: str,
    experiment: str,
    projection: Sequence[str] = DEFAULT_PROJECTION,
    directory: Path,
    allow_empty: bool = False,
) -> Dict[str, Any]:
    """Fetch the runs of one experiment through ``agent`` and write their recording.

    The real service returns an empty list for an experiment that does not exist, so an empty result is refused
    (nothing is written) unless ``allow_empty`` is set. The names and user IDs of the experiment team are left out
    (see :func:`remove_personal_data`).

    Returns
    -------
    dict
        ``path`` of the recording, ``replaced`` (whether it overwrote a file), ``runs``, ``raw_bytes`` (size of the
        JSON text), and ``compressed_bytes`` (size of the file).
    """
    runs = agent.Run.list(
        facility=facility,
        instrument=instrument,
        experiment=experiment,
        projection=list(projection),
        sort_direction="ASCENDING",
    )
    if not runs and not allow_empty:
        raise ValueError(
            f"ONCat returned no runs for {facility}/{instrument}/{experiment}: the experiment may not exist or "
            "may not be readable. Nothing was written; use --allow-empty to record it anyway."
        )
    path = Path(directory) / recording_name(facility, instrument, experiment)
    replaced = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_recording(
        path,
        [remove_personal_data(run.to_dict()) for run in runs],
        projection=projection,
        pyoncat_version=version("pyoncat"),
        recorded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    return {
        "path": path,
        "replaced": replaced,
        "runs": len(runs),
        "raw_bytes": len(gzip.decompress(path.read_bytes())),
        "compressed_bytes": path.stat().st_size,
    }


def _experiment(text: str) -> str:
    """The experiment as ``IPTS-<number>``. A bare number is refused: it could be taken for a run number."""
    match = re.fullmatch(r"IPTS-([0-9]+)", text.strip(), flags=re.IGNORECASE)
    if match is None:
        raise argparse.ArgumentTypeError(
            f"{text!r} must be written as IPTS-<number>, for example IPTS-24703, to make clear that it is an IPTS "
            "number and not a run number."
        )
    return f"IPTS-{match.group(1)}"


def _build_signed_in_agent():
    from pyoncatng.configuration import Configuration
    from pyoncatng.core.client import build_agent

    def show_challenge(challenge) -> None:
        print(f"\nOpen {challenge.verification_uri_complete}\nand confirm the code {challenge.user_code}\n", flush=True)

    settings = Configuration().config["login.oncat"]
    token = {}
    agent = build_agent(
        settings["oncat_url"],
        settings["client_id"],
        token_getter=lambda: token.get("value"),
        token_setter=lambda value: token.update(value=value),
        verification_handler=show_challenge,
    )
    agent.login()
    return agent


def main(argv: Optional[Sequence[str]] = None, *, agent=None) -> int:
    """Run the command and return the exit status.

    ``agent`` replaces the agent that the command signs in with. It is supported for application wrappers that
    sign in with settings other than the ``login.oncat`` section of the configuration, and the tests use it too.
    """
    parser = argparse.ArgumentParser(description="Record the runs of one ONCat experiment for the tests.")
    parser.add_argument("facility", help="for example SNS")
    parser.add_argument("instrument", help="for example USANS")
    parser.add_argument("ipts", type=_experiment, metavar="IPTS-<number>", help="for example IPTS-24703")
    parser.add_argument("--directory", type=Path, required=True, help="where to write the recording")
    parser.add_argument("--allow-empty", action="store_true", help="record an experiment that has no runs")
    args = parser.parse_args(argv)

    report = record(
        agent if agent is not None else _build_signed_in_agent(),
        facility=args.facility,
        instrument=args.instrument,
        experiment=args.ipts,
        directory=args.directory,
        allow_empty=args.allow_empty,
    )
    print(f"{'Replaced' if report['replaced'] else 'Wrote'} {report['path']}")
    print(
        f"  {report['runs']} runs, {report['raw_bytes']:,} bytes of JSON, "
        f"{report['compressed_bytes']:,} bytes compressed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
