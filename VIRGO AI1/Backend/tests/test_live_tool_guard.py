from virgo.providers.llm.live_tool_guard import ToolLoopGuard


def test_repeated_tool_loop_stops_until_answer_finishes():
    guard = ToolLoopGuard(max_total=20, max_repeat=3)
    for _ in range(3):
        assert guard.check("browser_tabs", {}) is None
    assert not guard.check("browser_tabs", {})["ok"]
    assert not guard.check("browser_select_tab", {"index": 0})["ok"]
    guard.reset()
    assert guard.check("share_file_for_review", {"path": "index.html"}) is None


def test_alternating_calls_also_stop():
    guard = ToolLoopGuard(max_total=4, max_repeat=10)
    for index in range(4):
        assert guard.check("browser_select_tab", {"index": index}) is None
    assert not guard.check("browser_windows", {})["ok"]
