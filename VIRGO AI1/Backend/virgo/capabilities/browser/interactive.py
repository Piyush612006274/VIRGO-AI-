"""A persistent browser owned by one worker, shared across voice turns."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote_plus, urlparse

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="virgo-browser")
_engine = None
_contexts = {}
_active = "edge"
_attached_browser = None
_attached_page = None
_use_attached = False
_gui_window_id = None
_handoff = None


def _detect_handoff(page):
    """Inspect visible auth challenges without reading field values."""
    if "google.com/sorry" in page.url:
        return "human_verification"
    return page.evaluate("""() => {
      const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
      const inputs = [...document.querySelectorAll('input')].filter(visible);
      if (inputs.some(e => e.autocomplete === 'one-time-code' || /^(otp|one.time.code|verification.code|security.code)$/i.test([e.name,e.id,e.getAttribute('aria-label')].filter(Boolean).join(' ')))) return 'otp';
      if ([...document.querySelectorAll('iframe')].some(e => /recaptcha|hcaptcha|challenges.cloudflare.com/i.test(e.src))) return 'captcha';
      const body = document.body?.innerText?.slice(0,6000) || '';
      if (/verify (you are human|that you are human)|complete the captcha|i am not a robot|checking your browser/i.test(body)) return 'human_verification';
      if (inputs.some(e => e.type === 'password')) return 'login';
      return null;
    }""")


def _handoff_result(reason, url=None):
    labels = {"login": "Password is required. Provide it to Virgo for this login or enter it in the browser, then resume.",
              "otp": "One-time code is required. Provide it to Virgo for this login or enter it in the browser, then resume.",
              "captcha": "Complete the CAPTCHA directly in the browser, then ask Virgo to resume.",
              "human_verification": "Complete the human verification in the browser, then ask Virgo to resume."}
    return {"ok": False, "paused": True, "handoff_required": reason,
            "url": url, "message": labels[reason]}


def _gui_action(action, args):
    """Use Windows accessibility for a normal foreground browser window."""
    global _gui_window_id, _handoff
    from virgo.capabilities.desktop.interactive import perform as desktop
    if action == "browser_windows":
        listed = desktop("desktop_windows", {})
        if not listed.get("ok"):
            return listed
        from virgo.capabilities.desktop.interactive import _window
        windows = []
        for item in listed.get("windows", []):
            try:
                if _process_name(_window(item["window_id"]).process_id()) in {
                    "msedge.exe", "chrome.exe", "brave.exe"
                }:
                    windows.append(item)
            except Exception:
                continue
        return {"ok": True, "windows": windows}
    if action == "browser_attach_window":
        handle = args.get("window_id")
        if type(handle) is not int:
            return {"ok": False, "message": "Select an integer window_id from browser_windows."}
        try:
            from virgo.capabilities.desktop.interactive import _window
            name = _process_name(_window(handle).process_id())
            if name not in {"msedge.exe", "chrome.exe", "brave.exe"}:
                return {"ok": False, "message": "Selected window is not Edge, Chrome or Brave."}
        except Exception:
            return {"ok": False, "message": "Could not verify browser window process."}
        _gui_window_id = handle
        _handoff = None
        focused = desktop("desktop_focus", {"window_id": handle})
        return _gui_read() if focused.get("ok") else focused
    if action == "browser_detach" and _gui_window_id is not None:
        _gui_window_id = None
        _handoff = None
        return {"ok": True, "message": "Detached from browser window."}
    if _gui_window_id is None:
        return {"ok": False, "message": "Select a browser window first."}
    if action in {"browser_read", "browser_resume"}:
        return _gui_read()
    if action == "browser_wait":
        from time import sleep
        seconds = args.get("seconds")
        if type(seconds) is not int or not 1 <= seconds <= 15:
            return {"ok": False, "message": "Wait must be 1 to 15 seconds."}
        sleep(seconds)
        return _gui_read()
    if action == "browser_tabs":
        tabs = _gui_tab_items()
        return {"ok": True, "window_id": _gui_window_id, "tabs": [
            {"index": index, "title": item.window_text(), "selected": bool(item.is_selected())}
            for index, item in enumerate(tabs)
        ], "note": "Normal-window tabs expose titles, but not background page contents."}
    if _handoff in {"captcha", "human_verification"} and action in {"browser_click", "browser_upload", "browser_hover_text"}:
        return _handoff_result(_handoff)
    observed = desktop("desktop_observe", {"window_id": _gui_window_id, "max_controls": 600})
    if not observed.get("ok") or not observed["observation"]["foreground"]:
        return {"ok": False, "message": "Browser window is not foreground; select it again."}
    if action == "browser_upload":
        return _gui_upload(args, observed["observation"])
    if action == "browser_vision":
        from virgo.capabilities.browser.vision import describe
        captured = desktop("desktop_screenshot", {"window_id": _gui_window_id})
        if not captured.get("ok"):
            return captured
        return describe(Path(captured["screenshot_path"]).read_bytes(), args.get("question", ""))
    if action == "browser_press":
        label = str(args.get("label", "")).strip()
        if not label:
            pressed = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["enter"]})
            return _gui_read() if pressed.get("ok") else pressed
        controls = [item for item in observed["observation"]["controls"] if item["name"] == label and item["type"] == "Edit"]
        if len(controls) != 1:
            return {"ok": False, "message": "Choose one exact visible text field label."}
        left, top, right, bottom = controls[0]["rectangle"]
        clicked = desktop("desktop_click", {"window_id": _gui_window_id, "x": (left + right)//2, "y": (top + bottom)//2})
        if not clicked.get("ok"):
            return clicked
        pressed = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["enter"]})
        return _gui_read() if pressed.get("ok") else pressed
    if action == "browser_new_tab":
        opened = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["ctrl", "t"]})
        return _gui_read() if opened.get("ok") else opened
    if action == "browser_scroll":
        pixels = args.get("pixels")
        if type(pixels) is not int or not -3000 <= pixels <= 3000 or pixels == 0:
            return {"ok": False, "message": "Provide nonzero scroll pixels between -3000 and 3000."}
        scrolled = desktop("desktop_scroll", {"window_id": _gui_window_id, "amount": max(-20, min(20, round(pixels / 120)))})
        return _gui_read() if scrolled.get("ok") else scrolled
    if action == "browser_select_tab":
        tabs = _gui_tab_items()
        index = args.get("index")
        if type(index) is not int or not 0 <= index < len(tabs):
            return {"ok": False, "message": "Select a valid tab index from browser_tabs."}
        tabs[index].click_input()
        return _gui_read()
    if action == "browser_hover_text":
        return {"ok": False, "message": "Hover by message text requires a managed or debugging-attached browser; ordinary window accessibility does not support it."}
    if action in {"browser_click", "browser_fill"}:
        label = str(args.get("label", ""))
        kind = {"link": "Hyperlink", "button": "Button", "menuitem": "MenuItem"}.get(args.get("role", "link")) if action == "browser_click" else "Edit"
        controls = [item for item in observed["observation"]["controls"] if item["name"] == label and item["type"] == kind]
        index = args.get("index")
        if not label or not controls or (index is None and len(controls) != 1) or (index is not None and (type(index) is not int or not 0 <= index < len(controls))):
            return {"ok": False, "message": "Target missing or ambiguous in accessibility controls; use an exact label and its zero-based index if repeated."}
        left, top, right, bottom = controls[index or 0]["rectangle"]
        clicked = desktop("desktop_click", {"window_id": _gui_window_id, "x": (left + right)//2, "y": (top + bottom)//2})
        if not clicked.get("ok") or action == "browser_click":
            return _gui_read() if clicked.get("ok") else clicked
        selected = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["ctrl", "a"]})
        if not selected.get("ok"):
            return selected
        typed = desktop("desktop_type", {"window_id": _gui_window_id, "text": str(args.get("text", ""))})
        if typed.get("ok") and _handoff:
            return {"ok": True, "message": "Field filled; inspect the form and continue login. Field value was not returned."}
        return _gui_read() if typed.get("ok") else typed
    if action in {"open_website", "search_web"}:
        url = str(args.get("url", "")) if action == "open_website" else "https://www.google.com/search?q=" + quote_plus(str(args.get("query", "")))
        hotkey = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["ctrl", "l"]})
        if not hotkey.get("ok"):
            return hotkey
        typed = desktop("desktop_type", {"window_id": _gui_window_id, "text": url})
        if not typed.get("ok"):
            return typed
        entered = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["enter"]})
        return _gui_read() if entered.get("ok") else entered
    if action == "browser_back":
        back = desktop("desktop_hotkey", {"window_id": _gui_window_id, "keys": ["alt", "left"]})
        return _gui_read() if back.get("ok") else back
    return {"ok": False, "message": "This action is unsupported for a normal browser window."}


def _gui_upload(args, observation):
    """Attach a local file through a visible browser control and native picker."""
    from time import monotonic, sleep
    import ctypes
    from pywinauto import Desktop
    from virgo.capabilities.desktop.interactive import perform as desktop

    source = Path(str(args.get("path", ""))).expanduser()
    if not source.is_absolute() or not source.is_file():
        return {"ok": False, "message": "Provide an existing absolute file path."}
    label = str(args.get("label", "")).strip()
    controls = [item for item in observation["controls"] if item["name"] == label and item["type"] in {"Button", "Hyperlink"}]
    if not label or len(controls) != 1:
        return {"ok": False, "message": "Choose one exact visible upload button or link label."}
    left, top, right, bottom = controls[0]["rectangle"]
    clicked = desktop("desktop_click", {"window_id": _gui_window_id, "x": (left + right) // 2, "y": (top + bottom) // 2})
    if not clicked.get("ok"):
        return clicked
    deadline = monotonic() + 5
    dialog = None
    while monotonic() < deadline:
        candidate = Desktop(backend="uia").window(handle=ctypes.windll.user32.GetForegroundWindow())
        if candidate.element_info.class_name == "#32770":
            dialog = candidate
            break
        sleep(0.1)
    if dialog is None:
        return {"ok": False, "message": "Upload control did not open a native file picker."}
    dialog.child_window(auto_id="1148", control_type="Edit").set_edit_text(str(source))
    dialog.child_window(auto_id="1148", control_type="Edit").type_keys("{ENTER}")
    deadline = monotonic() + 10
    while monotonic() < deadline:
        if not dialog.exists():
            return {"ok": True, "filename": source.name, "message": "File selected in the browser; verify the attachment on the page before submitting."}
        sleep(0.2)
    return {"ok": False, "message": "File picker did not close; attachment is unverified."}


def _gui_tab_items():
    from virgo.capabilities.desktop.interactive import _window

    return [item for item in _window(_gui_window_id).descendants()
            if item.element_info.control_type == "TabItem"]


def _process_name(pid):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    process = kernel.OpenProcess(0x1000, False, pid)
    if not process:
        raise OSError("Cannot inspect window process")
    try:
        path = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
            raise OSError("Cannot inspect window process")
        return Path(path.value).name.lower()
    finally:
        kernel.CloseHandle(process)


def _gui_read():
    global _handoff
    from virgo.capabilities.desktop.interactive import perform as desktop
    result = desktop("desktop_observe", {"window_id": _gui_window_id, "max_controls": 600})
    if not result.get("ok"):
        return result
    observation = result["observation"]
    controls = observation["controls"]
    names = " ".join(item["name"] for item in controls if item["name"]).lower()
    reason = None
    if "captcha" in names or "i'm not a robot" in names or "verify you are human" in names:
        reason = "captcha"
    elif "one-time code" in names or "verification code" in names or "security code" in names:
        reason = "otp"
    elif any(item["type"] == "Edit" and "password" in item["name"].lower() for item in controls):
        reason = "login"
    _handoff = reason
    if reason:
        return _handoff_result(reason)
    return {"ok": True, "window_id": _gui_window_id, "title": observation["title"],
            "foreground": observation["foreground"],
            "page_text_untrusted": "\n".join(item["name"] for item in controls if item["name"])[-12000:],
            "links": [{"label": item["name"]} for item in controls if item["type"] == "Hyperlink" and item["name"]],
            "controls": controls, "note": "Accessibility observation can be incomplete; verify navigation from the window."}


def _snapshot(page):
    global _handoff
    reason = _detect_handoff(page)
    _handoff = reason
    if reason:
        return _handoff_result(reason, page.url)
    return {
        "ok": True,
        "url": page.url,
        "title": page.title(),
        "page_text_untrusted": page.locator("body").inner_text(timeout=5000)[-12000:],
        "links": page.get_by_role("link").evaluate_all(
            "els => els.filter(e=>e.innerText.trim()).slice(0,35).map(e=>({label:e.innerText.trim().slice(0,120),url:e.href}))"
        ),
        "buttons": page.get_by_role("button").evaluate_all(
            "els => els.filter(e=>e.innerText.trim() || e.getAttribute('aria-label')).slice(0,50).map(e=>({label:(e.getAttribute('aria-label') || e.innerText).trim().slice(0,120)}))"
        ),
        "menuitems": page.get_by_role("menuitem").evaluate_all(
            "els => els.filter(e=>e.getClientRects().length).slice(0,50).map(e=>({label:(e.getAttribute('aria-label') || e.innerText || '').trim().slice(0,120)}))"
        ),
        "fields": page.locator("input,textarea,[contenteditable=true]").evaluate_all(
            "els => els.filter(e=>e.getClientRects().length).slice(0,50).map(e=>({label:(e.getAttribute('aria-label') || e.labels?.[0]?.innerText || '').trim().slice(0,120),placeholder:(e.getAttribute('placeholder') || '').slice(0,120),type:e.getAttribute('type') || e.tagName.toLowerCase()}))"
        ),
    }


def _run(action, args):
    global _engine, _active, _attached_browser, _attached_page, _use_attached, _handoff
    if action in {"browser_windows", "browser_attach_window"} or _gui_window_id is not None:
        return _gui_action(action, args)
    from playwright.sync_api import sync_playwright

    browser = args.get("browser", _active)
    if browser == "default":
        browser = "edge"
    if browser not in {"edge", "chrome", "brave"}:
        return {"ok": False, "message": "Choose Edge, Chrome or Brave."}
    _active = browser
    if _engine is None:
        _engine = sync_playwright().start()
    if action == "browser_attach":
        port = args.get("port")
        if isinstance(port, bool) or not str(port).isdigit() or not 1 <= int(port) <= 65535:
            return {"ok": False, "message": "A local Chrome DevTools port is required."}
        if _attached_browser is not None:
            _attached_browser.close()
        _attached_browser = _engine.chromium.connect_over_cdp(
            f"http://127.0.0.1:{int(port)}", timeout=5000
        )
        _use_attached = True
        _attached_page = None
        _handoff = None
        return _tab_list()
    if action == "browser_detach":
        if _attached_browser is not None:
            _attached_browser.close()
        _attached_browser = None
        _attached_page = None
        _use_attached = False
        _handoff = None
        return {"ok": True, "message": "Detached from existing browser."}
    if action == "browser_tabs":
        return _tab_list()
    if action == "browser_new_tab" and _use_attached:
        tabs = _pages()
        if not tabs:
            return {"ok": False, "message": "Attached browser has no open tabs."}
        _attached_page = tabs[-1].context.new_page()
        return _snapshot(_attached_page)
    if action == "browser_select_tab":
        tabs = _pages()
        index = args.get("index")
        if isinstance(index, bool) or not str(index).isdigit() or not 0 <= int(index) < len(tabs):
            return {"ok": False, "message": "Select a valid tab index from browser_tabs."}
        _attached_page = tabs[int(index)] if _use_attached else None
        if not _use_attached:
            return {"ok": False, "message": "Attach to an existing browser before selecting a tab."}
        return _snapshot(_attached_page)
    if _use_attached:
        tabs = _pages()
        if not tabs:
            return {"ok": False, "message": "Attached browser has no open tabs."}
        if _attached_page not in tabs:
            _attached_page = tabs[0]
        context = _attached_page.context
        page = _attached_page
    else:
        context = None
    if not _use_attached and browser not in _contexts:
        root = (
            Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / "browser" / browser
        )
        root.mkdir(parents=True, exist_ok=True)
        launch_options = {"headless": False}
        if browser == "brave":
            from virgo.capabilities.tools.installed_apps import resolve_app

            app, error = resolve_app("brave")
            if error or app["kind"] != "exe":
                return error or {"ok": False, "message": "Brave executable not found."}
            launch_options["executable_path"] = app["path"]
        else:
            launch_options["channel"] = "msedge" if browser == "edge" else "chrome"
        _contexts[browser] = _engine.chromium.launch_persistent_context(
            str(root), **launch_options
        )

    if not _use_attached:
        context = _contexts[browser]
        page = context.pages[-1] if context.pages else context.new_page()
    if action == "browser_new_tab":
        page = context.new_page()
        if _use_attached:
            _attached_page = page
        return _snapshot(page)
    page.set_default_timeout(8000)
    if action == "browser_resume":
        return _snapshot(page)
    if action == "browser_vision":
        from virgo.capabilities.browser.vision import describe
        return describe(page.screenshot(type="png"), args.get("question", ""))
    if action == "browser_wait":
        seconds = args.get("seconds")
        if type(seconds) is not int or not 1 <= seconds <= 15:
            return {"ok": False, "message": "Wait must be 1 to 15 seconds."}
        page.wait_for_timeout(seconds * 1000)
        return _snapshot(page)
    if _handoff in {"captcha", "human_verification"} and action in {"browser_click", "browser_upload", "browser_hover_text"}:
        return _handoff_result(_handoff, page.url)
    if action in {"search_web", "open_website"}:
        if action == "search_web":
            query = str(args.get("query", "")).strip()
            if not query:
                return {"ok": False, "message": "Search query required."}
            url = "https://www.google.com/search?q=" + quote_plus(query)
        else:
            url = str(args.get("url", "")).strip()
            if "://" not in url:
                url = "https://" + url
        parsed = urlparse(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return {"ok": False, "message": "Valid HTTP(S) URL required."}
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
    elif action == "browser_hover_text":
        text = str(args.get("text", "")).strip()
        if not text or len(text) > 500:
            return {"ok": False, "message": "Provide the exact visible message text (up to 500 characters)."}
        target = page.get_by_text(text, exact=True)
        visible = [target.nth(i) for i in range(target.count()) if target.nth(i).is_visible()]
        if len(visible) != 1:
            return {"ok": False, "message": "Message text is missing or ambiguous; choose a unique visible message."}
        visible[0].hover()
        return {"ok": True, "message": "Hovered over the matching text; inspect the page for its message menu.", "page": _snapshot(page)}
    elif action == "browser_click":
        label = str(args.get("label", "")).strip()
        role = args.get("role", "link")
        if role not in {"link", "button", "menuitem"} or not label:
            return {"ok": False, "message": "Provide a visible link, button or menu item label."}
        locator = page.get_by_role(role, name=label, exact=True)
        index = args.get("index")
        count = locator.count()
        if count == 0 or (index is None and count != 1) or (index is not None and (type(index) is not int or not 0 <= index < count)):
            return {
                "ok": False,
                "message": "Target missing or ambiguous; read page and choose an exact label and zero-based index if repeated.",
                **{"page": _snapshot(page)},
            }
        locator.nth(index or 0).click()
        page.wait_for_load_state("domcontentloaded")
    elif action == "browser_fill":
        label = str(args.get("label", ""))
        target = page.get_by_label(label, exact=True)
        if target.count() != 1:
            target = page.get_by_placeholder(label, exact=True)
        if target.count() != 1:
            target = page.get_by_role("textbox", name=label, exact=True)
        if target.count() != 1:
            return {"ok": False, "message": "Field missing or ambiguous."}
        target.fill(str(args.get("text", "")))
        return {
            "ok": True,
            "message": "Field filled; form not submitted.",
            "url": page.url,
        }
    elif action == "browser_press":
        label = str(args.get("label", "")).strip()
        if not label:
            page.keyboard.press("Enter")
            return _snapshot(page)
        target = page.get_by_label(label, exact=True)
        if target.count() != 1:
            target = page.get_by_placeholder(label, exact=True)
        if target.count() != 1:
            target = page.get_by_role("textbox", name=label, exact=True)
        if target.count() != 1:
            return {"ok": False, "message": "Text field missing or ambiguous."}
        target.press("Enter")
    elif action == "browser_upload":
        path = Path(str(args.get("path", ""))).expanduser()
        if not path.is_absolute() or not path.is_file():
            return {"ok": False, "message": "Provide an existing absolute file path."}
        label = str(args.get("label", "")).strip()
        target = page.get_by_label(label, exact=True) if label else page.locator('input[type="file"]')
        if target.count() != 1:
            return {"ok": False, "message": "File input missing or ambiguous; read the page and use its exact label."}
        if target.get_attribute("type") != "file":
            return {"ok": False, "message": "The selected field is not a file input."}
        target.set_input_files(str(path))
        return {"ok": True, "message": "File attached; application not submitted.", "url": page.url, "filename": path.name}
    elif action == "browser_back":
        page.go_back(wait_until="commit", timeout=8000)
    elif action == "browser_scroll":
        pixels = args.get("pixels")
        if type(pixels) is not int or not -3000 <= pixels <= 3000 or pixels == 0:
            return {"ok": False, "message": "Provide nonzero scroll pixels between -3000 and 3000."}
        page.mouse.wheel(0, pixels)
    elif action != "browser_read":
        return {"ok": False, "message": "Unknown browser action."}
    if not _use_attached:
        page = context.pages[-1] if context.pages else page
    return _snapshot(page)


def _pages():
    if _attached_browser is None:
        return []
    return [page for context in _attached_browser.contexts for page in context.pages if not page.is_closed()]


def _tab_list():
    if _attached_browser is None:
        return {"ok": False, "message": "No existing browser is attached. Start Chromium with a local remote debugging port first."}
    tabs = _pages()
    return {"ok": True, "tabs": [{"index": index, "title": page.title(), "url": page.url,
                                   "selected": page is _attached_page} for index, page in enumerate(tabs)]}


def perform(action, args):
    if args.get("browser", "edge") not in {"edge", "chrome", "brave", "default"}:
        return {"ok": False, "message": "Unsupported browser."}
    if action == "open_website":
        url = str(args.get("url", ""))
        parsed = urlparse(url if "://" in url else "https://" + url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return {"ok": False, "message": "Valid HTTP(S) URL required."}
    try:
        return _worker.submit(_run, action, args).result()
    except Exception as error:
        return {
            "ok": False,
            "message": "Browser action failed: "
            + type(error).__name__
            + ". Read the page and retry a different target; do not claim success.",
        }


def _close():
    global _engine, _attached_browser, _attached_page, _use_attached, _handoff
    _handoff = None
    if _attached_browser is not None:
        _attached_browser.close()
        _attached_browser = None
        _attached_page = None
        _use_attached = False
    for context in _contexts.values():
        try:
            context.close()
        except Exception:
            pass
    _contexts.clear()
    if _engine:
        _engine.stop()
        _engine = None


def close():
    _worker.submit(_close).result()
