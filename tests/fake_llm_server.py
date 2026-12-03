"""Local HTTP fault injector for OpenRouter and Gemini adapter tests."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

REAL_HTTPX_CLIENT = httpx.Client


VALID_BRIEF = {
    "summary": "A test brief for moderator review.",
    "observed_evidence": [{"quote": "test comment", "explanation": "Quoted from the test input."}],
    "ai_assessment": "The test response requires human review.",
    "matched_policy_clauses": [],
    "suggested_action": "REQUEST_MORE_REVIEW",
    "points_to_check": ["Check the supplied comment and policy."],
}


class FakeLlmServer:
    """Serve the two HTTP APIs on localhost and record requests without API keys."""

    def __init__(self):
        self._lock = threading.Lock()
        self._modes = {"openrouter": ("success", 0), "gemini": ("success", 0)}
        self._response_models = {
            "openrouter": "fake/openrouter-model",
            "gemini": "fake-fallback",
        }
        self._hold_release = threading.Event()
        self._hold_release.set()
        self.requests = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                provider = "openrouter" if self.path.startswith("/openrouter/") else "gemini"
                with owner._lock:
                    mode, delay = owner._modes[provider]
                    owner.requests.append({"provider": provider, "path": self.path, "body": body})
                if delay:
                    time.sleep(delay)
                if mode == "hold":
                    owner._hold_release.wait()
                if mode == "disconnect":
                    self.connection.shutdown(2)
                    self.connection.close()
                    return
                if mode.startswith("http-"):
                    self.send_error(int(mode.removeprefix("http-")), "Injected test status")
                    return
                try:
                    source = json.loads(body)
                    comment = (
                        json.loads(source["messages"][1]["content"])["text"]
                        if provider == "openrouter"
                        else json.loads(source["contents"][0]["parts"][0]["text"])["text"]
                    )
                except (KeyError, IndexError, TypeError, ValueError):
                    self.send_error(400, "Invalid fake server request")
                    return
                brief = dict(VALID_BRIEF)
                brief["observed_evidence"] = [
                    {"quote": comment, "explanation": "Quoted from the test input."}
                ]
                if mode == "empty":
                    encoded = ""
                elif mode == "invalid-json":
                    encoded = "{not json"
                elif mode == "invalid-brief":
                    encoded = json.dumps({"summary": "missing required fields"})
                else:
                    encoded = json.dumps(brief)
                if provider == "openrouter":
                    payload = {
                        "model": owner._response_models[provider],
                        "choices": []
                        if mode == "empty"
                        else [{"message": {"content": encoded}, "finish_reason": "stop"}],
                    }
                else:
                    payload = (
                        {}
                        if mode == "empty"
                        else {
                            "candidates": [
                                {
                                    "finishReason": "STOP",
                                    "content": {"parts": [{"text": encoded}]},
                                }
                            ]
                        }
                    )
                response = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        class QuietThreadingHTTPServer(ThreadingHTTPServer):
            def handle_error(self, *_args):
                return

        self._httpd = QuietThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        self.port = self._httpd.server_address[1]

    def set_mode(self, provider, mode, delay=0):
        with self._lock:
            self._modes[provider] = (mode, delay)
            if mode == "hold":
                self._hold_release.clear()
            else:
                self._hold_release.set()

    def release_hold(self):
        self._hold_release.set()

    def set_response_model(self, provider, model):
        with self._lock:
            self._response_models[provider] = model

    def count(self, provider):
        with self._lock:
            return sum(request["provider"] == provider for request in self.requests)

    def close(self):
        self.release_hold()
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=2)


def server_url(port, provider):
    if provider == "openrouter":
        return f"http://127.0.0.1:{port}/openrouter/v1"
    return f"http://127.0.0.1:{port}/gemini/v1beta/models"
