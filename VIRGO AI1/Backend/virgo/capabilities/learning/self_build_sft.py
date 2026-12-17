"""Compatibility alias for Virgo SLM adapter training."""
import sys
from virgo.slm import self_build_sft as _module
sys.modules[__name__] = _module
