"""Servers that speak like language models. Each test says what they answer."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@contextmanager
def model_server(*answers):
    """Every answer is a list of events, a status to fail with, or a function of the question.

    Gives back its address and what it was asked.
    """
    asked, waiting = [], list(answers)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append({"path": self.path, "headers": dict(self.headers), "body": body})
            answer = waiting.pop(0)
            if isinstance(answer, int):
                self.send_response(answer)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for event in answer:
                if event is None:  # The connection breaks here.
                    self.close_connection = True
                    return
                data = event if isinstance(event, str) else json.dumps(event)
                self.chunk(f"data: {data}\n\n")
            self.wfile.write(b"0\r\n\r\n")

        def chunk(self, text):
            content = text.encode()
            # In two parts, because the network cuts wherever it likes.
            for part in (content[:7], content[7:]):
                self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n")
                self.wfile.flush()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", asked
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def ollama(*lines, version=200):
    """Downloads every model by saying these lines. Gives back its address and the models."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(version)
            self.end_headers()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(body["model"])
            self.send_response(200)
            self.end_headers()
            for line in lines:
                self.wfile.write(json.dumps(line).encode() + b"\n")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", asked
    finally:
        server.shutdown()
        server.server_close()


# --- As OpenAI says it ----------------------------------------------------------------------------


def says(*words):
    return [
        *({"choices": [{"delta": {"content": word}}]} for word in words),
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}},
        "[DONE]",
    ]


def calls(name, **arguments):
    """With the inputs in two halves, as they really come."""
    text = json.dumps(arguments)
    first = {"index": 0, "id": "call_1", "function": {"name": name, "arguments": ""}}
    halves = [text[: len(text) // 2], text[len(text) // 2 :]]
    pieces = [first, *({"index": 0, "function": {"arguments": half}} for half in halves)]
    return [
        *({"choices": [{"delta": {"tool_calls": [piece]}}]} for piece in pieces),
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 5}},
        "[DONE]",
    ]


# --- As Claude says it ----------------------------------------------------------------------------


def claude(*blocks, reason="end_turn"):
    events = [{"type": "message_start", "message": {"usage": {"input_tokens": 70}}}]
    for index, block in enumerate(blocks):
        kind = block["type"]
        empty = {"text": {"text": ""}, "thinking": {"thinking": ""}}.get(kind, {"input": {}})
        start = {k: v for k, v in block.items() if k not in ("text", "thinking", "input")} | empty
        events.append({"type": "content_block_start", "index": index, "content_block": start})
        events.append({"type": "ping"})
        deltas = {
            "text": [{"type": "text_delta", "text": block.get("text")}],
            "thinking": [
                {"type": "thinking_delta", "thinking": block.get("thinking")},
                {"type": "signature_delta", "signature": "signed"},
            ],
            "tool_use": [
                {"type": "input_json_delta", "partial_json": json.dumps(block.get("input"))}
            ],
        }[kind]
        events += [
            {"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas
        ]
        events.append({"type": "content_block_stop", "index": index})
    usage = {"output_tokens": 12}
    events.append({"type": "message_delta", "delta": {"stop_reason": reason}, "usage": usage})
    return [*events, {"type": "message_stop"}]
