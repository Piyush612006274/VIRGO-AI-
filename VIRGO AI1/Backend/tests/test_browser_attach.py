"""Local Edge CDP integration; uses an isolated profile and local web server."""
import functools
import http.server
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from virgo.capabilities.browser.interactive import close, perform


def test_existing_edge_tab_followups(tmp_path):
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    if not edge.is_file():
        pytest.skip("Edge is not installed")
    (tmp_path / "index.html").write_text(
        '<html><title>First</title><body><label>Name <input aria-label="Name"></label>'
        '<label>Resume <input type="file" aria-label="Resume"></label>'
        '<p id="attached"></p><script>document.querySelector("input[type=file]").onchange = '
        'e => document.querySelector("#attached").textContent = e.target.files[0].name</script>'
        '<a href="/next.html">Next page</a></body></html>', encoding="utf-8"
    )
    (tmp_path / "next.html").write_text(
        '<html><title>Second</title><body>Second page</body></html>', encoding="utf-8"
    )
    (tmp_path / "login.html").write_text(
        '<html><title>Sign in</title><body><input type="password" aria-label="Password"></body></html>', encoding="utf-8"
    )
    (tmp_path / "otp.html").write_text(
        '<html><title>Code</title><body><input autocomplete="one-time-code" aria-label="Code"></body></html>', encoding="utf-8"
    )
    (tmp_path / "captcha.html").write_text(
        '<html><title>Check</title><body>Complete the CAPTCHA</body></html>', encoding="utf-8"
    )
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([
        str(edge), "--headless=new", f"--remote-debugging-port={port}",
        f"--user-data-dir={tmp_path / 'edge-profile'}", "--no-first-run", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        attached = None
        for _ in range(30):
            attached = perform("browser_attach", {"port": port})
            if attached["ok"]:
                break
            time.sleep(0.3)
        assert attached["ok"], attached
        tabs = perform("browser_tabs", {})
        assert tabs["ok"] and tabs["tabs"]
        assert perform("browser_select_tab", {"index": 0})["ok"]
        url = f"http://127.0.0.1:{server.server_port}/index.html"
        assert perform("open_website", {"url": url})["title"] == "First"
        assert perform("browser_read", {})["title"] == "First"
        assert perform("browser_fill", {"label": "Name", "text": "Ada"})["ok"]
        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"test file")
        assert perform("browser_upload", {"label": "Resume", "path": str(resume)})["ok"]
        assert "resume.pdf" in perform("browser_read", {})["page_text_untrusted"]
        assert perform("browser_click", {"label": "Next page"})["title"] == "Second"
        back = perform("browser_back", {})
        assert back.get("title") == "First", back
        for path, reason in (("login.html", "login"), ("otp.html", "otp"), ("captcha.html", "human_verification")):
            pause = perform("open_website", {"url": f"http://127.0.0.1:{server.server_port}/{path}"})
            assert pause["paused"] and pause["handoff_required"] == reason
            assert perform("browser_resume", {})["paused"]
            assert not perform("browser_click", {"label": "Next page"})["ok"]
        from virgo.capabilities.browser import interactive as browser
        browser._worker.submit(lambda: browser._attached_page.goto(url)).result()
        assert perform("browser_resume", {})["ok"]
        assert perform("browser_detach", {})["ok"]
    finally:
        close()
        server.shutdown()
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
