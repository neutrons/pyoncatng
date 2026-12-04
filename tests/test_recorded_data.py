"""Tests of the recordings committed in ``tests/data/oncat``."""

import pytest
from conftest import RECORDINGS_DIRECTORY

from pyoncatng.core.records import _PERSONAL_ENTRY_KEY, RecordedAgent, read_recording

RECORDINGS = sorted(RECORDINGS_DIRECTORY.glob("*.json.gz"))
# The last value of the log that holds the number of the first run of a scan (IPTS-38077, SNS USANS).
FIRST_RUN = "datafiles.raw.statistics.entry.daslogs.bl1a:cs:scan:usans:firstrun.last_value"


def test_the_repository_holds_the_recordings_of_two_experiments() -> None:
    assert len(RECORDINGS) >= 2


@pytest.mark.parametrize("path", RECORDINGS, ids=lambda path: path.name)
def test_recording_reads_has_runs_and_has_no_user_entry(path) -> None:
    document = read_recording(path)

    assert document["runs"]
    for run in document["runs"]:
        for datafile in run["datafiles"].values():
            entry = datafile.get("metadata", {}).get("entry", {})
            assert [key for key in entry if _PERSONAL_ENTRY_KEY.fullmatch(key)] == []


def test_recorded_agent_serves_a_statistics_path() -> None:
    agent = RecordedAgent(RECORDINGS_DIRECTORY)

    runs = agent.Run.list(
        facility="SNS", instrument="USANS", experiment="IPTS-38077", projection=[FIRST_RUN], sort_direction="DESCENDING"
    )

    assert runs
    values = [run.get(FIRST_RUN) for run in runs]
    assert all(isinstance(value, (int, float)) for value in values)
