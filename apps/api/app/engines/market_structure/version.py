from __future__ import annotations

import uuid

MARKET_STRUCTURE_ENGINE_VERSION = "2.0.0"
_ENGINE_NAMESPACE = uuid.UUID("8bd67454-e874-4ec9-92ae-a4774babd3ba")


def deterministic_id(*parts: object) -> str:
    value = "|".join(str(part) for part in parts)
    return str(uuid.uuid5(_ENGINE_NAMESPACE, value))
