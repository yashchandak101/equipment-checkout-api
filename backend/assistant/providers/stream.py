"""Server-sent events, which both kinds of services use to send an answer bit by bit."""

import json
import time
from collections.abc import Iterator
from typing import Any

import urllib3

from . import ProviderError

http = urllib3.PoolManager(maxsize=16)
# The longest silence. A small model on a slow computer thinks for a while before its first word.
SILENCE = 90


def events(
    url: str, headers: dict[str, str], body: dict[str, Any], deadline: float
) -> Iterator[dict[str, Any]]:
    """What arrives, as soon as it does."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise ProviderError("there's no time left")
    answer = None
    try:
        answer = http.request(
            "POST",
            url,
            json=body,
            headers=headers,
            timeout=urllib3.Timeout(connect=3, read=min(SILENCE, left)),
            retries=False,
            preload_content=False,
        )
        if answer.status != 200:
            # Only the beginning, for the log. It can repeat what we sent.
            raise ProviderError(f"status {answer.status}: {answer.read(300)!r}")
        for line in answer:
            if time.monotonic() > deadline:
                raise ProviderError("it took too long")
            text = line.decode().strip()
            if text.startswith("data:") and (data := text[5:].strip()) != "[DONE]":
                yield json.loads(data)
    except (urllib3.exceptions.HTTPError, OSError, ValueError) as error:
        raise ProviderError(repr(error)) from error
    finally:
        # Closing it in the middle also tells the service to stop.
        if answer is not None:
            answer.close()
