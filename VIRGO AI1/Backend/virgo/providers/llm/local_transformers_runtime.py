"""Compatibility alias for the local SLM runtime."""
import sys
from virgo.slm import runtime as _runtime

sys.modules[__name__] = _runtime
