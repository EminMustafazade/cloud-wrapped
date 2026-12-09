"""Turns cost records into the numbers a Wrapped needs."""
from __future__ import annotations

import hashlib
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from .model import Dataset

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


@dataclass
class Spike:
    day: date
    cost: float
    times_normal: float
    top_service: str
    top_service_cost: float


@dataclass
class Wrapped:
    scope_name: str
    currency: str
    start: date
    end: date
    total: float
    days: int
    daily_avg: float
    top_services: list[tuple[str, float]]
    top_groups: list[tuple[str, float]]
    service_count: int
    monthly: list[tuple[str, float]]
    busiest_month: tuple[str, float]
    spike: Spike | None
    weekend_share: float          # share of spend that landed on Sat/Sun
    weekend_premium: float        # how much more an average weekend day costs vs weekday (ratio-1)
    fastest_grower: tuple[str, float, float] | None  # service, first-quarter-ish daily avg, last-quarter-ish daily avg
    savings_total: float
    savings: list = field(default_factory=list)
    resource_count: int | None = None

    def share(self, service: str) -> float:
        cost = dict(self.top_services_all).get(service, 0.0)
        return cost / self.total if self.total else 0.0

    top_services_all: list[tuple[str, float]] = field(default_factory=list)


def redact(name: str) -> str:
    """Stable, non-reversible label for resource group names you don't want to share."""
    if name in ("(none)", ""):
        return name
    return "rg-" + hashlib.sha256(name.encode()).hexdigest()[:6]


def compute(ds: Dataset, redact_names: bool = False) -> Wrapped:
    if not ds.records:
        raise ValueError("no cost data in the selected period")

    by_service: dict[str, float] = defaultdict(float)
    by_group: dict[str, float] = defaultdict(float)
    by_day: dict[date, float] = defaultdict(float)
    by_day_service: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_month: dict[int, float] = defaultdict(float)
    for r in ds.records:
        by_service[r.service] += r.cost
        by_group[redact(r.resource_group) if redact_names else r.resource_group] += r.cost
        by_day[r.day] += r.cost
        by_day_service[r.day][r.service] += r.cost
        by_month[r.day.month] += r.cost

    total = sum(by_service.values())
    start, end = min(by_day), max(by_day)
    days = (end - start).days + 1
    services_sorted = sorted(by_service.items(), key=lambda kv: kv[1], reverse=True)
    groups_sorted = sorted(by_group.items(), key=lambda kv: kv[1], reverse=True)
    monthly = [(MONTHS[m - 1], by_month[m]) for m in sorted(by_month)]
    busiest = max(monthly, key=lambda kv: kv[1])

    # Biggest spike: the day furthest above the median day.
    daily_values = list(by_day.values())
    median = statistics.median(daily_values)
    spike = None
    if median > 0 and len(daily_values) >= 7:
        spike_day = max(by_day, key=by_day.get)
        ratio = by_day[spike_day] / median
        if ratio >= 1.5:
            svc, svc_cost = max(by_day_service[spike_day].items(), key=lambda kv: kv[1])
            spike = Spike(spike_day, by_day[spike_day], ratio, svc, svc_cost)

    weekend = [v for d, v in by_day.items() if d.weekday() >= 5]
    weekday = [v for d, v in by_day.items() if d.weekday() < 5]
    weekend_share = sum(weekend) / total if total else 0.0
    weekend_premium = 0.0
    if weekend and weekday and statistics.mean(weekday) > 0:
        weekend_premium = statistics.mean(weekend) / statistics.mean(weekday) - 1

    # Fastest grower: compare each service's daily average in the first vs last quarter of the period.
    q = max(days // 4, 7)
    early_cut, late_cut = start.toordinal() + q, end.toordinal() - q
    early, late = defaultdict(float), defaultdict(float)
    for r in ds.records:
        o = r.day.toordinal()
        if o < early_cut:
            early[r.service] += r.cost
        elif o > late_cut:
            late[r.service] += r.cost
    grower = None
    best = 0.0
    for svc in by_service:
        e, l = early[svc] / q, late[svc] / q
        growth = l - e
        if growth > best and l > 1:
            best, grower = growth, (svc, e, l)

    return Wrapped(
        scope_name=ds.scope_name, currency=ds.currency, start=start, end=end, total=total, days=days,
        daily_avg=total / days, top_services=services_sorted[:5], top_groups=groups_sorted[:5],
        service_count=len(by_service), monthly=monthly, busiest_month=busiest, spike=spike,
        weekend_share=weekend_share, weekend_premium=weekend_premium, fastest_grower=grower,
        savings_total=sum(s.annual_savings for s in ds.savings), savings=ds.savings[:3],
        resource_count=ds.resource_count, top_services_all=services_sorted,
    )


def money(amount: float, currency: str = "USD") -> str:
    symbol = {"USD": "$", "CAD": "$", "EUR": "€", "GBP": "£", "AUD": "$"}.get(currency.upper(), "")
    suffix = "" if symbol else f" {currency}"
    if amount >= 100_000:
        return f"{symbol}{amount/1000:,.0f}K{suffix}"
    if amount >= 10_000:
        return f"{symbol}{amount/1000:,.1f}K{suffix}"
    if amount < 10:
        return f"{symbol}{amount:,.2f}{suffix}"  # small bills: $0.20, not $0
    return f"{symbol}{amount:,.0f}{suffix}"
