"""Your cloud personality, decided by rules first so it works without any AI."""
from __future__ import annotations

from dataclasses import dataclass

from .stats import Wrapped


@dataclass(frozen=True)
class Personality:
    name: str
    tagline: str
    why: str


def _share(w: Wrapped, *keywords: str) -> float:
    total = sum(c for s, c in w.top_services_all if any(k in s.lower() for k in keywords))
    return total / w.total if w.total else 0.0


def decide(w: Wrapped) -> Personality:
    ai = _share(w, "openai", "cognitive", "machine learning", "ai foundry", "ai services")
    compute = _share(w, "virtual machine", "kubernetes", "container", "app service", "functions")
    storage = _share(w, "storage", "backup", "disk")
    data = _share(w, "sql", "cosmos", "postgres", "mysql", "synapse", "databricks", "data factory")
    observ = _share(w, "log analytics", "monitor", "application insights", "sentinel")

    if ai >= 0.15 or (w.fastest_grower and any(k in w.fastest_grower[0].lower() for k in ("openai", "cognitive", "machine learning"))):
        return Personality("The AI Pioneer", "Your tokens grew faster than your coffee budget.",
                           f"AI services were {ai:.0%} of spend" + (f" and {w.fastest_grower[0]} grew fastest" if w.fastest_grower else ""))
    if w.weekend_premium > -0.05 and w.weekend_share > 0.27:
        return Personality("The Night Owl", "Your cloud never sleeps. Neither does your bill.",
                           f"weekends cost as much as weekdays ({w.weekend_share:.0%} of spend on Sat/Sun)")
    if observ >= 0.12:
        return Personality("The Watcher", "You log everything. Everything.",
                           f"monitoring and logs were {observ:.0%} of spend")
    if storage >= 0.30:
        return Personality("The Collector", "You never delete anything, just in case.",
                           f"storage and backups were {storage:.0%} of spend")
    if data >= 0.30:
        return Personality("The Data Hoarder", "Every row is precious.",
                           f"databases were {data:.0%} of spend")
    if w.service_count >= 25:
        return Personality("The Explorer", "You tried every service in the catalog. Twice.",
                           f"you paid for {w.service_count} different services")
    if compute >= 0.5:
        return Personality("The Heavy Lifter", "Big VMs, big clusters, big energy.",
                           f"compute was {compute:.0%} of spend")
    return Personality("The Minimalist", "Lean, tidy and suspiciously cheap.",
                       "no single habit dominated your bill")
