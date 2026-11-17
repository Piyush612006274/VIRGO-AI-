"""Discover installed Windows applications without constructing shell commands."""

import os
import re
import shutil
import subprocess
import json
from functools import lru_cache
from pathlib import Path

ALIASES = {
    "calculator": "calc",
    "paint": "mspaint",
    "edge": "msedge",
    "vscode": "code",
    "visual studio code": "code",
    "brave browser": "brave",
    "google chrome": "chrome",
    "microsoft edge": "msedge",
}
LOCATIONS = {
    "brave": "BraveSoftware/Brave-Browser/Application/brave.exe",
    "chrome": "Google/Chrome/Application/chrome.exe",
    "msedge": "Microsoft/Edge/Application/msedge.exe",
    "code": "Programs/Microsoft VS Code/Code.exe",
}


def normalize(value):
    return " ".join(str(value).strip().casefold().removesuffix(".exe").split())


def _registry_apps():
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(
                    hive,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                    0,
                    winreg.KEY_READ | view,
                ) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        try:
                            name = winreg.EnumKey(root, index)
                            with winreg.OpenKey(root, name) as entry:
                                path = os.path.expandvars(
                                    winreg.QueryValueEx(entry, "")[0]
                                ).strip('"')
                            if (
                                Path(path).is_file()
                                and Path(path).suffix.lower() == ".exe"
                            ):
                                yield {
                                    "name": Path(name).stem,
                                    "path": path,
                                    "kind": "exe",
                                }
                        except OSError:
                            continue
            except OSError:
                continue


def _shortcuts():
    for variable in ("APPDATA", "PROGRAMDATA"):
        root = (
            Path(os.environ.get(variable, "")) / "Microsoft/Windows/Start Menu/Programs"
        )
        if root.is_dir():
            for path in root.rglob("*.lnk"):
                yield {"name": path.stem, "path": str(path), "kind": "shortcut"}


@lru_cache(maxsize=1)
def _store_apps():
    """Include registered Start applications that do not have .lnk files."""
    command = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=True,
        )
        values = json.loads(completed.stdout or "[]")
        if isinstance(values, dict):
            values = [values]
        return tuple(
            {"name": item["Name"], "path": item["AppID"], "kind": "app_id"}
            for item in values
            if isinstance(item.get("Name"), str) and isinstance(item.get("AppID"), str)
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return ()


def find_apps(query):
    query = normalize(query)
    if not query or not re.fullmatch(r"[\w .()+-]{1,80}", query):
        return []
    canonical = ALIASES.get(query, query)
    found = []
    if " " not in canonical:
        executable = shutil.which(canonical + ".exe")
        if executable:
            found.append({"name": query, "path": executable, "kind": "exe"})
    relative = LOCATIONS.get(canonical)
    if relative:
        for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            path = Path(os.environ.get(variable, "")) / relative
            if path.is_file():
                found.append({"name": query, "path": str(path), "kind": "exe"})
    for app in (*_registry_apps(), *_shortcuts()):
        label = normalize(app["name"])
        if label in {query, canonical} or query in label or canonical in label:
            found.append(app)
    if not found:
        found.extend(
            app
            for app in _store_apps()
            if query in normalize(app["name"]) or canonical in normalize(app["name"])
        )
    unique = {os.path.normcase(app["path"]): app for app in found}
    return sorted(
        unique.values(),
        key=lambda app: (
            normalize(app["name"]) not in {query, canonical},
            app["kind"] != "exe",
            app["name"],
        ),
    )


def resolve_app(query):
    matches = find_apps(query)
    if not matches:
        return None, {
            "ok": False,
            "message": f"Could not find an installed app matching {query}.",
        }
    canonical = ALIASES.get(normalize(query), normalize(query))
    exact = [
        app
        for app in matches
        if normalize(app["name"]) in {normalize(query), canonical}
    ]
    if exact:
        # Prefer a verified executable over its equivalent Start-menu shortcut.
        paths = {os.path.normcase(app["path"]) for app in exact if app["kind"] == "exe"}
        if len(paths) == 1:
            return next(app for app in exact if app["kind"] == "exe"), None
        if len(exact) == 1:
            return exact[0], None
    if len(matches) == 1:
        return matches[0], None
    return None, {
        "ok": False,
        "message": "Several installed apps match. Ask which one to open.",
        "matches": [app["name"] for app in matches[:15]],
    }


def launch_app(query):
    app, error = resolve_app(query)
    if error:
        return error
    try:
        if app["kind"] in {"shortcut", "app_id"}:
            target = (
                app["path"]
                if app["kind"] == "shortcut"
                else "shell:AppsFolder\\" + app["path"]
            )
            os.startfile(target)
            pid = None
        else:
            pid = subprocess.Popen([app["path"]], shell=False).pid
        return {
            "ok": True,
            "app": app["name"],
            "pid": pid,
            "message": "Launch request sent for "
            + app["name"]
            + ". Window readiness is not yet verified.",
        }
    except OSError as error:
        return {"ok": False, "message": "App launch failed: " + type(error).__name__}
