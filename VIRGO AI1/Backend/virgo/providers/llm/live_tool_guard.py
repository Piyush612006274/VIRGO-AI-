"""Bound repeated Live tool calls within one spoken answer."""

import json


class ToolLoopGuard:
    def __init__(self, *, max_total=20, max_repeat=3):
        self.max_total = max_total
        self.max_repeat = max_repeat
        self.reset()

    def reset(self):
        self.total = 0
        self.counts = {}
        self.blocked = False

    def check(self, name, args):
        if self.blocked:
            return {"ok": False, "message": "Tool loop stopped. Explain what remains unfinished."}
        self.total += 1
        signature = (name, json.dumps(args, sort_keys=True, default=str))
        self.counts[signature] = self.counts.get(signature, 0) + 1
        if self.total > self.max_total or self.counts[signature] > self.max_repeat:
            self.blocked = True
            return {"ok": False, "message": "Tool loop stopped after repeated actions. Explain the blocker instead of retrying."}
        return None
