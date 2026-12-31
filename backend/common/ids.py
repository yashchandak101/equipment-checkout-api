import secrets
import uuid
from datetime import datetime


def uuid7_at(moment: datetime) -> uuid.UUID:
    """An ID that sorts at a moment in the past. uuid.uuid7() only makes them for now."""
    milliseconds = int(moment.timestamp() * 1000) & ((1 << 48) - 1)
    value = milliseconds << 80 | 0x7 << 76 | secrets.randbits(12) << 64 | 0b10 << 62
    return uuid.UUID(int=value | secrets.randbits(62))
