#!/usr/bin/env python3
"""Rawnaq Bridge - local OpenAI-compatible server running speech recognition on this PC.

التطبيق يرسل الصوت داخل طلب /v1/chat/completions كجزء input_audio. هذا الخادم
يفرّغ الصوت محليًا بـ faster-whisper، ثم:
  - إن لم تحدد --upstream: يعيد النص المفرّغ كما هو (يكفي للترجمة والملاحظات).
  - إن حددت --upstream: يرسل النص إلى نموذج نصي (محلي أو سحابي) ويعيد جوابه.

التشغيل:
    pip install faster-whisper
    python rawnaq_bridge.py --model small --port 8080 --key "مفتاح-طويل"

ثم في التطبيق: خدمتي الخاصة ← العنوان: http://<IP-اللابتوب>:8080/v1 ← المفتاح نفسه.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BRIDGE_VERSION = "2"        # bump with every published exe; shown in the console banner

TRANSCRIBER = None          # set by load_transcriber()
MODEL_NAME = "rawnaq-whisper"
UPSTREAM = None             # e.g. http://127.0.0.1:11434/v1
UPSTREAM_MODEL = None
UPSTREAM_KEY = None
SHARED_KEY = None
STUB = False


def load_transcriber(size: str, device: str, compute: str):
    """Return a function (path) -> str. Uses faster-whisper when available."""
    global TRANSCRIBER
    if STUB:
        def stub(_path: str) -> str:
            return "[stub transcript]"
        TRANSCRIBER = stub
        return
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception as exc:  # noqa: BLE001
        print(f"faster-whisper is not installed: {exc}", file=sys.stderr)
        print("Install it with:  pip install faster-whisper", file=sys.stderr)
        raise SystemExit(2)
    model = WhisperModel(size, device=device, compute_type=compute)

    def transcribe(path: str) -> str:
        segments, _info = model.transcribe(path, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()

    TRANSCRIBER = transcribe


def decode_audio(part: dict) -> str:
    """Write the base64 audio of one input_audio part to a temp file, return its path."""
    data = (part.get("input_audio") or {}).get("data") or ""
    fmt = ((part.get("input_audio") or {}).get("format") or "wav").lower()
    raw = base64.b64decode(data)
    suffix = ".wav" if fmt == "wav" else f".{fmt}"
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="rawnaq-")
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
    return path


def audio_parts(messages: list) -> list:
    out = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "input_audio":
                    out.append(part)
    return out


def replace_audio(messages: list, text: str) -> list:
    """Swap every audio part for a text part carrying the transcript."""
    out = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            new = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "input_audio":
                    new.append({"type": "text", "text": text})
                else:
                    new.append(part)
            out.append({**msg, "content": new})
        else:
            out.append(msg)
    return out


def call_upstream(messages: list, stream: bool):
    body = json.dumps({"model": UPSTREAM_MODEL, "messages": messages, "stream": False}).encode()
    req = urllib.request.Request(UPSTREAM.rstrip("/") + "/chat/completions", data=body,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {UPSTREAM_KEY}"} if UPSTREAM_KEY else {})})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"]


class Handler(BaseHTTPRequestHandler):
    server_version = "RawnaqBridge/" + BRIDGE_VERSION

    def log_message(self, fmt, *args):  # keep the console readable
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _auth_ok(self) -> bool:
        if not SHARED_KEY:
            return True
        header = self.headers.get("Authorization", "")
        return header == f"Bearer {SHARED_KEY}"

    def _json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if not self._auth_ok():
            return self._json(401, {"error": {"message": "invalid key"}})
        if self.path.rstrip("/") in ("/v1/models", "/models"):
            return self._json(200, {"object": "list", "data": [
                {"id": MODEL_NAME, "object": "model", "owned_by": "rawnaq"}]})
        if self.path.rstrip("/") in ("/health", "/"):
            return self._json(200, {"ok": True, "model": MODEL_NAME, "upstream": UPSTREAM})
        return self._json(404, {"error": {"message": "not found"}})

    def do_POST(self):  # noqa: N802
        if not self._auth_ok():
            return self._json(401, {"error": {"message": "invalid key"}})
        path = self.path.rstrip("/")
        if path not in ("/v1/chat/completions", "/chat/completions"):
            return self._json(404, {"error": {"message": "not found"}})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length).decode() or "{}")
        except Exception:  # noqa: BLE001
            return self._json(400, {"error": {"message": "invalid JSON"}})

        messages = req.get("messages") or []
        parts = audio_parts(messages)
        temp_paths = []
        try:
            texts = []
            for part in parts:
                path_ = decode_audio(part)
                temp_paths.append(path_)
                try:
                    texts.append(TRANSCRIBER(path_))
                except Exception as exc:  # noqa: BLE001
                    # keep the traceback in the console, but tell the app what happened
                    print("transcribe failed: %r" % (exc,), file=sys.stderr, flush=True)
                    return self._json(500, {"error": {
                        "message": "speech recognition failed: %s" % exc,
                        "type": "transcription_error"}})
        finally:
            for p in temp_paths:
                try:
                    os.unlink(p)
                except OSError:
                    pass

        transcript = " ".join(t for t in texts if t).strip()
        if UPSTREAM:
            answer = call_upstream(replace_audio(messages, transcript), bool(req.get("stream")))
        else:
            answer = transcript

        if req.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            chunk = {"id": f"chatcmpl-{uuid.uuid4().hex[:12]}", "object": "chat.completion.chunk",
                     "created": int(time.time()), "model": MODEL_NAME,
                     "choices": [{"index": 0, "delta": {"role": "assistant", "content": answer},
                                  "finish_reason": None}]}
            self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode())
            done = {"id": chunk["id"], "object": "chat.completion.chunk", "created": chunk["created"],
                    "model": MODEL_NAME, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
            self.wfile.write(f"data: {json.dumps(done, ensure_ascii=False)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        self._json(200, {"id": f"chatcmpl-{uuid.uuid4().hex[:12]}", "object": "chat.completion",
                         "created": int(time.time()), "model": MODEL_NAME,
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": answer},
                                      "finish_reason": "stop"}]})

BASE = None


def base_dir() -> str:
    global BASE
    if BASE:
        return BASE
    if getattr(sys, "frozen", False):
        BASE = os.path.dirname(os.path.abspath(sys.executable))
    else:
        BASE = os.path.dirname(os.path.abspath(__file__))
    return BASE


def ensure_key(path: str) -> str:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key
    import secrets
    key = secrets.token_urlsafe(18)
    with open(path, "w", encoding="utf-8") as f:
        f.write(key)
    return key


def allow_firewall(port: int) -> bool:
    import subprocess
    rule = ["netsh", "advfirewall", "firewall", "add", "rule", "name=Rawnaq Bridge",
            "dir=in", "action=allow", "protocol=TCP", "localport=%d" % port]
    try:
        r = subprocess.run(rule, capture_output=True, text=True, timeout=25)
        return r.returncode == 0
    except Exception:
        return False


def local_ips():
    import subprocess
    out = []
    try:
        r = subprocess.run(["ipconfig"], capture_output=True, timeout=25,
                           encoding="mbcs" if os.name == "nt" else "utf-8", errors="ignore")
        for line in r.stdout.splitlines():
            if "IPv4" in line and ":" in line:
                ip = line.split(":", 1)[1].strip()
                if ip and ip not in out:
                    out.append(ip)
    except Exception:
        pass
    if not out:
        import socket
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            out.append(s.getsockname()[0])
            s.close()
        except Exception:
            out.append("127.0.0.1")
    return out


def main():
    global UPSTREAM, UPSTREAM_MODEL, UPSTREAM_KEY, SHARED_KEY, MODEL_NAME, STUB
    ap = argparse.ArgumentParser(description="Rawnaq Bridge: local speech-to-text with an OpenAI-compatible API")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--model", default="small", help="whisper model size: tiny/base/small/medium/large-v3")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--compute", default="int8")
    ap.add_argument("--key", default=None, help="shared key the app must send (recommended)")
    ap.add_argument("--upstream", default=None, help="optional OpenAI-compatible text service URL")
    ap.add_argument("--upstream-model", default=None)
    ap.add_argument("--upstream-key", default=None)
    ap.add_argument("--name", default="rawnaq-whisper", help="model id shown by /v1/models")
    ap.add_argument("--stub", action="store_true", help="no model: always returns a fixed transcript")
    args = ap.parse_args()

    base = base_dir()
    key_path = os.path.join(base, "key.txt")
    key = args.key or ensure_key(key_path)

    print("============================================")
    print("  Rawnaq Bridge v%s" % BRIDGE_VERSION)
    print("============================================")
    print()
    print("Key file: %s" % key_path)
    if allow_firewall(args.port):
        print("Firewall: port %d is open." % args.port)
    else:
        print("Firewall: could not add the rule (needs admin). If Windows asks, click Allow.")
    ips = local_ips()
    print()
    print("This PC's IPv4 address: %s" % ", ".join(ips))
    print()
    for ip in ips[:3]:
        print("  In the app use:  http://%s:%d/v1" % (ip, args.port))
    print("  Key: %s" % key)
    print()
    print("Keep this window open while using the app. Ctrl+C or close it to stop.")
    print("First run downloads the speech model once (about 0.5 GB).")
    print("============================================")
    print(flush=True)

    MODEL_NAME = args.name
    SHARED_KEY = key
    UPSTREAM = args.upstream
    UPSTREAM_MODEL = args.upstream_model
    UPSTREAM_KEY = args.upstream_key
    STUB = args.stub

    print("Loading model '%s' ..." % args.model, flush=True)
    load_transcriber(args.model, args.device, args.compute)
    print("Model ready.", flush=True)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("Rawnaq Bridge is listening on http://%s:%d/v1  (model: %s)" % (args.host, args.port, args.model), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        try:
            server.server_close()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        print("\nBridge stopped because of the error above.")
    finally:
        try:
            input("\nPress Enter to close this window...")
        except Exception:
            pass
