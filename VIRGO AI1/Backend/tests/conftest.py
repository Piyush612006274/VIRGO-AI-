import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("VIRGO_REDUCED_MOTION", "1")
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated_action_data(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
