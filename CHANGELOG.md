# Rawnaq Bridge — changelog

## v2 — 2026-12-11

Audio fixed. The v1 exe shipped `av` 19.0.2, and PyAV 19.0.0 removed the
`metadata_errors` argument to `av.open()` while faster-whisper 1.2.1 still
passes it. So chat worked (plain text never decodes audio) but every request
that carried an `input_audio` part crashed inside `transcribe` with
`TypeError: open() got an unexpected keyword argument 'metadata_errors'`.

- `requirements.txt` now pins `av>=18.1.1,<19` (18.1.1 still has the argument),
  with the reason written next to the pin so it is not "cleaned up" later.
- The build prints the exact `av` and `faster-whisper` versions it installed,
  so a future release states what it contains.
- New CI step: the built exe, with the real `small` model and no `--stub`, has
  to transcribe an Arabic WAV (`testdata/qa-ar.wav`) and return Arabic text with
  the expected words. This is the check that was missing: v1 only ever tested
  the stub path, which never touches `av`.
- The console banner and the `Server` header now carry the bridge version, so a
  window on screen says which build is running.
- A transcription failure now answers the app with a JSON 500 and a readable
  message instead of dropping the connection with a traceback.
- Release tag `bridge-v2`; the release notes carry the exe's SHA256.

### Housekeeping

The old `RawnaqBridge.exe` at the repository root was the broken v1 build. It is
gone: GitHub refuses files over 100 MB, and this build is ~100.6 MB, so the
release asset is the only download location. Do not commit the exe again.
