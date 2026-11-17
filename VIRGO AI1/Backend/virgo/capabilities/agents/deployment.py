"""Explicitly authorized static-site deployment to an existing Netlify site."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DeploymentResult:
    provider: str
    deploy_id: str
    state: str
    url: str | None
    published: bool


def deploy_netlify(
    publish_directory: Path | str,
    *,
    site_id: str | None = None,
    authorized: bool,
    production: bool = False,
    token: str | None = None,
    opener=None,
) -> DeploymentResult:
    """Upload a built static directory; production requires separate authorization."""
    if not authorized:
        raise PermissionError("Deployment requires explicit user authorization")
    if production:
        raise PermissionError("Production publishing is not supported by this workflow")
    token = token or os.environ.get("NETLIFY_AUTH_TOKEN")
    if not token or token.startswith("replace_with_"):
        raise ValueError("NETLIFY_AUTH_TOKEN is required")
    site_id = site_id or os.environ.get("NETLIFY_SITE_ID")
    if not site_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-." for char in site_id):
        raise ValueError("An existing Netlify site ID is required")
    root = Path(publish_directory).expanduser().resolve(strict=True)
    if not root.is_dir() or not (root / "index.html").is_file():
        raise ValueError("Publish directory must contain index.html")
    files = [path for path in root.rglob("*") if path.is_file() and not path.is_symlink()]
    if len(files) > 25000:
        raise ValueError("Netlify file limit exceeded")
    if any(path.name.startswith(".env") or ".git" in path.parts for path in files):
        raise ValueError("Publish directory contains secrets or repository metadata")
    contents = {"/" + path.relative_to(root).as_posix(): path.read_bytes() for path in files}
    digests = {name: hashlib.sha1(data).hexdigest() for name, data in contents.items()}
    by_hash = {digest: name for name, digest in digests.items()}
    open_request = opener or urllib.request.urlopen
    endpoint = "https://api.netlify.com/api/v1/sites/" + urllib.parse.quote(site_id) + "/deploys"
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    request = urllib.request.Request(
        endpoint, json.dumps({"files": digests, "draft": True}).encode(), headers, method="POST"
    )
    try:
        with open_request(request, timeout=60) as response:
            payload = json.load(response)
        deploy_id = payload["id"]
        if payload.get("draft") is not True:
            raise ValueError("Netlify did not confirm a draft deploy")
        for digest in payload.get("required", []):
            name = by_hash.get(digest)
            if name is None:
                raise ValueError("Netlify requested an unknown file digest")
            upload = urllib.request.Request(
                "https://api.netlify.com/api/v1/deploys/" + urllib.parse.quote(deploy_id) +
                "/files/" + urllib.parse.quote(name.lstrip("/"), safe="/"),
                contents[name],
                {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"},
                method="PUT",
            )
            with open_request(upload, timeout=60):
                pass
        state = payload.get("state", "unknown")
        for _ in range(60):
            if state in {"ready", "error", "failed"}:
                break
            time.sleep(1)
            status_request = urllib.request.Request(
                "https://api.netlify.com/api/v1/deploys/" + urllib.parse.quote(deploy_id),
                headers={"Authorization": "Bearer " + token},
            )
            with open_request(status_request, timeout=30) as response:
                payload = json.load(response)
            if payload.get("draft") is not True:
                raise ValueError("Netlify draft status could not be verified")
            state = payload.get("state", "unknown")
    except (urllib.error.HTTPError, urllib.error.URLError, KeyError, ValueError) as error:
        raise RuntimeError("Netlify deployment failed: " + str(error)) from error
    url = payload.get("deploy_ssl_url")
    if state == "ready" and (not isinstance(url, str) or not url.startswith("https://")):
        raise RuntimeError("Netlify draft is ready but has no HTTPS preview URL")
    return DeploymentResult("netlify", deploy_id, state, url, state == "ready")
