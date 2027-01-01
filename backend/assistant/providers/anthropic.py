"""Claude, with the Messages API: https://platform.claude.com/docs/en/api/messages"""

import json
from collections.abc import Callable
from typing import Any

from django.conf import settings

from common.breaker import CircuitBreaker

from . import Call, ProviderError, Question, Reply, Request, Results
from .stream import events

URL = "https://api.anthropic.com/v1/messages"
VERSION = "2023-06-01"
# Thinking counts too, so this is more than an answer needs.
MOST_TOKENS = 4000
breaker = CircuitBreaker("anthropic", pause_seconds=30)


class Anthropic:
    name = "anthropic"
    host = "api.anthropic.com"
    breaker = breaker

    def __init__(self) -> None:
        self.model = settings.ANTHROPIC_MODEL

    def reply(self, request: Request, on_text: Callable[[str], None]) -> Reply:
        headers = {"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": VERSION}
        blocks: dict[int, dict[str, Any]] = {}
        inputs: dict[int, str] = {}
        usage: dict[str, int] = {}
        reason = None
        for event in events(URL, headers, self.body(request), request.deadline):
            match event["type"]:
                case "message_start":
                    usage |= event["message"]["usage"]
                case "content_block_start":
                    blocks[event["index"]] = dict(event["content_block"])
                case "content_block_delta":
                    add(blocks[event["index"]], event["delta"], inputs, event["index"])
                    if event["delta"]["type"] == "text_delta":
                        on_text(text_of(blocks))
                case "message_delta":
                    # These numbers are for the whole message so far, and not only for this part.
                    usage |= event.get("usage") or {}
                    reason = event["delta"].get("stop_reason") or reason
                case "error":
                    raise ProviderError(str(event["error"])[:300])
        if reason is None:
            raise ProviderError("the answer broke off")
        for index, text in inputs.items():
            blocks[index]["input"] = json.loads(text or "{}")
        content = [blocks[index] for index in sorted(blocks)]
        # With any other reason, a call may be cut in half.
        wanted = [b for b in content if b["type"] == "tool_use"] if reason == "tool_use" else []
        return Reply(
            text=text_of(blocks) or ("I can't help with that." if reason == "refusal" else ""),
            calls=[Call(block["id"], block["name"], block["input"]) for block in wanted],
            tokens_in=sum(
                usage.get(kind) or 0
                for kind in (
                    "input_tokens",
                    "cache_creation_input_tokens",
                    "cache_read_input_tokens",
                )
            ),
            tokens_out=usage.get("output_tokens", 0),
            provider=self.name,
            raw=content if wanted else None,
        )

    def body(self, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MOST_TOKENS,
            "stream": True,
            "system": request.system,
            "messages": [self.written(message) for message in request.messages],
        }
        if request.tools:
            body["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.schema,
                }
                for tool in request.tools
            ]
            body["tool_choice"] = {"type": "auto" if request.may_call else "none"}
        return body | settings.ANTHROPIC_OPTIONS

    def written(self, message: Any) -> dict[str, Any]:
        match message:
            case Question(text):
                return {"role": "user", "content": text}
            case Results(of):
                return {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": call.id,
                            "content": outcome.text,
                            "is_error": outcome.is_error,
                        }
                        for call, outcome in of
                    ],
                }
            case Reply(raw=raw, provider=self.name) if raw:
                # Its thinking is in there, signed. It has to come back exactly as it was.
                return {"role": "assistant", "content": raw}
            case Reply(text=text, calls=calls):
                content: list[dict[str, Any]] = [{"type": "text", "text": text}] if text else []
                for call in calls:
                    # Another model may have written something that isn't an object.
                    given = call.arguments if isinstance(call.arguments, dict) else {}
                    content.append(
                        {"type": "tool_use", "id": call.id, "name": call.name, "input": given}
                    )
                return {"role": "assistant", "content": content}
        raise TypeError(message)


def add(block: dict[str, Any], delta: dict[str, Any], inputs: dict[int, str], index: int) -> None:
    match delta["type"]:
        case "text_delta":
            block["text"] += delta["text"]
        case "input_json_delta":
            inputs[index] = inputs.get(index, "") + delta["partial_json"]
        case "thinking_delta":
            block["thinking"] = block.get("thinking", "") + delta["thinking"]
        case "signature_delta":
            block["signature"] = delta["signature"]


def text_of(blocks: dict[int, dict[str, Any]]) -> str:
    texts = [blocks[index]["text"] for index in sorted(blocks) if blocks[index]["type"] == "text"]
    return "".join(texts).strip()
