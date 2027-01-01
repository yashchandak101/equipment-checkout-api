"""The language that OpenAI started, and nearly everyone speaks: Ollama, vLLM, Groq and others."""

import json
from collections.abc import Callable
from contextlib import closing
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

from common.breaker import CircuitBreaker

from . import Call, ProviderError, Question, Reply, Request, Results
from .stream import events

breaker = CircuitBreaker("openai-compatible", pause_seconds=30)
# In characters. A good answer has about 300. But small models sometimes repeat themselves forever.
LONGEST = 6000


class OpenAICompatible:
    name = "openai-compatible"
    breaker = breaker

    def __init__(self) -> None:
        self.model = settings.LLM_MODEL
        self.host = urlsplit(settings.LLM_URL).hostname

    def reply(self, request: Request, on_text: Callable[[str], None]) -> Reply:
        text, pieces, usage = "", dict[int, dict[str, str]](), dict[str, int]()
        is_complete = False
        headers = {"Authorization": f"Bearer {settings.LLM_KEY}"} if settings.LLM_KEY else {}
        url = f"{settings.LLM_URL}/chat/completions"
        # Closing it also tells the server to stop.
        with closing(events(url, headers, self.body(request), request.deadline)) as stream:
            for event in stream:
                if problem := event.get("error"):
                    raise ProviderError(str(problem)[:300])
                # The last one has no choices, only how many tokens it was.
                usage = event.get("usage") or usage
                for choice in event.get("choices", []):
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        text += delta["content"]
                        on_text(text)
                    for piece in delta.get("tool_calls") or []:
                        add_piece(pieces, piece)
                    is_complete = is_complete or bool(choice.get("finish_reason"))
                if len(text) > LONGEST:
                    short = f"{text[:LONGEST].rsplit(None, 1)[0]} …"
                    return Reply(short, tokens_out=len(text) // 4, provider=self.name)
                if sum(len(piece["arguments"]) for piece in pieces.values()) > LONGEST:
                    raise ProviderError("it doesn't stop")
        if not is_complete:
            raise ProviderError("the answer broke off")
        return Reply(
            text=text.strip(),
            calls=[
                Call(piece["id"] or f"call_{index}", piece["name"], parsed(piece["arguments"]))
                for index, piece in sorted(pieces.items())
            ],
            tokens_in=usage.get("prompt_tokens", 0),
            tokens_out=usage.get("completion_tokens", 0),
            provider=self.name,
        )

    def body(self, request: Request) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": request.system}]
        for message in request.messages:
            match message:
                case Question(text):
                    messages.append({"role": "user", "content": text})
                case Reply():
                    messages.append(written(message))
                case Results(of):
                    messages += [
                        {"role": "tool", "tool_call_id": call.id, "content": outcome.text}
                        for call, outcome in of
                    ]
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.schema,
                    },
                }
                for tool in request.tools
            ]
            body["tool_choice"] = "auto" if request.may_call else "none"
        return body | settings.LLM_OPTIONS


def written(reply: Reply) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": reply.text}
    if reply.calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in reply.calls
        ]
    return message


def add_piece(pieces: dict[int, dict[str, str]], piece: dict[str, Any]) -> None:
    """The name comes first, and the inputs in small bits after it."""
    known = pieces.setdefault(
        piece.get("index", len(pieces)), {"id": "", "name": "", "arguments": ""}
    )
    function = piece.get("function") or {}
    known["id"] = piece.get("id") or known["id"]
    known["name"] = function.get("name") or known["name"]
    known["arguments"] += function.get("arguments") or ""


def parsed(arguments: str) -> Any:
    """Small models sometimes write broken JSON. Then the model hears that, and tries again."""
    try:
        return json.loads(arguments or "{}")
    except ValueError:
        return arguments
