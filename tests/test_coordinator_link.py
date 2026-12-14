"""A silent gateway fails the setup; uses small stand-ins for Home Assistant."""

from __future__ import annotations

from datetime import datetime, timezone
import importlib
from pathlib import Path
import sys
import types
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "easygate"


class _Error(Exception):
    def __init__(self, *args, **kw):
        super().__init__(*args)
        self.kw = kw


class _Coordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, logger, *, config_entry, name, update_interval):
        self.hass, self.config_entry, self.data = hass, config_entry, None


@pytest.fixture
def coordinator_module(monkeypatch):
    def module(name, **attrs):
        mod = types.ModuleType(name)
        mod.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    issues = MagicMock()
    module("homeassistant").__path__ = []
    module("homeassistant.config_entries", ConfigEntry=object,
           ConfigEntryState=types.SimpleNamespace(LOADED="loaded"))
    module("homeassistant.core", HomeAssistant=object, callback=lambda f: f)
    module("homeassistant.exceptions", HomeAssistantError=_Error)
    module("homeassistant.helpers", issue_registry=issues).__path__ = []
    module("homeassistant.helpers.dispatcher", async_dispatcher_send=MagicMock())
    module("homeassistant.helpers.storage", Store=MagicMock())
    module("homeassistant.helpers.update_coordinator",
           DataUpdateCoordinator=_Coordinator, UpdateFailed=_Error)
    dt = types.SimpleNamespace(now=lambda: datetime.now(timezone.utc),
                               utcnow=lambda: datetime.now(timezone.utc))
    module("homeassistant.util", dt=dt).__path__ = []
    pkg = module("eg_pkg")  # the integration without its __init__
    pkg.__path__ = [str(ROOT)]
    for name in ("at", "const", "link", "coordinator"):
        monkeypatch.delitem(sys.modules, f"eg_pkg.{name}", raising=False)
    mod = importlib.import_module("eg_pkg.coordinator")
    mod.issues = issues
    return mod


class _Port:
    """Gateway that either answers OK to everything or stays silent."""

    def __init__(self):
        self.alive, self.cts, self.out, self.closed = True, True, b"", 0
        self.ignored = self.refused = None  # a command without answer / with ERROR

    @property
    def in_waiting(self):
        return len(self.out)

    def read(self, n):
        data, self.out = self.out[:n], self.out[n:]
        return data

    def write(self, data):
        if self.ignored and self.ignored in data:
            return
        if self.refused and self.refused in data:
            self.out += b"ERROR\r\n"
        elif self.alive:
            answer = b'+CPMS: "ME",0,25,"ME",0,25,"MT",0,50\r\n' if b"CPMS?" in data else b""
            self.out += answer + b"OK\r\n"

    def close(self):
        self.closed += 1


def _run(coroutine):
    """Nothing here really waits, so no event loop is needed."""
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("coroutine is waiting")


def _make(mod, port):
    async def run(func, *args):
        return func(*args)

    hass = MagicMock()
    hass.async_add_executor_job = run
    hass.config.path = lambda name: name
    entry = MagicMock(options={"missed_calls": False}, entry_id="x", state="setup_in_progress")
    at = sys.modules["eg_pkg.at"]
    client = at.EasyGateClient("/dev/x", serial_factory=lambda: port)
    coordinator = mod.EasyGateCoordinator(hass, entry, client)
    now = [0.0]
    mod.time = types.SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: None)
    coordinator.link._clock = coordinator.full._clock = lambda: now[0]
    coordinator.full.ok()

    class FastTime:  # each look at the clock costs a second: timeouts pass at once
        t = 0.0

        @classmethod
        def monotonic(cls):
            cls.t += 1
            return cls.t

        @staticmethod
        def sleep(seconds):
            pass

    at.time = FastTime
    return coordinator, now


@pytest.mark.parametrize("fault", ["silent", "cts_off"])
def test_setup_fails_when_gateway_does_not_answer(coordinator_module, fault):
    port = _Port()
    port.alive = False
    port.cts = fault == "silent"
    coordinator, _ = _make(coordinator_module, port)
    with pytest.raises(_Error) as err:
        _run(coordinator._async_update_data())
    assert err.value.kw["translation_key"] == "no_communication"
    assert port.closed  # the next attempt can open the port again


def test_one_unanswered_command_is_not_a_loss(coordinator_module):
    """Seen on a real gateway: AT+CPMS? stays unanswered, the rest works."""
    port = _Port()
    port.ignored = b"CPMS?"
    coordinator, now = _make(coordinator_module, port)
    for now[0] in (0, 10, 100):
        assert _run(coordinator._async_update_data()).busy
    assert not port.closed and not coordinator.degraded
    coordinator_module.issues.async_create_issue.assert_not_called()
    # ... but nothing finished for long must not look healthy
    for now[0] in (200, 300):
        _run(coordinator._async_update_data())
    assert coordinator.degraded and "CPMS" in coordinator.last_error
    coordinator_module.issues.async_create_issue.assert_called_once()
    port.ignored = None
    now[0] += 10
    data = _run(coordinator._async_update_data())
    assert not data.busy and data.sms_capacity == 50
    assert not coordinator.degraded and coordinator.last_error is None


def test_registration_query_is_the_last_of_a_poll(coordinator_module):
    """After +CREG a real gateway ignores whatever comes next."""
    port = _Port()
    sent = []
    write = port.write

    def deaf_after_creg(data):
        sent.append(data)
        if not any(b"CREG" in s for s in sent[:-1]):
            write(data)

    port.write = deaf_after_creg
    coordinator, _ = _make(coordinator_module, port)
    assert not _run(coordinator._async_update_data()).busy
    assert b"CREG" in sent[-1]


def test_refused_command_is_not_a_loss(coordinator_module):
    port = _Port()
    port.refused = b"CPMS?"
    coordinator, _ = _make(coordinator_module, port)
    _run(coordinator._async_update_data())
    coordinator_module.issues.async_create_issue.assert_not_called()


def test_loss_while_running_and_recovery(coordinator_module):
    port = _Port()
    coordinator, now = _make(coordinator_module, port)
    update = lambda: _run(coordinator._async_update_data())  # noqa: E731
    assert not update().busy
    coordinator.config_entry.state = "loaded"
    reload = coordinator.hass.config_entries.async_schedule_reload

    port.alive = False
    now[0] = 60
    assert update().busy  # a ringing call: silence is fine for a while
    now[0] = 130
    with pytest.raises(_Error):
        update()
    reload.assert_not_called()
    now[0] = 200
    with pytest.raises(_Error):
        update()
    reload.assert_called_once_with("x")
    coordinator_module.issues.async_create_issue.assert_called_once()

    port.alive = True
    coordinator_module.issues.async_delete_issue.reset_mock()
    assert not update().busy
    coordinator_module.issues.async_delete_issue.assert_called_once()
    assert coordinator.last_error is None


def test_last_values_survive_a_restart(coordinator_module, tmp_path):
    first, _ = _make(coordinator_module, _Port())
    second, _ = _make(coordinator_module, _Port())
    saved = []

    async def save(data):
        saved.append(data)

    first._store.async_save = save
    first._archive_path = second._archive_path = str(tmp_path / "missing.txt")
    sms = sys.modules["eg_pkg.at"].SmsMessage(None, "123", "ahoj", None)
    first._state.last_sms, first._state.last_missed = sms, "456"
    _run(first._async_update_data())
    _run(first._async_update_data())
    assert len(saved) == 1  # only written when something changed
    _run(second._restore(saved[0]["last"]))
    data = _run(second._async_update_data())
    assert (data.last_sms.text, data.last_missed) == ("ahoj", "456")


def test_last_sms_comes_from_the_archive_once(coordinator_module, tmp_path):
    coordinator, _ = _make(coordinator_module, _Port())
    archive = tmp_path / "sms.txt"
    archive.write_text("?\t111\tprvni\n?\t222\tdruha\n", encoding="utf-8")
    coordinator._archive_path = str(archive)
    _run(coordinator._restore({}))
    assert coordinator._state.last_sms.text == "druha"
