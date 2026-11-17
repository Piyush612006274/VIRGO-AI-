import io
import json
import hashlib

import pytest

from virgo.capabilities.agents.deployment import deploy_netlify


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def test_netlify_draft_deployment_with_mock_api(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Ready</h1>", encoding="utf-8")
    requests = []

    def open_request(request, timeout):
        requests.append(request)
        if len(requests) == 1:
            digest = hashlib.sha1(b"<h1>Ready</h1>").hexdigest()
            assert json.loads(request.data) == {"draft": True, "files": {"/index.html": digest}}
            assert request.full_url.endswith("/deploys")
            assert request.get_header("Authorization") == "Bearer test-token"
            return Response(json.dumps({"id": "deploy-1", "state": "uploading", "draft": True,
                                        "required": [digest]}).encode())
        if len(requests) == 2:
            assert request.get_method() == "PUT"
            assert request.full_url.endswith("/deploys/deploy-1/files/index.html")
            assert request.data == b"<h1>Ready</h1>"
            return Response(b"{}")
        if len(requests) == 3:
            assert request.get_method() == "GET"
            return Response(json.dumps({"id": "deploy-1", "state": "ready", "draft": True,
                                        "deploy_ssl_url": "https://preview.example"}).encode())
        raise AssertionError("Unexpected API request")

    result = deploy_netlify(tmp_path, site_id="site-1", authorized=True,
                            token="test-token", opener=open_request)
    assert result.published and result.url == "https://preview.example"


def test_netlify_refuses_response_without_draft_flag(tmp_path):
    (tmp_path / "index.html").write_text("ready", encoding="utf-8")
    def open_request(request, timeout):
        return Response(json.dumps({"id": "deploy-1", "state": "ready", "draft": False}).encode())
    with pytest.raises(RuntimeError, match="draft"):
        deploy_netlify(tmp_path, site_id="site-1", authorized=True,
                       token="test-token", opener=open_request)


def test_netlify_requires_authorization_and_credentials(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("ready", encoding="utf-8")
    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    with pytest.raises(PermissionError):
        deploy_netlify(tmp_path, site_id="site-1", authorized=False)
    with pytest.raises(ValueError, match="NETLIFY_AUTH_TOKEN"):
        deploy_netlify(tmp_path, site_id="site-1", authorized=True)
    with pytest.raises(PermissionError):
        deploy_netlify(tmp_path, site_id="site-1", authorized=True, production=True, token="test")
