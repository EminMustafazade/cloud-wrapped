"""The roast. Template lines always work; an LLM makes them funnier if you configure one.

Set AI_API_KEY (and AI_ENDPOINT for Azure OpenAI) to turn it on, same variables as
ai-terraform-pr-reviewer:
  AI_PROVIDER=azure|openai  AI_ENDPOINT=https://<name>.openai.azure.com/  AI_MODEL=gpt-5-mini
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from .personality import Personality
from .stats import Wrapped, money


def facts(w: Wrapped, p: Personality) -> dict:
    f = {
        "total_spend": money(w.total, w.currency),
        "period": f"{w.start:%b %d} to {w.end:%b %d, %Y}",
        "daily_average": money(w.daily_avg, w.currency),
        "top_service": w.top_services[0][0],
        "top_service_share": f"{w.top_services[0][1] / w.total:.0%}",
        "busiest_month": w.busiest_month[0],
        "services_used": w.service_count,
        "weekend_share_of_spend": f"{w.weekend_share:.0%}",
        "personality": p.name,
    }
    if w.spike:
        f["biggest_spike"] = {
            "date": f"{w.spike.day:%B %d}", "cost": money(w.spike.cost, w.currency),
            "times_normal_day": f"{w.spike.times_normal:.1f}x", "caused_by": w.spike.top_service,
        }
    if w.fastest_grower:
        svc, early, late = w.fastest_grower
        f["fastest_growing_service"] = {"service": svc, "daily_then": money(early, w.currency),
                                         "daily_now": money(late, w.currency)}
    if w.savings_total:
        f["advisor_savings_per_year"] = money(w.savings_total, w.currency)
    return f


def template_roast(w: Wrapped, p: Personality) -> list[str]:
    lines = []
    top, cost = w.top_services[0]
    lines.append(f"{top} ate {cost / w.total:.0%} of your budget. It's not a service anymore, it's a lifestyle.")
    if w.spike:
        lines.append(f"On {w.spike.day:%B %d} you spent {w.spike.times_normal:.1f}x a normal day, "
                     f"mostly on {w.spike.top_service}. Somebody left something on.")
    if w.weekend_share > 0.27:
        lines.append("Your weekends cost the same as your weekdays. The cloud doesn't take Saturdays off, and neither did your dev cluster.")
    elif w.fastest_grower:
        lines.append(f"{w.fastest_grower[0]} went from {money(w.fastest_grower[1], w.currency)} a day "
                     f"to {money(w.fastest_grower[2], w.currency)}. That escalated.")
    if w.savings_total:
        lines.append(f"Azure Advisor found {money(w.savings_total, w.currency)} a year you could save. "
                     "It's been trying to tell you.")
    return lines[:3]


SYSTEM_PROMPT = """You write the roast slide for a "Cloud Wrapped", a Spotify-Wrapped-style recap of a year of Azure spending.
Write exactly 3 short lines (max 22 words each). Funny, a bit cheeky, never mean, workplace-safe.
Use ONLY the numbers and facts given. Do not invent numbers, services, dates or causes.
Then one practical tip (max 25 words) based on the facts.
Reply as JSON: {"roast": ["line 1", "line 2", "line 3"], "tip": "..."}"""


def ai_roast(w: Wrapped, p: Personality, env=os.environ, opener=urllib.request.urlopen) -> tuple[list[str], str] | None:
    key = env.get("AI_API_KEY")
    if not key:
        return None
    provider = env.get("AI_PROVIDER", "azure")
    endpoint = env.get("AI_ENDPOINT", "")
    model = env.get("AI_MODEL", "gpt-5-mini")
    if provider == "azure":
        if not endpoint:
            return None
        base = endpoint.rstrip("/")
        url = base if "/chat/completions" in base else f"{base}/openai/v1/chat/completions"
        headers = {"api-key": key}
    else:
        base = (endpoint or "https://api.openai.com/v1").rstrip("/")
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        headers = {"Authorization": f"Bearer {key}"}

    body = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(facts(w, p), indent=1)},
        ],
    }
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with opener(req, timeout=90) as r:
            data = json.loads(r.read().decode())
        content = data["choices"][0]["message"]["content"]
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        out = json.loads(content, strict=False)
        roast = [str(x).strip() for x in out.get("roast", []) if str(x).strip()][:3]
        tip = str(out.get("tip", "")).strip()
        return (roast, tip) if len(roast) >= 2 else None
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError):
        return None


def template_tip(w: Wrapped) -> str:
    if w.savings:
        return f"Start with: {w.savings[0].title.rstrip('.')}."
    if w.weekend_share > 0.27:
        return "Put an auto-shutdown schedule on dev and test resources for nights and weekends."
    if w.spike:
        return f"Set an Azure Monitor alert on daily cost so the next {w.spike.top_service} spike pages you, not your invoice."
    return "Turn on a budget alert for next year at 10% above this year's monthly average."


def roast(w: Wrapped, p: Personality, use_ai: bool = True) -> tuple[list[str], str, bool]:
    """Returns (lines, tip, came_from_ai)."""
    if use_ai:
        got = ai_roast(w, p)
        if got:
            return got[0], got[1] or template_tip(w), True
    return template_roast(w, p), template_tip(w), False
