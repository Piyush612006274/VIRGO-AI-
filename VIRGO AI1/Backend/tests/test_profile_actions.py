from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action
from virgo.capabilities.tools.profile_actions import context


def test_profile_is_saved_and_reloaded(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_DATA_DIRECTORY", str(tmp_path))
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"pdf")
    assert any(item["name"] == "profile_get" for item in DECLARATIONS)
    assert execute_action("profile_set", {"field": "email", "value": "owner@example.com"})["ok"]
    assert execute_action("profile_set", {"field": "resume_path", "value": str(resume)})["ok"]
    assert execute_action("profile_get", {})["profile"]["email"] == "owner@example.com"
    assert "owner@example.com" in context()
    assert not execute_action("profile_set", {"field": "password", "value": "secret"})["ok"]
