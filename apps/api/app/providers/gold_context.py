from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from app.engines.gold.schemas import EconomicEvent, MacroObservation


@dataclass(frozen=True, slots=True)
class GoldContextProviderDescriptor:
    name: str
    display_name: str
    available: bool
    reason: str | None = None


class GoldContextProvider(ABC):
    descriptor: GoldContextProviderDescriptor

    @abstractmethod
    async def get_gold_macro(self, as_of: datetime) -> list[MacroObservation]:
        raise NotImplementedError

    @abstractmethod
    async def get_economic_events(self, as_of: datetime, until: datetime) -> list[EconomicEvent]:
        raise NotImplementedError


class UnavailableGoldContextProvider(GoldContextProvider):
    descriptor = GoldContextProviderDescriptor(
        name="unconfigured",
        display_name="No authorized Gold context provider",
        available=False,
        reason=(
            "No authorized macro/economic-calendar adapter is configured; no observations "
            "or events were substituted."
        ),
    )

    async def get_gold_macro(self, as_of: datetime) -> list[MacroObservation]:
        del as_of
        return []

    async def get_economic_events(self, as_of: datetime, until: datetime) -> list[EconomicEvent]:
        del as_of, until
        return []
