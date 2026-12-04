"""Shared fixtures: test configuration path, a scriptable fake ONCat agent, and one backed by recordings."""

import os
from pathlib import Path

import pytest
from nicegui import app
from nicegui.testing import User

import pyoncatng.configuration as configuration
from pyoncatng.core.records import FakeAgent, RecordedAgent

TEST_CONFIG = os.path.join(os.path.dirname(__file__), "data", "configuration.ini")
# Where the recordings of real ONCat responses are kept.
RECORDINGS_DIRECTORY = Path(__file__).parent / "data" / "oncat"


@pytest.fixture(autouse=True)
def _config_path(monkeypatch):
    """Point the configuration loader at the bundled test INI for every test."""
    monkeypatch.setattr(configuration, "CONFIG_PATH_FILE", TEST_CONFIG)


@pytest.fixture
def storage_unavailable(monkeypatch):
    """Make ``app.storage.user`` raise, as it does without a ``storage_secret`` or a request context."""

    def _unavailable(_self):
        raise RuntimeError("storage unavailable")

    monkeypatch.setattr(type(app.storage), "user", property(_unavailable))


def _patch_build_agent(monkeypatch, agent):
    """Patch ``build_agent`` so the service/widget use ``agent``.

    ``agent`` records the arguments ``build_agent`` was called with (``built``) and captures the token
    getter/setter and verification handler the caller wired in.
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


@pytest.fixture
def fake_agent(monkeypatch):
    """A scriptable :class:`FakeAgent` wired in place of the real agent."""
    return _patch_build_agent(monkeypatch, FakeAgent())


@pytest.fixture
def recorded_agent(monkeypatch):
    """A :class:`RecordedAgent` wired in place of the real agent; ``Run.list`` answers from the recordings."""
    return _patch_build_agent(monkeypatch, RecordedAgent(RECORDINGS_DIRECTORY))


@pytest.fixture
def logged_errors(user: User, caplog):  # noqa: ARG001 - ``user`` only fixes the teardown order
    """Capture ERROR logs of the table and forget them at teardown (the NiceGUI user fixture fails on them)."""
    with caplog.at_level("ERROR", logger="PYONCATNG"):
        yield caplog
    caplog.get_records("call").clear()
    caplog.clear()
