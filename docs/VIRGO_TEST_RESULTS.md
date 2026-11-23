# Virgo test results

## Automated tests run

Command: `python -m pytest -q -p no:cacheprovider --basetemp=../../_test_tmp/security_upgrade_retry tests/test_security_engine.py tests/test_foundation.py tests/test_project_actions.py tests/test_hands_free.py tests/test_speech_text.py` from `VIRGO AI1/Backend`, with Frontend and Backend on `PYTHONPATH`.

Result: **24 passed**. `compileall` succeeded for the security modules and desktop application. `git diff --check` is also run before delivery.

## Desktop workspace follow-up (2026-11-24)

- `python -m compileall -q Backend/virgo Frontend/apps`: passed.
- Focused UI/voice/provider/self-build checks: 28 passed.
- `python -m pytest -q Backend/tests --ignore=Backend/tests/test_local_slm_integration.py`: **155 passed, 2 skipped**.
- The unexcluded full run failed only in the installed local SLM integration because Windows reported paging-file exhaustion loading the model weights; the model was preserved.
- Qt offscreen runtime screenshots: six views saved under `docs/virgo-ui-screenshots/`. Offscreen widget text rendered as replacement boxes; native Windows visual comparison could not be completed because the computer-use bridge rejected attaching to the Python-owned application window.

Tests cover dependency-scanner JSON parsing, safe argv invocation, unavailable-scanner behavior, network scope rejection, foundation contracts, project workflows, voice UI, and speech chunking.

The required live Gemini smoke test and physical microphone/speaker checks remain external runtime checks.
