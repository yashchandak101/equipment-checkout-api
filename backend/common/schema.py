"""Finishing touches to the generated API description (docs/openapi.yml)."""

from typing import Any


def answers_are_complete(result: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    """Marks every field of an answer as always there, even one you don't have to send.

    Without this, clients would have to check for missing fields that are never missing.
    """
    for name, schema in result["components"]["schemas"].items():
        if not name.endswith("Request") and "properties" in schema:
            schema["required"] = sorted(schema["properties"])
    return result
