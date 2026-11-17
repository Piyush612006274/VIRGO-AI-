"""Opt-in real installer acceptance: RUN_LIVE_WINGET=1 pytest this file."""
import os
import shutil
import time
from pathlib import Path

import pytest

from virgo.capabilities.tools import terminal


@pytest.mark.skipif(os.environ.get("RUN_LIVE_WINGET") != "1", reason="Live install is opt-in")
def test_real_winget_install_and_receipt():
    if not shutil.which("winget"):
        pytest.skip("winget CLI is unavailable")
    result = terminal.execute("install_software", {"package_id": "jqlang.jq", "timeout_seconds": 1200})
    assert result["running"], result
    for _ in range(240):
        result = terminal.execute("terminal_status", {"job_id": result["job_id"]})
        if not result["running"]:
            break
        time.sleep(5)
    assert not result["running"] and result["ok"], result
    assert result["exit_code"] == 0
    assert Path(result["receipt_path"]).is_file()
    assert result["path_refreshed"]
    assert shutil.which("jq")
