"""Launch AI1 with isolated storage and backend configuration."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Backend"))
sys.path.insert(0, str(ROOT / "Frontend"))


def configure():
    secret = ROOT / "Backend" / ".env"
    if secret.exists():
        for line in secret.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    os.environ["VIRGO_DATA_DIRECTORY"] = str(ROOT / "Database")
    os.environ["VIRGO_TEACHER_DATA_DIR"] = str(ROOT / "Database" / "learning")


if __name__ == "__main__":
    configure()
    from apps.desktop.bootstrap import run

    auto_reload = "--auto-reload" in sys.argv
    if auto_reload:
        sys.argv.remove("--auto-reload")
    roots = (ROOT / "Frontend" / "apps", ROOT / "Backend" / "virgo")
    raise SystemExit(run(reload_roots=roots if auto_reload else ()))
