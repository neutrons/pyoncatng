"""Tests of the public surface of ``pyoncatng.core.records``."""

import subprocess
import sys

import pyoncatng.core.records as records
import pyoncatng.core.service as service
from pyoncatng.core.records import FakeAgent, patch_build_agent

PUBLIC_NAMES = {
    "DEFAULT_PROJECTION",
    "FakeAgent",
    "RecordedAgent",
    "RecordingNotFoundError",
    "RecordingStore",
    "patch_build_agent",
    "read_recording",
    "recording_name",
    "write_recording",
}


def test_all_holds_exactly_the_public_names() -> None:
    assert set(records.__all__) == PUBLIC_NAMES
    assert all(hasattr(records, name) for name in records.__all__)


def test_recording_format_stays_outside_all() -> None:
    assert "RECORDING_FORMAT" not in records.__all__


def test_default_projection_names_the_metadata_and_the_statistics() -> None:
    assert records.DEFAULT_PROJECTION == ["datafiles.raw.metadata", "datafiles.raw.statistics"]


def test_the_module_runs_as_a_command_without_a_runpy_warning() -> None:
    result = subprocess.run(
        [sys.executable, "-W", "error::RuntimeWarning", "-m", "pyoncatng.core.records", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "RuntimeWarning" not in result.stderr
    assert "--directory" in result.stdout


def test_patch_build_agent_returns_the_agent_and_captures_the_callables(monkeypatch) -> None:
    agent = FakeAgent()
    assert patch_build_agent(monkeypatch, agent) is agent

    def getter() -> None:
        return None

    def setter(_token) -> None:
        return None

    def handler(_challenge) -> None:
        return None

    built = service.build_agent(
        "https://oncat.example",
        "client",
        token_getter=getter,
        token_setter=setter,
        verification_handler=handler,
        scopes=["scope"],
        timeout=5.0,
    )

    assert built is agent
    assert agent.built == {
        "oncat_url": "https://oncat.example",
        "client_id": "client",
        "scopes": ["scope"],
        "timeout": 5.0,
    }
    assert (agent.token_getter, agent.token_setter, agent.verification_handler) == (getter, setter, handler)


def test_sign_in_uses_the_login_settings_of_the_configuration(monkeypatch, tmp_path) -> None:
    configuration = tmp_path / "configuration.ini"
    configuration.write_text("[login.oncat]\noncat_url = https://oncat.example\nclient_id = recorder-client\n")
    monkeypatch.setattr("pyoncatng.configuration.CONFIG_PATH_FILE", str(configuration))
    agent = FakeAgent()
    built = {}

    def build_agent(oncat_url, client_id, **_kwargs):
        built.update(oncat_url=oncat_url, client_id=client_id)
        return agent

    monkeypatch.setattr("pyoncatng.core.client.build_agent", build_agent)

    assert records._build_signed_in_agent() is agent
    assert built == {"oncat_url": "https://oncat.example", "client_id": "recorder-client"}
    assert agent.login_calls == 1
