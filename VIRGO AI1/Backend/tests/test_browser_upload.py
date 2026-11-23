from virgo.capabilities.browser import interactive as browser
from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action


def test_upload_attaches_file_without_submitting(tmp_path, monkeypatch):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-test")
    attached = []

    class Input:
        def count(self):
            return 1

        def get_attribute(self, name):
            return "file" if name == "type" else None

        def set_input_files(self, path):
            attached.append(path)

    class Page:
        url = "https://example.test/jobs/apply"

        def is_closed(self):
            return False

        def set_default_timeout(self, value):
            pass

        def get_by_label(self, label, exact):
            assert label == "Resume" and exact
            return Input()

    page = Page()
    context = type("Context", (), {"pages": [page]})()
    page.context = context
    fake_browser = type("Browser", (), {"contexts": [context]})()
    monkeypatch.setattr(browser, "_gui_window_id", None)
    monkeypatch.setattr(browser, "_use_attached", True)
    monkeypatch.setattr(browser, "_attached_browser", fake_browser)
    monkeypatch.setattr(browser, "_attached_page", page)
    monkeypatch.setattr(browser, "_handoff", None)

    assert any(item["name"] == "browser_upload" for item in DECLARATIONS)
    result = execute_action("browser_upload", {"path": str(resume), "label": "Resume"})
    assert result["ok"] and result["filename"] == "resume.pdf", result
    assert attached == [str(resume)]


def test_upload_requires_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "_gui_window_id", 42)
    result = execute_action("browser_upload", {"path": str(tmp_path / "missing.pdf")})
    assert not result["ok"]
