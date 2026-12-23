"""Object type and satellite family read from catalogue names."""

import re
from typing import Literal

ObjectType = Literal["PAYLOAD", "ROCKET_BODY", "DEBRIS", "UNIDENTIFIED"]

_DEBRIS = re.compile(r"\bDEB\b")
_ROCKET_BODY = re.compile(r"\b(R/B|ROCKET|STAGE|BODY|CENTAUR)\b")
# Launch pieces that are not identified yet, e.g. "2025-013D" or "GUOWANG OBJECT A".
_UNIDENTIFIED = re.compile(r"^\d{4}-\d{3}|\bOBJECT [A-Z]{1,3}$")
_FAMILY_END = re.compile(r"[\s\-(\d]")


def object_type(name: str) -> ObjectType:
    """Classify an object by the naming conventions of the public catalogue."""
    name = name.upper()
    if _DEBRIS.search(name):
        return "DEBRIS"
    if _ROCKET_BODY.search(name):
        return "ROCKET_BODY"
    return "UNIDENTIFIED" if _UNIDENTIFIED.search(name) else "PAYLOAD"


def satellite_family(name: str) -> str:
    """First word of the name without its serial number: ``STARLINK-1007`` gives ``STARLINK``."""
    return _FAMILY_END.split(name.strip().upper(), maxsplit=1)[0]
