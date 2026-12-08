"""Where the cost data comes from.

- azure: the Cost Management Query API and Azure Advisor, through your `az login`
- csv:   a Cost Management export (or any CSV with date, service, resource group, cost)
- demo:  a realistic made-up year, for trying it out without an Azure account
"""
from __future__ import annotations

import csv
import json
import math
import random
import subprocess
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .model import CostRecord, Dataset, Saving

COST_API_VERSION = "2023-11-01"


# --------------------------------------------------------------------------- #
# Azure
# --------------------------------------------------------------------------- #
class AzureError(RuntimeError):
    pass


def _az(args: list[str], runner=subprocess.run) -> object:
    proc = runner(["az", *args, "-o", "json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AzureError(proc.stderr.strip() or f"az {' '.join(args)} failed")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def _parse_usage_date(value) -> date:
    s = str(value)
    if len(s) == 8 and s.isdigit():  # 20261208
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    return datetime.fromisoformat(s.replace("Z", "+00:00")).date()


def parse_cost_query(payload: dict) -> tuple[list[CostRecord], str | None]:
    """Turn one page of a Cost Management query response into records."""
    props = payload.get("properties", payload)
    cols = [c["name"] for c in props.get("columns", [])]
    idx = {name.lower(): i for i, name in enumerate(cols)}

    def col(*names):
        for n in names:
            if n.lower() in idx:
                return idx[n.lower()]
        return None

    i_cost = col("Cost", "PreTaxCost", "CostUSD")
    i_date = col("UsageDate", "Date", "BillingMonth")
    i_svc = col("ServiceName", "MeterCategory")
    i_rg = col("ResourceGroupName", "ResourceGroup")
    i_cur = col("Currency")
    if i_cost is None or i_date is None:
        raise AzureError(f"unexpected cost query columns: {cols}")

    records, currency = [], None
    for row in props.get("rows", []):
        cost = float(row[i_cost] or 0)
        if cost == 0:
            continue
        currency = currency or (row[i_cur] if i_cur is not None else None)
        records.append(CostRecord(
            day=_parse_usage_date(row[i_date]),
            service=(row[i_svc] if i_svc is not None else "") or "Other",
            resource_group=((row[i_rg] if i_rg is not None else "") or "(none)").lower(),
            cost=cost,
        ))
    return records, currency


def parse_advisor(items: list[dict]) -> list[Saving]:
    out = []
    for it in items or []:
        ext = it.get("extendedProperties") or {}
        try:
            amount = float(ext.get("annualSavingsAmount") or ext.get("savingsAmount") or 0)
        except ValueError:
            amount = 0.0
        if amount <= 0:
            continue
        title = (it.get("shortDescription") or {}).get("solution") or (it.get("shortDescription") or {}).get("problem") or "Cost recommendation"
        out.append(Saving(title=title, annual_savings=amount, resource=it.get("impactedValue", "")))
    return sorted(out, key=lambda s: s.annual_savings, reverse=True)


def from_azure(subscription: str | None = None, year: int | None = None, runner=subprocess.run,
               sleep=time.sleep) -> Dataset:
    account = _az(["account", "show"] + (["--subscription", subscription] if subscription else []), runner)
    sub_id, sub_name = account["id"], account.get("name", "Azure subscription")

    today = date.today()
    year = year or today.year
    start = date(year, 1, 1)
    end = min(date(year, 12, 31), today)
    body = {
        "type": "ActualCost",
        "timeframe": "Custom",
        "timePeriod": {"from": f"{start}T00:00:00Z", "to": f"{end}T23:59:59Z"},
        "dataset": {
            "granularity": "Daily",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
            "grouping": [
                {"type": "Dimension", "name": "ServiceName"},
                {"type": "Dimension", "name": "ResourceGroupName"},
            ],
        },
    }
    url = (f"https://management.azure.com/subscriptions/{sub_id}/providers/"
           f"Microsoft.CostManagement/query?api-version={COST_API_VERSION}")

    records, currency = [], None
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(body, fh)
        body_file = fh.name
    try:
        while url:
            for attempt in range(5):  # the Cost API rate limits aggressively
                try:
                    page = _az(["rest", "--method", "post", "--url", url, "--body", f"@{body_file}"], runner)
                    break
                except AzureError as e:
                    if "429" in str(e) or "Too Many Requests" in str(e):
                        sleep(10 * (attempt + 1))
                        continue
                    raise
            else:
                raise AzureError("Cost Management API kept rate limiting; try again in a minute")
            recs, cur = parse_cost_query(page)
            records += recs
            currency = currency or cur
            url = (page.get("properties") or {}).get("nextLink")
    finally:
        Path(body_file).unlink(missing_ok=True)

    try:
        savings = parse_advisor(_az(["advisor", "recommendation", "list", "--category", "Cost",
                                     "--subscription", sub_id], runner))
    except AzureError:
        savings = []
    try:
        resources = _az(["resource", "list", "--subscription", sub_id, "--query", "length(@)"], runner)
    except AzureError:
        resources = None

    return Dataset(records=records, currency=currency or "USD", scope_name=sub_name,
                   savings=savings, resource_count=resources if isinstance(resources, int) else None)


# --------------------------------------------------------------------------- #
# CSV (Cost Management export, or anything close to it)
# --------------------------------------------------------------------------- #
_DATE_COLS = ["date", "usagedate", "usage_date", "billingperiodstartdate"]
_SVC_COLS = ["servicename", "service", "metercategory", "consumedservice"]
_RG_COLS = ["resourcegroupname", "resourcegroup", "resource_group"]
_COST_COLS = ["costinbillingcurrency", "cost", "pretaxcost", "costusd", "costinusd", "amount"]
_CUR_COLS = ["billingcurrency", "billingcurrencycode", "currency"]


def _pick(header: dict[str, str], options: list[str]) -> str | None:
    for o in options:
        if o in header:
            return header[o]
    return None


def _parse_csv_date(s: str) -> date:
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y%m%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s[:10] if fmt != "%Y%m%d" else s[:8], fmt).date()
        except ValueError:
            continue
    return datetime.fromisoformat(s.replace("Z", "+00:00")).date()


def from_csv(path: str | Path, scope_name: str = "Azure subscription") -> Dataset:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = {h.lower().replace(" ", ""): h for h in (reader.fieldnames or [])}
        c_date, c_svc = _pick(header, _DATE_COLS), _pick(header, _SVC_COLS)
        c_rg, c_cost, c_cur = _pick(header, _RG_COLS), _pick(header, _COST_COLS), _pick(header, _CUR_COLS)
        if not (c_date and c_cost):
            raise ValueError(f"CSV needs a date and a cost column; found {reader.fieldnames}")
        records, currency = [], None
        for row in reader:
            try:
                cost = float((row.get(c_cost) or "0").replace(",", ""))
            except ValueError:
                continue
            if cost == 0:
                continue
            currency = currency or (row.get(c_cur) if c_cur else None)
            records.append(CostRecord(
                day=_parse_csv_date(row[c_date]),
                service=(row.get(c_svc) if c_svc else "") or "Other",
                resource_group=((row.get(c_rg) if c_rg else "") or "(none)").lower(),
                cost=cost,
            ))
    return Dataset(records=records, currency=currency or "USD", scope_name=scope_name)


# --------------------------------------------------------------------------- #
# Demo data
# --------------------------------------------------------------------------- #
def demo(year: int = 2026, seed: int = 7, through: date | None = None) -> Dataset:
    """A plausible small-company subscription with a few stories baked in:
    a dev VM left on over weekends, an AI experiment that grew, a log ingestion spike."""
    rng = random.Random(seed)
    end = through or date(year, 12, 31)
    services = {
        # service: (resource group, base daily cost, weekend factor)
        "Virtual Machines": ("rg-app-prod", 38.0, 1.0),
        "Storage": ("rg-data", 9.5, 1.0),
        "Azure App Service": ("rg-app-prod", 12.0, 1.0),
        "SQL Database": ("rg-data", 21.0, 1.0),
        "Log Analytics": ("rg-platform", 6.0, 1.0),
        "Virtual Network": ("rg-platform", 3.2, 1.0),
        "Azure Kubernetes Service": ("rg-aks-dev", 14.0, 1.0),  # nobody scales dev down on weekends
        "Azure OpenAI": ("rg-ai-sandbox", 0.0, 0.6),
        "Key Vault": ("rg-platform", 0.4, 1.0),
        "Bandwidth": ("rg-app-prod", 2.1, 0.8),
    }
    records: list[CostRecord] = []
    d = date(year, 1, 1)
    while d <= end:
        doy = d.timetuple().tm_yday
        for svc, (rg, base, wk) in services.items():
            cost = base
            if svc == "Azure OpenAI":  # an experiment that turned into a feature
                cost = 0.0 if doy < 95 else 0.8 * math.exp((doy - 95) / 70)
            if d.weekday() >= 5:
                cost *= wk
            cost *= 1 + rng.uniform(-0.12, 0.12)
            if svc == "Log Analytics" and date(year, 9, 18) <= d <= date(year, 9, 20):
                cost *= 45  # debug logging left on in prod
            if svc == "Virtual Machines" and date(year, 6, 1) <= d <= date(year, 6, 30):
                cost *= 1.35  # load test month
            if cost > 0.005:
                records.append(CostRecord(d, svc, rg, round(cost, 2)))
        d += timedelta(days=1)

    savings = [
        Saving("Right-size or shut down underutilized virtual machines", 4210.0, "vm-dev-build-01"),
        Saving("Buy reserved instances to save over pay-as-you-go", 3380.0, "Virtual Machines"),
        Saving("Delete unattached managed disks", 612.0, "disk-old-sql-backup"),
    ]
    return Dataset(records=records, currency="USD", scope_name="Contoso Production", savings=savings,
                   resource_count=187)
