from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from app.engines.india.schemas import CorporateAnnouncement


@dataclass(frozen=True, slots=True)
class IndiaContextProviderDescriptor:
    name: str
    display_name: str
    announcements_available: bool
    institutional_flow_available: bool
    reason: str | None = None


class IndiaContextProvider(ABC):
    descriptor: IndiaContextProviderDescriptor

    @abstractmethod
    async def get_corporate_announcements(
        self, since: datetime, until: datetime
    ) -> list[CorporateAnnouncement]:
        raise NotImplementedError


class UnavailableIndiaContextProvider(IndiaContextProvider):
    descriptor = IndiaContextProviderDescriptor(
        name="unconfigured",
        display_name="No authorized India context provider",
        announcements_available=False,
        institutional_flow_available=False,
        reason=(
            "No authorized NSE corporate-announcement or FII/DII adapter is configured; "
            "no events or flows were substituted."
        ),
    )

    async def get_corporate_announcements(
        self, since: datetime, until: datetime
    ) -> list[CorporateAnnouncement]:
        del since, until
        return []
