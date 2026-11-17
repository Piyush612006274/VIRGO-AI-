"""Interactive, disposable acceptance checks for Notepad, Explorer, Calculator and VS Code."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from launch import configure

configure()
from virgo.capabilities.tools.desktop_actions import execute_action


def act(name, target=None, **kwargs):
    result = execute_action("desktop_" + name, {**(target or {}), **kwargs})
    assert result.get("ok"), (name, result)
    return result


def window(title, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        matches = [w for w in act("windows")["windows"]
                   if title.casefold() in w["title"].casefold()]
        if matches:
            return {"window_id": matches[-1]["window_id"]}
        time.sleep(0.4)
    raise AssertionError(f"Window not found: {title}")


def focus(target):
    for _ in range(10):
        act("focus", target)
        observed = act("observe", target)["observation"]
        if observed["foreground"]:
            return observed
        time.sleep(0.4)
    raise AssertionError(f"Window did not remain foreground: {target}")


def run():
    reports = []
    with tempfile.TemporaryDirectory(prefix="virgo-desktop-", dir=Path(__file__).resolve().parents[2]) as folder:
        root = Path(folder)
        note = root / "virgo-notepad-test.txt"
        note.write_text("", encoding="utf-8")
        marker = "Virgo desktop acceptance 123"
        process = subprocess.Popen(["notepad.exe", str(note)])
        try:
            target = window(note.name)
            focus(target)
            act("type", target, text=marker)
            act("hotkey", target, keys=["ctrl", "s"])
            for _ in range(20):
                if marker in note.read_text(encoding="utf-8-sig"):
                    break
                time.sleep(0.25)
            assert marker in note.read_text(encoding="utf-8-sig")
            reports.append({"app": "Notepad", "result": "PASS", "check": "type/save"})
        finally:
            process.terminate()

        subprocess.Popen(["explorer.exe", str(root)])
        target = window(root.name)
        focus(target)
        act("hotkey", target, keys=["ctrl", "l"])
        act("type", target, text=str(root))
        act("hotkey", target, keys=["enter"])
        time.sleep(0.7)
        observed = act("observe", target)["observation"]
        assert root.name.casefold() in observed["title"].casefold()
        reports.append({"app": "Explorer", "result": "PASS", "check": "folder navigation"})
        # Explorer holds the folder open and prevents Windows from removing it.
        from pywinauto import Desktop
        Desktop(backend="uia").window(handle=target["window_id"]).close()

        process = subprocess.Popen(["calc.exe"])
        try:
            target = window("Calculator")
            observed = focus(target)
            digit = next(c for c in observed["controls"]
                         if c["name"] in {"Seven", "7"} and c["type"] == "Button")
            l, t, r, b = digit["rectangle"]
            act("click", target, x=(l+r)//2, y=(t+b)//2)
            observed = act("observe", target)["observation"]
            assert any("7" in c["name"] and c["type"] != "Button"
                       for c in observed["controls"])
            reports.append({"app": "Calculator", "result": "PASS", "check": "button/display"})
        finally:
            process.terminate()

        code = shutil.which("code.cmd") or shutil.which("code.exe")
        if not code:
            candidates = [
                Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe",
                Path(os.environ.get("ProgramFiles", "")) / "Microsoft VS Code/Code.exe",
                Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft VS Code/Code.exe",
            ]
            code = next((str(path) for path in candidates if path.is_file()), None)
        if code:
            process = subprocess.Popen([code, "--new-window"])
            try:
                target = window("Visual Studio Code", timeout=30)
                focus(target)
                act("hotkey", target, keys=["ctrl", "shift", "p"])
                time.sleep(0.6)
                observed = act("observe", target)["observation"]
                assert any("command" in c["name"].casefold()
                           for c in observed["controls"])
                reports.append({"app": "VS Code", "result": "PASS", "check": "command palette"})
            finally:
                process.terminate()
        else:
            reports.append({"app": "VS Code", "result": "SKIP", "reason": "code CLI unavailable"})
    return reports


if __name__ == "__main__":
    for item in run():
        print(json.dumps(item), flush=True)
