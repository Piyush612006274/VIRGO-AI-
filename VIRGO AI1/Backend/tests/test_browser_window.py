from virgo.capabilities.browser import interactive as browser


def test_normal_window_followups_use_accessibility(monkeypatch):
    calls = []
    controls = [
        {"name": "Name", "type": "Edit", "rectangle": [10, 10, 110, 30]},
        {"name": "Next", "type": "Hyperlink", "rectangle": [10, 40, 110, 60]},
    ]

    def desktop(name, args):
        calls.append((name, args))
        if name == "desktop_observe":
            return {"ok": True, "observation": {"title": "Example - Edge", "foreground": True,
                    "controls": controls}}
        return {"ok": True}

    monkeypatch.setattr("virgo.capabilities.desktop.interactive.perform", desktop)
    monkeypatch.setattr(browser, "_gui_window_id", 42)
    assert browser.perform("browser_read", {})["links"] == [{"label": "Next"}]
    assert browser.perform("browser_fill", {"label": "Name", "text": "Ada"})["ok"]
    assert browser.perform("browser_press", {"label": "Name"})["ok"]
    assert browser.perform("browser_press", {})["ok"]
    assert ("desktop_hotkey", {"window_id": 42, "keys": ["enter"]}) in calls
    assert not browser.perform("browser_wait", {"seconds": 0})["ok"]
    assert browser.perform("browser_click", {"label": "Next"})["ok"]
    assert browser.perform("open_website", {"url": "https://example.com"})["ok"]
    assert browser.perform("browser_new_tab", {})["ok"]
    assert browser.perform("browser_scroll", {"pixels": 600})["ok"]
    assert ("desktop_scroll", {"window_id": 42, "amount": 5}) in calls
    assert ("desktop_hotkey", {"window_id": 42, "keys": ["ctrl", "t"]}) in calls
    assert browser.perform("browser_back", {})["ok"]
    assert ("desktop_hotkey", {"window_id": 42, "keys": ["ctrl", "l"]}) in calls
    assert ("desktop_hotkey", {"window_id": 42, "keys": ["alt", "left"]}) in calls
    assert browser.perform("browser_detach", {})["ok"]


def test_normal_window_login_handoff_and_resume(monkeypatch):
    controls = [{"name": "Email", "type": "Edit", "rectangle": [10, 40, 110, 60]},
                {"name": "Password", "type": "Edit", "rectangle": [10, 10, 110, 30]}]

    def desktop(name, args):
        return {"ok": True, "observation": {"title": "Sign in", "foreground": True,
                "controls": controls}}

    monkeypatch.setattr("virgo.capabilities.desktop.interactive.perform", desktop)
    monkeypatch.setattr(browser, "_gui_window_id", 42)
    assert browser.perform("browser_read", {})["handoff_required"] == "login"
    assert browser.perform("browser_fill", {"label": "Email", "text": "user@example.com"})["ok"]
    filled = browser.perform("browser_fill", {"label": "Password", "text": "hidden"})
    assert filled["ok"] and "hidden" not in str(filled)
    controls.clear()
    assert browser.perform("browser_resume", {})["ok"]
    assert browser.perform("browser_detach", {})["ok"]


def test_normal_window_tabs_are_available(monkeypatch):
    class Tab:
        def __init__(self, title, selected=False):
            self.title = title
            self.selected = selected
            self.clicked = False

        def window_text(self):
            return self.title

        def is_selected(self):
            return self.selected

        def click_input(self):
            self.clicked = True

    tabs = [Tab("First"), Tab("ChatGPT", True)]
    monkeypatch.setattr(browser, "_gui_tab_items", lambda: tabs)
    monkeypatch.setattr(browser, "_gui_window_id", 42)
    monkeypatch.setattr("virgo.capabilities.desktop.interactive.perform", lambda *a: {
        "ok": True, "observation": {"title": "ChatGPT - Brave", "foreground": True,
                                 "controls": []}})
    listed = browser.perform("browser_tabs", {})
    assert listed["ok"] and [tab["title"] for tab in listed["tabs"]] == ["First", "ChatGPT"]
    assert listed["tabs"][1]["selected"] is True
    assert browser.perform("browser_select_tab", {"index": 0})["ok"]
    assert tabs[0].clicked
    assert not browser.perform("browser_select_tab", {"index": 5})["ok"]
    assert browser.perform("browser_detach", {})["ok"]
