"""Compatibility alias for the local SLM provider."""
import sys
from virgo.slm import provider as _provider

sys.modules[__name__] = _provider
