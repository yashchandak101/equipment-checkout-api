"""A server that speaks like Ollama or OpenAI, and knows a few words that mean the same."""

import json
import re
import threading
import zlib
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SAME = {
    "charge": "power",
    "charger": "power",
    "battery": "power",
    "batteries": "power",
    "wind": "weather",
    "storm": "weather",
    "stormy": "weather",
    "rain": "weather",
}
# What we add around a text says what it's for, and nothing about it.
PROMPT = {"task", "search", "result", "query", "title", "text"}
SIZE = 768


def numbers_for(text: str) -> list[float]:
    """The same words give the same numbers, and so do words that mean the same.

    Like a real model, it has no idea what "CG-A20" means.
    """
    numbers = [0.0] * SIZE
    numbers[255] = 0.3
    for word in set(re.findall(r"[a-z]{4,}", text.lower())) - PROMPT:
        numbers[zlib.crc32(SAME.get(word, word).encode()) % 255] += 1.0
    return numbers


@contextmanager
def embedding_server():
    """Gives back its address, what it was asked, and a way to break it."""
    asked, state = [], {"status": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(body | {"path": self.path, "key": self.headers.get("Authorization")})
            rows = [
                {"index": place, "embedding": numbers_for(text)}
                for place, text in enumerate(body["input"])
            ]
            # The order isn't promised, so it's a different one here.
            answer = json.dumps({"data": rows[::-1]}).encode()
            self.send_response(state["status"])
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", asked, state
    finally:
        server.shutdown()
        server.server_close()
