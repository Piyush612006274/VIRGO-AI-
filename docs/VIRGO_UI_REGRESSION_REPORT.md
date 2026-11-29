# VIRGO UI regression report

**PARTIAL**

| Check | Checkpoint UI | Upgraded UI |
| --- | --- | --- |
| Focused desktop navigation | 9 passed | 9 passed |
| Full backend suite | 161 passed, 8 failed, 2 skipped | 162 passed, 7 failed, 2 skipped |
| Live Gemini smoke | No matched live baseline | ProviderUnavailableError: Gemini connection failed |

Both full runs failed Edge attachment, independent provider readiness, three file lifecycle cases, the older dashboard/orb dimension expectation, and the installed-SLM inventory expectation. The checkpoint run also failed the asynchronous self-build acceptance check that passed in the upgrade run. The full suite comparison preceded the final small visual and composer caret adjustments. Smoke output was redirected to the checkpoint directory to preserve existing tracked smoke artifacts.

The isolated production-window fixture verified exact plain-text render output and no nested vertical scrollbar for payloads through 5,000 words, mixed Hindi-English and emoji input, a long unbroken string, a Markdown table and fenced code, 100 messages, 200 injected stream chunks, scroll anchoring, Jump to latest, assistant clipboard copy, multiline input expansion, sidebar collapse, resizing, maximization and history replacement. Gemini end-to-end response content remains UNVERIFIED.

UNVERIFIED in live production: startup and shutdown of the upgraded launcher instance, Gemini routing/send/receive/streaming, new chat and persisted conversation switching, microphone activation, recognition, speaker output, live voice, attachment upload, Projects, Tasks, Tools, Settings, desktop automation, browser automation, security permission prompts, confirmation dialogs, cancellation, and UI error recovery. Automated coverage and isolated fixture checks do not certify those live workflows. Full 100/125/150 percent DPI coverage and comparable sustained CPU/RAM measurements remain UNVERIFIED.

One native fixture run took 0.41 seconds to insert 100 checkpoint messages and 0.77 seconds in the final upgrade capture. The two runs had slightly different prior window and transcript states. This is a measured slowdown in that sample, with sustained streaming, CPU, and memory comparisons still pending.
