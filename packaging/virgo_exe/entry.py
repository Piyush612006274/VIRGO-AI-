"""Frozen desktop entry point. User data and credentials stay outside the bundle."""
import os
import sys
from pathlib import Path


def configure():
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VirgoAI"
    data = Path(os.environ.get("VIRGO_DATA_DIRECTORY", root / "data"))
    os.environ.setdefault("VIRGO_DATA_DIRECTORY", str(data))
    os.environ.setdefault("VIRGO_TEACHER_DATA_DIR", str(data / "learning"))
    assets = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "runtime_models"
    os.environ.setdefault("VIRGO_SPEECH_MODEL_DIR", str(assets / "speech"))
    os.environ.setdefault("VIRGO_SPEAKER_MODEL_PATH", str(assets / "speaker" / "campplus.onnx"))
    config = root / "config.env"
    if config.is_file():
        for line in config.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


if __name__ == "__main__":
    configure()
    from apps.desktop.bootstrap import run
    sys.exit(run())
