"""Exercise toast timing without starting Qt or the desktop agent."""

import runpy
import sys
from unittest.mock import MagicMock, Mock, patch

import pytest


@pytest.fixture
def toast(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    qt = {
        "PyQt6.QtCore": MagicMock(QObject=object),
        "PyQt6.QtGui": MagicMock(),
        "PyQt6.QtWidgets": MagicMock(QWidget=object),
    }
    with patch.dict(sys.modules, qt), patch("logging.handlers.RotatingFileHandler"), patch("logging.getLogger"):
        module = runpy.run_module("backend.services.pc_agent.desktop_notifier")
    widget = Mock()
    widget._actions_layout.count.return_value = 0
    widget._factors_layout.count.return_value = 0
    widget._populate = module["ToastWidget"]._populate.__get__(widget)
    widget.show_with_payload = module["ToastWidget"].show_with_payload.__get__(widget)
    return widget


@pytest.mark.parametrize("actions,delay", [([], 8000), ([{"label": "Accept"}], 24000)])
def test_dismiss_timer_is_armed_once_when_opening(toast, actions, delay):
    toast.show_with_payload({"kind": "suggestion", "actions": actions})
    toast._position_and_slide_in.assert_called_once_with()
    toast._dismiss_timer.start.assert_called_once_with(delay)
