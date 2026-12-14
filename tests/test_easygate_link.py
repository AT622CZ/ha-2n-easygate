"""Loss of communication must be recognised.  Run:  python3 -m pytest tests"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_path = Path(__file__).resolve().parents[1] / "custom_components" / "easygate" / "link.py"
_spec = importlib.util.spec_from_file_location("easygate_link", _path)
link = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(link)


def _monitor(**kw):
    now = [1000.0]
    return link.LinkMonitor(clock=lambda: now[0], **kw), now


def test_silence_is_never_tolerated_before_first_answer():
    monitor, _ = _monitor(tolerance=120)
    assert not monitor.tolerated()


def test_silence_is_tolerated_only_for_a_while():
    monitor, now = _monitor(tolerance=120)
    monitor.ok()
    now[0] += 119
    assert monitor.tolerated()
    now[0] += 2
    assert not monitor.tolerated()


def test_loss_is_reported_once_and_again_after_recovery():
    monitor, now = _monitor(lost_after=60)
    assert not monitor.failed()  # a single failed poll is not a loss yet
    now[0] += 61
    assert monitor.failed()
    now[0] += 61
    assert not monitor.failed()
    monitor.ok()
    assert not monitor.failed()
    now[0] += 61
    assert monitor.failed()
