"""Share one complete local file with an already open ChatGPT browser tab."""

from pathlib import Path
from time import monotonic, sleep


def _chatgpt_window(window_id):
    from pywinauto import Desktop

    window = Desktop(backend="uia").window(handle=window_id)
    if not window.exists():
        raise ValueError("Select an open ChatGPT browser window first")
    addresses = [item.window_text().strip().lower() for item in window.descendants()
                 if item.element_info.control_type == "Edit"
                 and "Address and search bar" in item.element_info.name]
    if not any(value == "chatgpt.com" or value.startswith("chatgpt.com/") for value in addresses):
        raise ValueError("The selected browser is not on chatgpt.com")
    return window


def _find_chatgpt_window(window_id):
    from pywinauto import Desktop

    if type(window_id) is int:
        try:
            return _chatgpt_window(window_id)
        except Exception:
            pass
    matches = []
    for item in Desktop(backend="uia").windows(visible_only=True):
        try:
            matches.append(_chatgpt_window(item.handle))
        except Exception:
            continue
    if len(matches) != 1:
        raise ValueError(f"Expected one open ChatGPT browser window; found {len(matches)}")
    return matches[0]


def _one(window, name, kind="Button"):
    matches = [item for item in window.descendants()
               if item.element_info.control_type == kind and item.element_info.name == name]
    if len(matches) != 1:
        raise ValueError(f"Expected one {name} control; found {len(matches)}")
    return matches[0]


def share_file(path, window_id, *, submit=True):
    """Upload exactly one file, verify its attachment, and request a review."""
    try:
        source = Path(path).expanduser().resolve(strict=True)
        if not source.is_file() or source.stat().st_size > 16_000_000:
            raise ValueError("Choose one existing file up to 16 MB")
        window = _find_chatgpt_window(window_id)
        window_id = window.handle
        window.set_focus()
        before = {item.element_info.name for item in window.descendants()
                  if item.element_info.control_type == "Text"
                  and item.element_info.name.lower().endswith(source.suffix.lower())}
        _one(window, "Add files and more").click_input()
        choices = []
        deadline = monotonic() + 5
        while monotonic() < deadline:
            choices = [item for item in window.descendants()
                       if item.element_info.control_type == "Button"
                       and "Upload from computer" in item.element_info.name]
            if choices:
                break
            sleep(0.1)
        if len(choices) != 1:
            raise ValueError("ChatGPT upload option is unavailable")
        choices[0].click_input()

        import ctypes
        from pywinauto import Desktop
        from pywinauto.keyboard import send_keys

        dialog = None
        deadline = monotonic() + 5
        while monotonic() < deadline:
            candidate = Desktop(backend="uia").window(
                handle=ctypes.windll.user32.GetForegroundWindow()
            )
            if candidate.element_info.class_name == "#32770":
                dialog = candidate
                break
            sleep(0.1)
        if dialog is None:
            raise ValueError("Native file picker did not open")
        filename = dialog.child_window(auto_id="1148", control_type="Edit")
        filename.set_edit_text(str(source))
        filename.type_keys("{ENTER}")

        attached = False
        deadline = monotonic() + 15
        while monotonic() < deadline:
            window = _chatgpt_window(window_id)
            names = {item.element_info.name for item in window.descendants()
                     if item.element_info.control_type == "Text"}
            attached = any(name not in before and name.lower().startswith(source.stem.lower())
                           and name.lower().endswith(source.suffix.lower()) for name in names)
            if attached:
                break
            sleep(0.25)
        if not attached:
            raise ValueError("The uploaded file is not visible in the composer")
        composer = _one(window, "Ask ChatGPT", "Edit")
        composer.click_input()
        send_keys("^a")
        send_keys("Please review the attached HTML file and list concrete problems and fixes.",
                  with_spaces=True, vk_packet=True)
        if not submit:
            return {"ok": True, "attached": True, "submitted": False,
                    "path": str(source), "message": "Whole file attached and review request prepared."}
        _one(window, "Send").click_input()
        return {"ok": True, "attached": True, "submitted": True,
                "path": str(source),
                "message": "Whole file sent to ChatGPT for review; inspect the reply in the browser."}
    except Exception as exc:
        return {"ok": False, "message": f"File review share failed: {type(exc).__name__}: {exc}"}
