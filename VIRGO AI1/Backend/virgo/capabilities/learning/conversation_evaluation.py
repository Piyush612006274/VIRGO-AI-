"""Compatibility alias for Virgo SLM evaluation."""
import sys
from virgo.slm import conversation_evaluation as _module
sys.modules[__name__] = _module
