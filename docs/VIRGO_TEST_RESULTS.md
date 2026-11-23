# Virgo test results (2026-11-21)

| Check | Observed result |
| --- | --- |
| `python -m pytest -q -p no:cacheprovider --basetemp D:\VIRGO_FULL_SOURCE_PACKAGE\_test_tmp\audit_pytest2 tests/test_gemini_provider.py tests/test_offline_mode.py` from Backend, with `PYTHONPATH=.;..\Frontend` and workspace `TEMP`/`TMP` | 11 passed in 1.43 s. Mocked provider and Qt tests; no live API request. |
| Initial focused pytest without `PYTHONPATH` | Collection error: `apps` module not found. |
| Initial focused pytest with default temp path | 11 setup errors: access denied to user temp pytest directory. |

| `python Frontend/smoke_test.py` from `VIRGO AI1`, with Backend/Frontend on `PYTHONPATH` | Exit 1. It reported `ProviderUnavailableError: Gemini connection failed`; `gemini_live_generation`, `ui_chat`, `voice_end`, and `sqlite_created` were all false. No live success is claimed. |

Live Gemini, microphone/speaker hardware, browser isolation, SQLite integrity, Rust, UI visual checks, and device resource benchmarks remain unverified.
