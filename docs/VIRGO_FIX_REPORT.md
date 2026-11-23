# Virgo fix report (2026-11-21)

1. `Frontend/apps/desktop/controller.py`: default reasoning provider now registers only Gemini. The existing `VirgoSLMProvider` implementation and model files are untouched. A saved SLM model can no longer route silently; it produces a model-selection error until Gemini is selected.
2. `Backend/virgo/providers/llm/gemini_provider.py`: a missing `GEMINI_API_KEY` now raises a clear provider error before a network request.
3. Updated provider tests for missing credentials and the Gemini-only desktop default.

Existing uncommitted files were present before work began. No user data, model files, or `.env` content was changed. Further repairs are tracked in `VIRGO_REMAINING_ISSUES.md`.
