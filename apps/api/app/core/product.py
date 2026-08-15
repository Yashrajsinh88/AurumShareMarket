from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel


class ProductBrand(BaseModel):
    name: str
    shortName: str
    tagline: str


def _default_product_path() -> Path:
    configured = os.getenv("PRODUCT_CONFIG_PATH")
    if configured:
        return Path(configured)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "product.config.json"
        if candidate.exists():
            return candidate
    raise RuntimeError("product.config.json could not be located")


@lru_cache
def get_product_brand() -> ProductBrand:
    path = _default_product_path()
    return ProductBrand.model_validate(json.loads(path.read_text(encoding="utf-8")))
