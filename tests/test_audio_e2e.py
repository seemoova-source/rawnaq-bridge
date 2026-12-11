"""Real speech test for the built Windows bridge.

Starts the frozen exe (no --stub), sends an Arabic WAV as an OpenAI
input_audio part and checks that a plausible Arabic transcript comes back.
This is the check that would have caught the av 19 / faster-whisper 1.2.1
breakage: the stub path never decodes audio, so it stayed green while every
real request crashed.

usage: python tests/test_audio_e2e.py <exe> <wav>
"""
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORT = 8097
KEY = "testkey123"
# words whisper-small reliably returns for testdata/qa-ar.wav
KEYWORDS = ["اليوم", "خطة", "جديدة", "المكتوبة", "تحدث", "الخير", "جميعا"]
LOG = "audio-e2e-bridge.log"

# the transcript is Arabic: a Windows console defaults to a legacy code page and
# printing it would raise UnicodeEncodeError before any assertion runs
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass


def norm(text):
    text = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", text)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(a, b)
    return text


def call(path, data=None, timeout=60):
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (PORT, path),
        data=data,
        headers={"Authorization": "Bearer " + KEY,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def wait_ready(timeout=1500):
    """First run downloads the speech model, so allow a long wait."""
    start = time.time()
    last = None
    while time.time() - start < timeout:
        try:
            return call("/v1/models", timeout=10)
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(5)
    raise SystemExit("bridge never answered /v1/models: %r" % (last,))


def show_log():
    try:
        with open(LOG, "r", encoding="utf-8", errors="replace") as f:
            tail = f.read().splitlines()[-40:]
        print("--- bridge output ---")
        print("\n".join(tail))
    except OSError:
        print("(no bridge output captured)")


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    exe, wav = sys.argv[1], sys.argv[2]
    env = dict(os.environ)
    # the exe must not need Python: hide every interpreter from PATH
    env["PATH"] = r"C:\Windows\system32;C:\Windows"
    print("starting %s" % exe, flush=True)
    log = open(LOG, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen([exe, "--port", str(PORT), "--key", KEY], env=env,
                            stdin=subprocess.DEVNULL, stdout=log,
                            stderr=subprocess.STDOUT)
    try:
        print("MODELS:", json.dumps(wait_ready(), ensure_ascii=False), flush=True)
        with open(wav, "rb") as f:
            audio = base64.b64encode(f.read()).decode()
        body = {"model": "x", "messages": [{"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}}]}]}
        try:
            data = call("/v1/chat/completions", json.dumps(body).encode(), timeout=900)
        except urllib.error.HTTPError as exc:
            print("HTTP %s: %s" % (exc.code, exc.read().decode("utf-8", "replace")), flush=True)
            show_log()
            raise SystemExit("audio request failed")
        text = data["choices"][0]["message"]["content"]
        print("TRANSCRIPT: %s" % text, flush=True)

        letters = sum(len(w) for w in re.findall(r"[\u0600-\u06FF]+", text))
        hits = [k for k in KEYWORDS if norm(k) in norm(text)]
        print("arabic letters: %d, words: %d, keyword hits: %s"
              % (letters, len(text.split()), hits), flush=True)
        if letters < 8:
            show_log()
            raise SystemExit("no Arabic in the transcript")
        if len(text.split()) < 4:
            show_log()
            raise SystemExit("transcript too short")
        if len(hits) < 2:
            show_log()
            raise SystemExit("transcript does not match the audio")
        print("AUDIO TEST PASS", flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


if __name__ == "__main__":
    main()
