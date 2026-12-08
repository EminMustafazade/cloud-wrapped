"""Plain data types shared by every module."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class CostRecord:
    day: date
    service: str
    resource_group: str
    cost: float


@dataclass(frozen=True)
class Saving:
    """A cost recommendation, usually from Azure Advisor."""
    title: str
    annual_savings: float
    resource: str = ""


@dataclass
class Dataset:
    records: list[CostRecord]
    currency: str = "USD"
    scope_name: str = "Azure subscription"
    savings: list[Saving] = field(default_factory=list)
    resource_count: int | None = None

    @property
    def start(self) -> date | None:
        return min((r.day for r in self.records), default=None)

    @property
    def end(self) -> date | None:
        return max((r.day for r in self.records), default=None)
