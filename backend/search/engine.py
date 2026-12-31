"""Talks to Elasticsearch, or to OpenSearch, which answers these few requests in the same way.

Both projects have a Python client, and each of them refuses the other's server. This needs six
requests, so it does without.
"""

import json
from collections.abc import Iterable
from typing import Any

import urllib3
from django.conf import settings
from urllib3.util import Url, parse_url

from common.breaker import CircuitBreaker

# A search that takes longer than this isn't worth waiting for: PostgreSQL finds things too.
SEARCH_TIMEOUT = urllib3.Timeout(connect=0.5, read=1.5)
WRITE_TIMEOUT = urllib3.Timeout(connect=3, read=60)
CONFLICT = 409  # The index has a newer version already.

http = urllib3.PoolManager(retries=False, maxsize=4)
breaker = CircuitBreaker("search", pause_seconds=10)


class EngineError(Exception):
    """The search engine is down, or refused something. Only the first is worth a pause."""

    def __init__(self, message: str, *, is_down: bool = False) -> None:
        super().__init__(message)
        self.is_down = is_down


def is_configured() -> bool:
    return bool(settings.SEARCH_URL)


def ask(
    method: str,
    path: str,
    body: Any = None,
    *,
    lines: Iterable[Any] | None = None,
    timeout: urllib3.Timeout = WRITE_TIMEOUT,
    missing: Any = None,
) -> Any:
    """Sends JSON and gives back JSON. `lines` is for bulk requests, which have one per line."""
    address, headers = _address()
    if lines is not None:
        content = "".join(f"{json.dumps(line)}\n" for line in lines)
        headers["content-type"] = "application/x-ndjson"
    else:
        content = json.dumps(body) if body is not None else ""
        headers["content-type"] = "application/json"
    try:
        answer = http.request(
            method, f"{address}{path}", body=content.encode(), headers=headers, timeout=timeout
        )
    except urllib3.exceptions.HTTPError as error:
        raise EngineError(type(error).__name__, is_down=True) from error
    if answer.status == 404 and missing is not None:
        return missing
    if answer.status >= 400:
        message = f"{method} {path.split('?')[0]}: {answer.status} {answer.data[:300]!r}"
        raise EngineError(message, is_down=answer.status >= 500 or answer.status == 429)
    return answer.json() if answer.data else {}


def _address() -> tuple[str, dict[str, str]]:
    """The user name and password can be in the address, and belong in a header."""
    url = parse_url(settings.SEARCH_URL)
    headers = urllib3.make_headers(basic_auth=url.auth) if url.auth else {}
    clean = Url(url.scheme, None, url.host, url.port, (url.path or "").rstrip("/"))
    return clean.url, headers


# --- Indexes ----------------------------------------------------------------


def create_index(name: str, definition: dict[str, Any]) -> None:
    ask("PUT", f"/{name}", definition)


def delete_index(name: str) -> None:
    ask("DELETE", f"/{name}", missing={})


def indexes_behind(alias: str) -> list[str]:
    """The real indexes that a name stands for. Normally exactly one, and at first none."""
    return list(ask("GET", f"/_alias/{alias}", missing={}))


def point(alias: str, to: str) -> list[str]:
    """Moves the name to another index in one step, so nobody ever searches in nothing.
    Gives back the indexes that aren't needed any more."""
    before = [name for name in indexes_behind(alias) if name != to]
    moves = [{"remove": {"index": name, "alias": alias}} for name in before]
    ask("POST", "/_aliases", {"actions": [*moves, {"add": {"index": to, "alias": alias}}]})
    return before


def refresh(index: str) -> None:
    """Makes everything that was written visible to searches. That happens every second anyway."""
    ask("POST", f"/{index}/_refresh")


# --- Documents --------------------------------------------------------------


type Write = tuple[str, int, dict[str, Any] | None]


def write(index: str, documents: Iterable[Write], *, is_alias: bool = False) -> None:
    """Saves many documents: the ID, the version, and the content. None deletes one.

    Workers can overtake each other. The version makes sure that old news never replaces newer.
    """
    lines: list[Any] = []
    for key, version, content in documents:
        about = {
            "_id": key,
            "routing": key.split(":")[0],
            "version": version,
            "version_type": "external_gte",
        }
        lines.extend([{"delete": about}] if content is None else [{"index": about}, content])
    if not lines:
        return
    # `require_alias`: otherwise a missing index creates itself, with a guessed definition.
    # `wait_for`: when this returns, searches can see it. An index does that once a second.
    options = "require_alias=true&refresh=wait_for" if is_alias else "require_alias=false"
    path = f"/{index}/_bulk?{options}"
    answer = ask("POST", path, lines=lines)
    if answer["errors"]:
        results = [result for item in answer["items"] for result in item.values()]
        failed = [r["error"] for r in results if "error" in r and r["status"] != CONFLICT]
        if failed:
            raise EngineError(f"{len(failed)} documents failed, such as: {failed[0]}")


def search(index: str, routing: str, query: dict[str, Any]) -> list[str]:
    """The IDs of what matches, best first."""
    answer = ask("POST", f"/{index}/_search?routing={routing}", query, timeout=SEARCH_TIMEOUT)
    return [hit["_id"] for hit in answer["hits"]["hits"]]
