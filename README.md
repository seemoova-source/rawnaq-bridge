# Rawnaq Bridge (Windows)

Self-contained Windows executable for the Rawnaq app. No Python required.

1. Run `RawnaqBridge.exe` (current build: **v2** — the window title line says `Rawnaq Bridge v2`).
2. Keep the black window open. It prints the address `http://<IPv4>:8080/v1` and a key.
3. In the app: Settings -> AI Service -> provider "Other (OpenAI-compatible)" -> paste the URL and the key.

First run downloads the speech model once (about 0.5 GB) into `%LOCALAPPDATA%\huggingface`.
Windows may ask once to allow the program through the firewall: click Allow, otherwise the
phone cannot reach the bridge on port 8080.

Downloads: https://github.com/seemoova-source/rawnaq-bridge/releases (latest tag `bridge-v2`).

## Build

`.github/workflows/build.yml` builds the exe on a Windows runner with PyInstaller and publishes
it as a release asset. Before publishing it runs:

- a stub smoke test (server answers `/v1/models` and `/v1/chat/completions` without a model),
- an upstream mock test (the translation path),
- **a real speech test**: the built exe, with the real `small` model, transcribes
  `testdata/qa-ar.wav` and must return Arabic text with the expected words
  (`tests/test_audio_e2e.py`),
- a launcher test for `RawnaqBridge-translate.bat`.

### Why `av` is pinned

`requirements.txt` pins `av>=18.1.1,<19`. PyAV 19.0.0 removed the `metadata_errors` argument to
`av.open()`, and faster-whisper 1.2.1 still passes it when it decodes audio. The v1 exe was built
while av 19.0.2 was the newest release, so every audio request crashed with
`TypeError: open() got an unexpected keyword argument 'metadata_errors'` while plain text chat
kept working. Raise the pin only after faster-whisper stops using the argument.
