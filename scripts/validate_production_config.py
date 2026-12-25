from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.core.config import Settings
from dotenv import dotenv_values
from pydantic import ValidationError

REQUIRED_VALUES = (
    "JWT_SECRET",
    "POSTGRES_PASSWORD",
    "REDIS_PASSWORD",
    "METRICS_BEARER_TOKEN",
    "CORS_ORIGINS",
    "ALLOWED_HOSTS",
    "COOKIE_SECURE",
    "COOKIE_SAMESITE",
)
SECRET_VALUES = {
    "JWT_SECRET": 32,
    "POSTGRES_PASSWORD": 16,
    "REDIS_PASSWORD": 16,
    "METRICS_BEARER_TOKEN": 32,
}
PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "development-only",
    "example-only",
    "placeholder",
    "replace-with",
)
JSON_LIST_VALUES = ("CORS_ORIGINS", "ALLOWED_HOSTS", "AI_PROVIDER_FALLBACK_URLS")


def is_placeholder(value: str) -> bool:
    normalized = value.casefold().strip()
    return any(marker in normalized for marker in PLACEHOLDER_MARKERS)


def safe_error(field: str, message: str) -> dict[str, str]:
    return {"field": field, "message": message}


def load_values(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file does not exist: {path}")
    return {
        str(key): str(value)
        for key, value in dotenv_values(path).items()
        if key is not None and value is not None
    }


def validate_template(values: dict[str, str]) -> list[dict[str, str]]:
    errors = [
        safe_error(name, "required template key is missing")
        for name in REQUIRED_VALUES
        if name not in values
    ]
    for name in SECRET_VALUES:
        value = values.get(name, "")
        if value and not is_placeholder(value):
            errors.append(
                safe_error(name, "example secret must remain an obvious placeholder")
            )
    return errors


def validate_deployment(
    values: dict[str, str],
) -> tuple[Settings | None, list[dict[str, str]]]:
    errors = [
        safe_error(name, "required production value is missing")
        for name in REQUIRED_VALUES
        if not values.get(name, "").strip()
    ]
    for name, minimum_length in SECRET_VALUES.items():
        value = values.get(name, "")
        if not value:
            continue
        if is_placeholder(value):
            errors.append(safe_error(name, "placeholder values are not deployable"))
        elif len(value) < minimum_length or len(set(value)) < 8:
            errors.append(
                safe_error(
                    name,
                    f"value does not meet the minimum {minimum_length}-character strength policy",
                )
            )
    for name in ("POSTGRES_PASSWORD", "REDIS_PASSWORD"):
        value = values.get(name, "")
        if value and re.fullmatch(r"[A-Za-z0-9._~-]+", value) is None:
            errors.append(
                safe_error(
                    name,
                    "must use URL-safe characters because Compose embeds it in a service URL",
                )
            )
    if errors:
        return None, errors

    model_values: dict[str, Any] = {
        key.casefold(): value for key, value in values.items()
    }
    for name in JSON_LIST_VALUES:
        if name not in values:
            continue
        try:
            parsed = json.loads(values[name])
        except json.JSONDecodeError:
            errors.append(safe_error(name, "must be a valid JSON array"))
            continue
        if not isinstance(parsed, list) or not all(
            isinstance(item, str) for item in parsed
        ):
            errors.append(safe_error(name, "must be a JSON array of strings"))
            continue
        model_values[name.casefold()] = parsed
    if errors:
        return None, errors

    database_url = values.get("DATABASE_URL")
    if not database_url:
        database_url = (
            "postgresql+asyncpg://"
            f"{quote(values.get('POSTGRES_USER', 'aurum'), safe='')}:"
            f"{quote(values['POSTGRES_PASSWORD'], safe='')}@db:5432/"
            f"{quote(values.get('POSTGRES_DB', 'aurum'), safe='')}"
        )
    redis_url = values.get("REDIS_URL")
    if not redis_url:
        redis_url = f"redis://:{quote(values['REDIS_PASSWORD'], safe='')}@redis:6379/0"
    model_values.update(
        environment="production",
        database_url=database_url,
        redis_url=redis_url,
    )

    try:
        return Settings.model_validate(model_values), []
    except ValidationError as exc:
        validation_errors = [
            safe_error(".".join(str(part) for part in item["loc"]), item["msg"])
            for item in exc.errors(include_input=False)
        ]
        return None, validation_errors


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate Aurum production configuration without printing secret values."
    )
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument(
        "--template",
        action="store_true",
        help="Validate placeholder completeness instead of deployment readiness.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        values = load_values(args.env_file)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "INVALID", "errors": [str(exc)]}, sort_keys=True))
        return 2

    if args.template:
        errors = validate_template(values)
        settings = None
    else:
        settings, errors = validate_deployment(values)
    if errors:
        print(json.dumps({"status": "INVALID", "errors": errors}, sort_keys=True))
        return 2

    summary: dict[str, object] = {
        "status": "TEMPLATE_VALID" if args.template else "VALID",
        "env_file": str(args.env_file),
        "secrets": "validated_not_displayed",
    }
    if settings is not None:
        summary.update(
            environment=settings.environment,
            data_mode=settings.data_mode,
            cors_origin_count=len(settings.cors_origins),
            allowed_host_count=len(settings.allowed_hosts),
            cookie_secure=settings.cookie_secure,
            cookie_samesite=settings.cookie_samesite,
            metrics_enabled=settings.metrics_enabled,
        )
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
