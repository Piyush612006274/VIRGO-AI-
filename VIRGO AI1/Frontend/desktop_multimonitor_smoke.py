"""Live coordinate/DPI acceptance. Run with two active displays, one at 125% or 150%."""
import ctypes
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from launch import configure

configure()
from virgo.capabilities.tools.desktop_actions import execute_action
from virgo.capabilities.desktop.interactive import _dpi_awareness


def displays():
    _dpi_awareness()
    class Rect(ctypes.Structure):
        _fields_ = [(name, ctypes.c_long) for name in ("left", "top", "right", "bottom")]
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.POINTER(Rect), ctypes.c_ssize_t)
    found = []
    def callback(handle, dc, rectangle, data):
        r = rectangle.contents
        x = ctypes.c_uint()
        y = ctypes.c_uint()
        try:
            result = ctypes.windll.shcore.GetDpiForMonitor(handle, 0, ctypes.byref(x), ctypes.byref(y))
            dpi = x.value if result == 0 else None
        except (AttributeError, OSError):
            dpi = None
        found.append({"left": r.left, "top": r.top, "right": r.right,
                      "bottom": r.bottom, "dpi": dpi})
        return 1
    callback_ref = callback_type(callback)
    if not ctypes.windll.user32.EnumDisplayMonitors(None, None, callback_ref, 0):
        raise OSError("EnumDisplayMonitors failed")
    return found


def act(name, args):
    result = execute_action("desktop_" + name, args)
    assert result.get("ok"), (name, result)
    return result


def test_display(display):
    with tempfile.TemporaryDirectory(prefix="virgo-monitor-") as folder:
        marker = Path(folder) / "clicked.txt"
        process = subprocess.Popen([sys.executable, __file__, "--fixture",
                                    str(display["left"] + 80), str(display["top"] + 80), str(marker)])
        try:
            target = None
            for _ in range(40):
                matches = [w for w in act("windows", {})["windows"]
                           if w["title"] == "Virgo Monitor Acceptance"]
                if matches:
                    target = {"window_id": matches[-1]["window_id"]}
                    break
                time.sleep(0.25)
            assert target, "Fixture window did not appear"
            act("focus", target)
            button = None
            for _ in range(20):
                observed = act("observe", target)["observation"]
                button = next((c for c in observed["controls"]
                               if c["type"] == "Button"
                               and c["rectangle"][1] > observed["rectangle"][1] + 40), None)
                if button:
                    break
                time.sleep(0.2)
            assert button, observed["controls"]
            left, top, right, bottom = button["rectangle"]
            assert display["left"] <= left < right <= display["right"]
            assert display["top"] <= top < bottom <= display["bottom"]
            act("click", {**target, "x": (left + right)//2, "y": (top + bottom)//2})
            for _ in range(20):
                if marker.exists():
                    break
                time.sleep(0.1)
            assert marker.read_text(encoding="utf-8") == "clicked"
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    if "--fixture" in sys.argv:
        import tkinter as tk
        x, y, marker = int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
        root = tk.Tk()
        root.title("Virgo Monitor Acceptance")
        root.geometry(f"400x220{x:+d}{y:+d}")
        tk.Button(root, text="Verify click", command=lambda: marker.write_text("clicked", encoding="utf-8")).pack(expand=True)
        root.after(30000, root.destroy)
        root.mainloop()
    else:
        monitors = displays()
        print(json.dumps({"displays": monitors}), flush=True)
        for monitor in monitors:
            test_display(monitor)
            print(json.dumps({"monitor": monitor, "click": "PASS"}), flush=True)
        if len(monitors) < 2:
            print("SKIP: 125% DPI click passed; connect a second display for multi-monitor acceptance.", flush=True)
            sys.exit(2)
        dpis = {monitor["dpi"] for monitor in monitors}
        if len(dpis) < 2 or None in dpis:
            print("SKIP: Mixed-DPI acceptance needs different display scaling (for example 100% and 150%).")
            sys.exit(2)
        print("PASS: Multi-monitor and mixed-DPI coordinate acceptance.")
