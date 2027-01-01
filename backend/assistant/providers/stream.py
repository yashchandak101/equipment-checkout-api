"""Server-sent events, which both kinds of services use to send an answer bit by bit."""

import json
import time
from collections.abc import Generator
from typing import Any

import urllib3
from django.conf import settings

from . import ProviderError

http = urllib3.PoolManager(maxsize=16)


def events(
    url: str, headers: dict[str, str], body: dict[str, Any], deadline: float
) -> Generator[dict[str, Any]]:
    """What arrives, as soon as it does."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise ProviderError("there's no time left")
    # After a long silence, there has to be enough time left for another one to answer.
    silence = min(settings.ASSISTANT_SECONDS / 2, left)
    answer = None
    try:
        answer = http.request(
            "POST",
            url,
            json=body,
            headers=headers,
            timeout=urllib3.Timeout(connect=3, read=silence),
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
