"""Compatibility alias for Virgo SLM dataset management."""
import sys
from virgo.slm import conversation_dataset as _module
sys.modules[__name__] = _module
