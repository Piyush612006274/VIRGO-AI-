"""Visible, isolated native window test; does not touch user documents."""
import json
import subprocess
import sys
import time
from launch import configure

configure()
from virgo.capabilities.tools.desktop_actions import execute_action

if "--real-apps" in sys.argv:
    from desktop_real_apps_smoke import run
    for item in run():
        print(json.dumps(item), flush=True)
    sys.exit(0)

if "--fixture" in sys.argv:
    import tkinter as tk
    root = tk.Tk()
    root.title("Virgo Desktop Acceptance Fixture")
    root.geometry("600x400+100+100")
    box = tk.Text(root)
    box.pack(fill="both", expand=True)
    box.insert("1.0", "".join(f"Virgo scroll row {i:03d}\n" for i in range(120)))
    box.see("1.0")

    def on_wheel(event):
        box.yview_scroll(-int(event.delta / 120), "units")
        return "break"

    box.bind("<MouseWheel>", on_wheel)
    box.focus_set()
    root.after(60000, root.destroy)
    root.mainloop()
    sys.exit()

child = subprocess.Popen([sys.executable, __file__, "--fixture"])
try:
    time.sleep(3)
    result = execute_action("desktop_windows", {})
    window = next(w for w in result["windows"] if w["title"] == "Virgo Desktop Acceptance Fixture")
    target = {"window_id": window["window_id"]}
    for action, args in [
        ("focus", {}), ("observe", {}), ("move", {"x": 250, "y": 220}),
        ("scroll", {"amount": -3}),
        ("click", {"x": 250, "y": 220}), ("type", {"text": "Virgo desktop test 123"}),
        ("hotkey", {"keys": ["ctrl", "a"]}),
        ("hotkey", {"keys": ["ctrl", "home"]}),
        ("screenshot", {}),
    ]:
        result = execute_action("desktop_" + action, {**target, **args})
        print(json.dumps({"action": action, "ok": result["ok"], "message": result.get("message"),
                          "screenshot_path": result.get("screenshot_path")}), flush=True)
        assert result["ok"], result
        if action == "scroll":
            assert result["scroll_verified"], result
finally:
    child.terminate()
    child.wait(timeout=10)
