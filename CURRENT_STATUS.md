# Development status — 2026-11-01

Latest update: [supplied three-mode orb and hands-free conversation](VIRGO_Desktop/docs/release/HANDS_FREE_UPDATE.md). The app now greets Piyush and listens automatically; mute is available in the chat input row.

The authoritative working copy is `VIRGO_Desktop/`. The three supplied source projects remain preserved. This is a working native desktop foundation, **not the completed release described in the implementation plan**.

Run from PowerShell:

```powershell
.\Launch-VIRGO.ps1
```

The launcher uses the installed Python environment. This machine has Python 3.14, PySide6, faster-whisper, sounddevice, numpy, the supplied CPython 3.14 Rust extension, cached multilingual Whisper `base`, Windows voices. A clean machine still requires dependency installation and a matching native extension build. No model weights were downloaded by this implementation.

Personal application data defaults to `%LOCALAPPDATA%\VIRGO`. `VIRGO_DATA_DIRECTORY` can explicitly choose another directory. Existing data under an old relative `data/` directory is not automatically moved. Never run two app versions against the same data directory.

Implementation and acceptance evidence: [VIRGO_Desktop/docs/release/IMPLEMENTATION_STATUS.md](VIRGO_Desktop/docs/release/IMPLEMENTATION_STATUS.md).
