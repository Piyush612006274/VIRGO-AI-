"""Create a shareable Virgo source ZIP without local environments or user data."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
DESTINATION = ROOT / "VIRGO_SOURCE_COMPACT_2026-11-18.zip"
PACKAGE_NAME = "VIRGO_FULL_SOURCE_PACKAGE"
EXCLUDED_PARTS = {".venv", "venv", "env", "__pycache__", ".pytest_cache",
                  ".ruff_cache", ".git", "node_modules", ".next", "data", "runtime"}
EXCLUDED_NAMES = {".env", ".env.local", ".env.production"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".log", ".sqlite", ".sqlite3", ".db"}
EXCLUDED_ASSETS = {
    "VIRGO AI1/Frontend/apps/desktop/assets/reference-orb.mp4",
    "VIRGO AI1/Frontend/apps/desktop/assets/reference-orb-poster.png",
}


def source_files():
    roots = [
        ROOT / "Launch-VIRGO.ps1",
        ROOT / "Command.txt",
        ROOT / "VIRGO_PENDING_FUNCTIONS_DEADLINE.txt",
        ROOT / "Build-VIRGO-ZIP.py",
        ROOT / "VIRGO AI1" / "Backend" / "requirements.txt",
        ROOT / "VIRGO AI1" / "Backend" / ".env.example",
        ROOT / "VIRGO AI1" / "Backend" / ".gitignore",
        ROOT / "VIRGO AI1" / "Backend" / "AGENTS.md",
        ROOT / "VIRGO AI1" / "Backend" / "virgo",
        ROOT / "VIRGO AI1" / "Backend" / "tests",
        ROOT / "VIRGO AI1" / "Frontend",
        ROOT / "VIRGO AI1" / "Database" / "README.md",
        ROOT / "VIRGO AI1" / "Database" / ".gitignore",
    ]
    for entry in roots:
        candidates = entry.rglob("*") if entry.is_dir() else (entry,)
        for path in candidates:
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(ROOT)
            if relative.as_posix() in EXCLUDED_ASSETS:
                continue
            if any(part in EXCLUDED_PARTS for part in relative.parts):
                continue
            if path.name in EXCLUDED_NAMES or path.suffix in EXCLUDED_SUFFIXES:
                continue
            yield path, relative


def main():
    files = sorted(source_files(), key=lambda item: item[1].as_posix())
    with ZipFile(DESTINATION, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for source, relative in files:
            archive.write(source, f"{PACKAGE_NAME}/{relative.as_posix()}")
    with ZipFile(DESTINATION) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("ZIP integrity check failed")
        names = archive.namelist()
        if any(name.endswith("/.env") or "/.venv/" in name or "/__pycache__/" in name for name in names):
            raise RuntimeError("ZIP contains an environment or cache file")
        required = {f"{PACKAGE_NAME}/Command.txt",
                    f"{PACKAGE_NAME}/VIRGO_PENDING_FUNCTIONS_DEADLINE.txt",
                    f"{PACKAGE_NAME}/Launch-VIRGO.ps1",
                    f"{PACKAGE_NAME}/VIRGO AI1/Frontend/launch.py"}
        if not required.issubset(names):
            raise RuntimeError("ZIP is missing a required file")
    print(f"Created {DESTINATION.name}: {len(files)} files, {DESTINATION.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
