"""Compatibility alias for Virgo SLM conversation training."""
import sys
from virgo.slm import conversation_training as _module
sys.modules[__name__] = _module
