from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "development-only",
    "example-only",
    "placeholder",
    "replace-with",
)


def _is_placeholder(value: str) -> bool:
    normalized = value.casefold().strip()
    return any(marker in normalized for marker in _PLACEHOLDER_MARKERS)


def _is_weak_secret(value: str, *, minimum_length: int) -> bool:
    return len(value) < minimum_length or _is_placeholder(value) or len(set(value)) < 8


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    data_mode: Literal["demo", "live"] = "demo"
    enable_action_labels: bool = False

    database_url: str = "postgresql+asyncpg://aurum:aurum@localhost:5432/aurum"
    redis_url: str = "redis://localhost:6379/0"
    auto_create_schema: bool = False

    jwt_secret: SecretStr = SecretStr("development-only-change-me-32-bytes")
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_minutes: int = Field(default=15, ge=5, le=60)
    refresh_token_days: int = Field(default=7, ge=1, le=30)
    cookie_secure: bool = False
    cookie_domain: str | None = None
    cookie_samesite: Literal["lax", "strict"] = "lax"
    registration_enabled: bool = True

    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8080"]
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    max_request_body_bytes: int = Field(default=1_048_576, ge=16_384, le=10_485_760)
    api_rate_limit: int = Field(default=300, ge=10, le=100_000)
    api_rate_window_seconds: int = Field(default=60, ge=10, le=3600)
    rate_limit_local_capacity: int = Field(default=10_000, ge=100, le=1_000_000)
    websocket_connection_rate_limit: int = Field(default=30, ge=1, le=1000)
    websocket_connection_rate_window_seconds: int = Field(default=60, ge=10, le=3600)
    websocket_max_subscriptions: int = Field(default=32, ge=1, le=500)
    websocket_max_message_bytes: int = Field(default=16_384, ge=1024, le=1_048_576)
    websocket_idle_timeout_seconds: int = Field(default=45, ge=10, le=300)

    live_provider_enabled: bool = False
    live_provider_name: str | None = None
    live_poll_interval_seconds: float = Field(default=120, ge=60, le=600)
    live_history_bootstrap_limit: int = Field(default=240, ge=100, le=1000)
    twelve_data_api_key: SecretStr | None = None
    twelve_data_timeout_seconds: float = Field(default=15, ge=1, le=60)
    upstox_access_token: SecretStr | None = None
    upstox_symbol_map: dict[str, str] = Field(default_factory=dict)
    live_disabled_symbols: set[str] = Field(default_factory=set)
    upstox_timeout_seconds: float = Field(default=15, ge=1, le=60)
    option_capture_enabled: bool = False
    option_capture_interval_seconds: int = Field(default=60, ge=30, le=300)
    option_capture_strikes_each_side: int = Field(default=15, ge=1, le=50)
    orb_paper_units: int = Field(default=1, ge=1, le=10000)
    orb_paper_round_trip_cost: Decimal = Field(
        default=Decimal("40"), ge=0, le=100000, decimal_places=2
    )
    provider_failure_threshold: int = Field(default=3, ge=1, le=20)
    provider_recovery_seconds: float = Field(default=30.0, ge=1, le=600)
    stream_reconnect_initial_seconds: float = Field(default=1.0, ge=0.1, le=30)
    stream_reconnect_max_seconds: float = Field(default=30.0, ge=1, le=300)
    demo_tick_interval_seconds: float = Field(default=1.0, ge=0.25, le=60)
    quote_stale_after_seconds: int = Field(default=15, ge=1)
    candle_stale_after_seconds: int = Field(default=600, ge=60)
    abnormal_price_change_ratio: float = Field(default=0.2, gt=0, le=1)
    max_candle_limit: int = Field(default=1000, ge=100, le=5000)
    structure_warmup_candle_limit: int = Field(default=1000, ge=100, le=10_000)
    gold_event_mode_lead_minutes: int = Field(default=60, ge=5, le=240)
    news_provider_enabled: bool = False
    news_provider_name: str | None = None
    news_poll_interval_seconds: int = Field(default=60, ge=15, le=3600)
    news_alert_importance_threshold: int = Field(default=75, ge=1, le=100)
    news_reaction_window_minutes: int = Field(default=60, ge=5, le=1440)
    news_reaction_threshold_percent: float = Field(default=0.35, gt=0, le=20)
    setup_scan_interval_seconds: int = Field(default=30, ge=15, le=3600)
    setup_ready_threshold: int = Field(default=80, ge=1, le=100)
    setup_forming_threshold: int = Field(default=65, ge=1, le=100)
    setup_minimum_completeness: int = Field(default=60, ge=1, le=100)
    setup_gold_horizon_minutes: int = Field(default=360, ge=5, le=10_080)
    setup_india_horizon_minutes: int = Field(default=1440, ge=5, le=10_080)
    setup_gold_weights: dict[str, int] = Field(
        default_factory=lambda: {
            "structure": 20,
            "liquidity": 15,
            "flow": 15,
            "macro": 15,
            "breakout_quality": 10,
            "session_context": 10,
            "news_events": 10,
            "location": 5,
        }
    )
    setup_india_weights: dict[str, int] = Field(
        default_factory=lambda: {
            "structure": 20,
            "volume": 15,
            "liquidity": 10,
            "relative_strength": 15,
            "sector": 10,
            "market_breadth": 10,
            "news": 10,
            "location_risk": 10,
        }
    )
    why_moved_primary_threshold: int = Field(default=70, ge=1, le=100)
    why_moved_high_confidence_threshold: int = Field(default=80, ge=1, le=100)
    why_moved_medium_confidence_threshold: int = Field(default=60, ge=1, le=100)
    why_moved_volume_expansion_ratio: Decimal = Field(
        default=Decimal("1.20"), gt=Decimal(1), le=Decimal(10)
    )
    why_moved_maximum_timeline_events: int = Field(default=100, ge=10, le=500)

    ai_provider_enabled: bool = False
    ai_provider_name: str | None = None
    ai_provider_model: str | None = None
    ai_provider_url: str | None = None
    ai_provider_fallback_urls: list[str] = Field(default_factory=list)
    ai_provider_api_key: SecretStr | None = None
    ai_provider_timeout_seconds: float = Field(default=30.0, ge=1, le=120)
    ai_chat_rate_limit: int = Field(default=20, ge=1, le=200)
    ai_chat_rate_window_seconds: int = Field(default=60, ge=10, le=3600)

    auth_rate_limit: int = Field(default=10, ge=1, le=100)
    auth_rate_window_seconds: int = Field(default=60, ge=10, le=3600)

    metrics_enabled: bool = True
    metrics_bearer_token: SecretStr | None = None
    readiness_require_redis: bool = False
    readiness_cache_seconds: float = Field(default=1.0, ge=0.1, le=10)
    audit_log_page_limit: int = Field(default=100, ge=10, le=500)

    alerts_enabled: bool = True
    alert_retention_days: int = Field(default=30, ge=1, le=365)
    alert_page_limit: int = Field(default=100, ge=10, le=500)
    alerts_setup_invalidation: bool = True
    alert_setup_ready_quality: int = Field(default=80, ge=1, le=100)

    @field_validator("cors_origins", "allowed_hosts")
    @classmethod
    def ensure_non_empty_list(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise ValueError("at least one value is required")
        return cleaned

    @model_validator(mode="after")
    def validate_production_safety(self) -> Settings:
        if len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 characters")
        if self.data_mode == "live" and not self.live_provider_enabled:
            raise ValueError(
                "DATA_MODE=live requires LIVE_PROVIDER_ENABLED=true and an authorized adapter"
            )
        if self.live_provider_enabled and not self.live_provider_name:
            raise ValueError(
                "LIVE_PROVIDER_ENABLED=true requires LIVE_PROVIDER_NAME for an authorized adapter"
            )
        if self.data_mode == "live":
            if self.live_provider_name not in {"upstox", "twelve_upstox"}:
                raise ValueError("LIVE_PROVIDER_NAME must be upstox or twelve_upstox")
            credentials = [("UPSTOX_ACCESS_TOKEN", self.upstox_access_token)]
            if self.live_provider_name == "twelve_upstox":
                credentials.append(("TWELVE_DATA_API_KEY", self.twelve_data_api_key))
            for name, value in credentials:
                if value is None or not value.get_secret_value().strip():
                    raise ValueError(f"{name} is required for live data")
            if not self.upstox_symbol_map:
                raise ValueError("UPSTOX_SYMBOL_MAP is required for live data")
        if self.option_capture_enabled and (
            self.data_mode != "live" or self.live_provider_name not in {"upstox", "twelve_upstox"}
        ):
            raise ValueError("OPTION_CAPTURE_ENABLED requires Upstox live data")
        if self.news_provider_enabled and not self.news_provider_name:
            raise ValueError(
                "NEWS_PROVIDER_ENABLED=true requires NEWS_PROVIDER_NAME for an authorized adapter"
            )
        if self.ai_provider_enabled and not all(
            (
                self.ai_provider_name,
                self.ai_provider_model,
                self.ai_provider_url,
                self.ai_provider_api_key,
            )
        ):
            raise ValueError(
                "AI_PROVIDER_ENABLED=true requires provider name, model, URL, and API key"
            )
        expected_gold = {
            "structure",
            "liquidity",
            "flow",
            "macro",
            "breakout_quality",
            "session_context",
            "news_events",
            "location",
        }
        expected_india = {
            "structure",
            "volume",
            "liquidity",
            "relative_strength",
            "sector",
            "market_breadth",
            "news",
            "location_risk",
        }
        for label, weights, expected in (
            ("Gold", self.setup_gold_weights, expected_gold),
            ("India", self.setup_india_weights, expected_india),
        ):
            if set(weights) != expected or any(
                value < 0 or value > 100 for value in weights.values()
            ):
                raise ValueError(f"{label} setup weights use an invalid component set or weight")
            if sum(weights.values()) != 100:
                raise ValueError(f"{label} setup weights must sum to 100")
        if self.setup_ready_threshold <= self.setup_forming_threshold:
            raise ValueError("SETUP_READY_THRESHOLD must exceed SETUP_FORMING_THRESHOLD")
        if self.why_moved_high_confidence_threshold <= self.why_moved_medium_confidence_threshold:
            raise ValueError("WHY_MOVED_HIGH_CONFIDENCE_THRESHOLD must exceed the medium threshold")
        if self.environment == "production":
            jwt_secret = self.jwt_secret.get_secret_value()
            if _is_weak_secret(jwt_secret, minimum_length=32):
                raise ValueError("JWT_SECRET must be a strong non-placeholder production value")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if self.cookie_domain is not None:
                cookie_domain = self.cookie_domain.strip().casefold()
                if (
                    not cookie_domain
                    or "*" in cookie_domain
                    or "://" in cookie_domain
                    or "/" in cookie_domain
                ):
                    raise ValueError("COOKIE_DOMAIN must be an exact hostname when configured")
                external_hosts = {item.casefold() for item in self.allowed_hosts}
                if cookie_domain not in external_hosts:
                    raise ValueError("COOKIE_DOMAIN must be present in ALLOWED_HOSTS")
            if any("*" in item for item in self.cors_origins):
                raise ValueError("CORS_ORIGINS cannot contain a wildcard in production")
            if any("*" in item for item in self.allowed_hosts):
                raise ValueError("ALLOWED_HOSTS cannot contain a wildcard in production")
            for origin in self.cors_origins:
                parsed_origin = urlparse(origin)
                if parsed_origin.scheme != "https":
                    raise ValueError("Production CORS origins must use HTTPS")
                if (
                    not parsed_origin.hostname
                    or parsed_origin.username is not None
                    or parsed_origin.password is not None
                    or parsed_origin.path not in {"", "/"}
                    or parsed_origin.params
                    or parsed_origin.query
                    or parsed_origin.fragment
                ):
                    raise ValueError("Production CORS origins must be exact HTTPS origins")
            if any("://" in host or "/" in host or not host.strip() for host in self.allowed_hosts):
                raise ValueError("ALLOWED_HOSTS must contain exact hostnames without schemes")
            if self.metrics_enabled and self.metrics_bearer_token is None:
                raise ValueError("METRICS_BEARER_TOKEN is required when metrics are enabled")
            if self.metrics_bearer_token is not None and (
                _is_weak_secret(self.metrics_bearer_token.get_secret_value(), minimum_length=32)
            ):
                raise ValueError(
                    "METRICS_BEARER_TOKEN must contain at least 32 non-placeholder characters"
                )
            database_password = urlparse(self.database_url).password
            if (
                database_password is None
                or _is_weak_secret(database_password, minimum_length=16)
                or database_password.casefold() == "aurum"
            ):
                raise ValueError(
                    "Production DATABASE_URL requires a non-placeholder password "
                    "of at least 16 characters"
                )
            redis_password = urlparse(self.redis_url).password
            if redis_password is None or _is_weak_secret(redis_password, minimum_length=16):
                raise ValueError(
                    "Production REDIS_URL requires a non-placeholder password "
                    "of at least 16 characters"
                )
            configured_ai_urls = [
                item for item in [self.ai_provider_url, *self.ai_provider_fallback_urls] if item
            ]
            if any(urlparse(item).scheme != "https" for item in configured_ai_urls):
                raise ValueError("Production AI provider URLs must use HTTPS")
        if self.stream_reconnect_max_seconds < self.stream_reconnect_initial_seconds:
            raise ValueError(
                "STREAM_RECONNECT_MAX_SECONDS must be at least the initial reconnect delay"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
