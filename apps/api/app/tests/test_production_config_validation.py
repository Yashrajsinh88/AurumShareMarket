from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
VALIDATOR = PROJECT_ROOT / "scripts" / "validate_production_config.py"


def run_validator(env_file: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), "--env-file", str(env_file), *extra],
        cwd=PROJECT_ROOT / "apps" / "api",
        check=False,
        capture_output=True,
        text=True,
    )


def test_production_validator_accepts_secure_demo_configuration_without_printing_secrets(
    tmp_path: Path,
) -> None:
    secret_values = {
        "POSTGRES_PASSWORD": "Db_2026_B7rN2wQ9xL",
        "REDIS_PASSWORD": "Redis_2026_K7mP3xV9qT",
        "JWT_SECRET": "ProdJwt_2026_9f31dB7wK2sLm8qRx5tV",
        "METRICS_BEARER_TOKEN": "Metrics_2026_B7rN2wQ9xL4sT8vK6mP3",
    }
    env_file = tmp_path / "production.env"
    env_file.write_text(
        "\n".join(
            [
                "DATA_MODE=demo",
                "POSTGRES_DB=aurum",
                "POSTGRES_USER=aurum",
                *(f"{name}={value}" for name, value in secret_values.items()),
                "COOKIE_DOMAIN=terminal.example.com",
                "COOKIE_SECURE=true",
                "COOKIE_SAMESITE=lax",
                'CORS_ORIGINS=["https://terminal.example.com"]',
                'ALLOWED_HOSTS=["terminal.example.com","api","web","nginx"]',
            ]
        ),
        encoding="utf-8",
    )

    result = run_validator(env_file)

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "VALID"
    assert payload["data_mode"] == "demo"
    assert payload["secrets"] == "validated_not_displayed"
    assert all(value not in result.stdout for value in secret_values.values())


def test_production_validator_rejects_missing_values_without_echoing_inputs(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / "invalid.env"
    env_file.write_text("DATA_MODE=demo\nJWT_SECRET=replace-with-a-real-value\n", encoding="utf-8")

    result = run_validator(env_file)

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["status"] == "INVALID"
    assert {item["field"] for item in payload["errors"]} >= {
        "POSTGRES_PASSWORD",
        "REDIS_PASSWORD",
        "METRICS_BEARER_TOKEN",
    }
    assert "replace-with-a-real-value" not in result.stdout


def test_production_example_is_placeholder_only_and_complete() -> None:
    result = run_validator(PROJECT_ROOT / ".env.production.example", "--template")

    assert result.returncode == 0
    assert json.loads(result.stdout)["status"] == "TEMPLATE_VALID"
