# Virgo implementation report

This update preserves the existing repository and builds on its current architecture. It adds optional dependency-advisory execution for recognized manifests, local audit-history persistence for completed security assessments, report export, and regression coverage for scanner parsing and scope enforcement. Existing authorization, read-only scanning, localhost-only visibility, cancellation, and reviewed remediation remain in place.

The desktop UI exposes objective selection, explicit authorization, exact workspace selection, selected logs, findings, evidence, filters, emergency stop, remediation review, audit status, and JSON export.

Gemini REST and Live providers remain configured in the existing application. Live connectivity could not be asserted without a successful external provider smoke test.

## Desktop workspace and voice UI follow-up (2026-11-24)

- Restored the bundled `ReferenceOrbWidget` with its normal/listening/thinking animation loops in the primary conversation dashboard. It remains connected to the existing application state events and microphone-level signal.
- Added a first-level Cybersecurity destination, six working home action routes, navigation tooltips/accessibility labels, a persistent Beginner/Advanced presentation preference, and an explicit Home/Chat split. New conversation messages open Chat; selecting Home returns to the orb and action cards.
- Made the voice-state view include Working and Error labels, and preserved already-captured speech arriving during an active response even if microphone state changes before the queued callback executes.
- Gemini errors now distinguish invalid key, unsupported model, access denial, quota/rate limiting, malformed request, temporary provider outage, and generic network/server errors. Raw provider response bodies are used only for classification and are never displayed.
- The existing Learning self-improvement coordinator already has its own candidate branch, review, apply, validation and rollback workflow. The Learning page remains the entry point; the older one-file self-build path still writes its accepted candidate into the source tree and was not broadened or represented as isolated.

### Verification and limitations

- `python -m compileall -q Backend/virgo Frontend/apps`: passed.
- Focused desktop/provider/voice/self-build tests: 32 passed.
- Full suite excluding `Backend/tests/test_local_slm_integration.py`: 155 passed, 2 skipped.
- The excluded optional model integration test failed in the unexcluded run because Windows reported that the paging file was too small while loading the existing model weights; no model files were changed.
- Six Qt runtime captures at 1648×930 are in `docs/virgo-ui-screenshots/`. The offscreen Qt window capture rendered widget text as missing-glyph boxes even with installed Arial/Segoe UI; a standalone Qt label rendered normally. The computer-use bridge refused to attach to the running Python window, so these captures do not establish a successful native Windows visual comparison.
- Live Gemini connectivity, physical microphone/TTS playback, and native Windows screenshot verification remain unverified in this pass.
