"""Compatibility alias for local model asset preparation."""
import sys
from virgo.slm import model_assets as _module
sys.modules[__name__] = _module
