import shutil

import pytest

from virgo.capabilities.tools.process import (
    CancellationToken,
    TOOL_COMMANDS,
    _run_external_validator,
)
from virgo.contracts.errors import OperationTimeoutError


def test_node_validator_timeout_stops_child(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is unavailable")
    token = CancellationToken()
    try:
        with pytest.raises(OperationTimeoutError):
            _run_external_validator(
                node, ["-e", "setTimeout(() => {}, 10000)"], str(tmp_path),
                0.25, token, "timeout-test",
            )
    finally:
        token.close()


def test_fixed_multilanguage_tools_are_allowlisted():
    assert {"npm_test", "npm_build", "tsc_no_emit", "cargo_test", "cargo_check"} <= set(TOOL_COMMANDS)
