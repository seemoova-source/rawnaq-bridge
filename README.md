# Rawnaq Bridge (Windows)

Self-contained Windows executable for the Rawnaq app. No Python required.

1. Run `RawnaqBridge.exe`.
2. Keep the black window open. It prints the address `http://<IPv4>:8080/v1` and a key.
3. In the app: Settings -> AI Service -> provider "Other (OpenAI-compatible)" -> paste the URL and the key.

First run downloads the speech model once (about 0.5 GB) into `%LOCALAPPDATA%\huggingface`.
