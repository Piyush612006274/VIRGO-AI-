"""Opt-in draft acceptance: RUN_LIVE_NETLIFY=1 with Netlify credentials set."""
import os
import urllib.request
import uuid

import pytest

from virgo.capabilities.agents.deployment import deploy_netlify


@pytest.mark.skipif(os.environ.get("RUN_LIVE_NETLIFY") != "1", reason="Live draft deploy is opt-in")
def test_live_netlify_draft_preview(tmp_path):
    if not os.environ.get("NETLIFY_AUTH_TOKEN") or not os.environ.get("NETLIFY_SITE_ID"):
        pytest.skip("NETLIFY_AUTH_TOKEN and NETLIFY_SITE_ID are required")
    marker = "virgo-draft-" + uuid.uuid4().hex
    (tmp_path / "index.html").write_text(f"<!doctype html><title>{marker}</title>", encoding="utf-8")
    result = deploy_netlify(tmp_path, authorized=True)
    assert result.state == "ready" and result.url and result.url.startswith("https://")
    with urllib.request.urlopen(result.url, timeout=30) as response:
        assert marker.encode() in response.read()
