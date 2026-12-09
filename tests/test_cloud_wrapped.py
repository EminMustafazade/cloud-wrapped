import json
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud_wrapped import cli, narrate, personality, render, sources, stats  # noqa: E402
from cloud_wrapped.model import CostRecord, Dataset, Saving  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def ds_from(rows, **kw):
    return Dataset(records=[CostRecord(date.fromisoformat(d), s, g, c) for d, s, g, c in rows], **kw)


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #
def test_parse_cost_query_page():
    page = json.loads((FIX / "cost_query_page.json").read_text())
    recs, cur = sources.parse_cost_query(page)
    assert cur == "CAD"
    assert len(recs) == 3  # the zero-cost row is dropped
    assert recs[0].day == date(2026, 3, 1) and recs[0].service == "Virtual Machines"
    assert recs[0].resource_group == "rg-app"  # lower-cased
    assert recs[2].resource_group == "(none)"


def test_parse_advisor_sorts_and_skips_zero():
    items = json.loads((FIX / "advisor.json").read_text())
    out = sources.parse_advisor(items)
    assert [s.annual_savings for s in out] == [1200.0, 300.5]
    assert out[0].title.startswith("Right-size")


def test_from_azure_pages_and_retries_on_429(tmp_path):
    page1 = json.loads((FIX / "cost_query_page.json").read_text())
    page1["properties"]["nextLink"] = "https://management.azure.com/next"
    page2 = {"properties": {"columns": page1["properties"]["columns"], "nextLink": None,
                            "rows": [[5.0, 20260304, "Storage", "rg-data", "CAD"]]}}
    calls, slept = [], []
    state = {"throttled": False}

    def runner(cmd, capture_output, text):
        calls.append(cmd)
        if cmd[1:3] == ["account", "show"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"id": "sub-1", "name": "My Sub"}), stderr="")
        if cmd[1] == "rest":
            if not state["throttled"]:
                state["throttled"] = True
                return SimpleNamespace(returncode=1, stdout="", stderr="(429) Too Many Requests")
            url = cmd[cmd.index("--url") + 1]
            return SimpleNamespace(returncode=0, stdout=json.dumps(page2 if url.endswith("/next") else page1), stderr="")
        if cmd[1] == "advisor":
            return SimpleNamespace(returncode=0, stdout=(FIX / "advisor.json").read_text(), stderr="")
        if cmd[1] == "resource":
            return SimpleNamespace(returncode=0, stdout="42", stderr="")
        raise AssertionError(cmd)

    ds = sources.from_azure(year=2026, runner=runner, sleep=slept.append)
    assert ds.scope_name == "My Sub" and ds.currency == "CAD"
    assert len(ds.records) == 4  # 3 from page 1, 1 from page 2
    assert slept == [10]  # backed off once on 429
    assert ds.resource_count == 42 and len(ds.savings) == 2
    body_arg = [c for c in calls if c[1] == "rest"][0]
    assert any(a.startswith("@") for a in body_arg)


def test_from_azure_surfaces_login_errors():
    def runner(cmd, capture_output, text):
        return SimpleNamespace(returncode=1, stdout="", stderr="Please run 'az login' to setup account.")
    with pytest.raises(sources.AzureError, match="az login"):
        sources.from_azure(runner=runner)


def test_from_csv_cost_management_export():
    ds = sources.from_csv(FIX / "export.csv")
    assert ds.currency == "CAD"
    assert len(ds.records) == 3
    assert {r.service for r in ds.records} == {"Virtual Machines", "Storage"}


def test_from_csv_rejects_unrelated_file(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        sources.from_csv(f)


def test_demo_is_deterministic_and_has_stories():
    a, b = sources.demo(seed=1), sources.demo(seed=1)
    assert [r.cost for r in a.records[:50]] == [r.cost for r in b.records[:50]]
    w = stats.compute(a)
    assert w.spike and w.spike.top_service == "Log Analytics"
    assert w.fastest_grower and w.fastest_grower[0] == "Azure OpenAI"


# --------------------------------------------------------------------------- #
# Stats
# --------------------------------------------------------------------------- #
def week_of(service_costs, start="2026-01-05", days=14):
    rows = []
    d0 = date.fromisoformat(start)
    for i in range(days):
        d = date.fromordinal(d0.toordinal() + i)
        for svc, cost in service_costs.items():
            rows.append((d.isoformat(), svc, "rg-a", cost))
    return rows


def test_compute_totals_and_top_service():
    w = stats.compute(ds_from(week_of({"VMs": 10, "Storage": 2})))
    assert w.total == pytest.approx(14 * 12)
    assert w.top_services[0] == ("VMs", pytest.approx(140))
    assert w.days == 14 and w.daily_avg == pytest.approx(12)
    assert w.spike is None  # flat usage, no spike


def test_compute_finds_spike_and_cause():
    rows = week_of({"VMs": 10})
    rows.append(("2026-01-10", "Log Analytics", "rg-a", 90))
    w = stats.compute(ds_from(rows))
    assert w.spike.day == date(2026, 1, 10)
    assert w.spike.top_service == "Log Analytics"
    assert w.spike.times_normal == pytest.approx(10.0)


def test_weekend_share():
    w = stats.compute(ds_from(week_of({"VMs": 10})))
    assert w.weekend_share == pytest.approx(4 / 14)
    assert w.weekend_premium == pytest.approx(0)


def test_redact_hashes_group_names():
    w = stats.compute(ds_from([("2026-01-01", "VMs", "rg-secret-client", 5)]), redact_names=True)
    assert w.top_groups[0][0].startswith("rg-") and "secret" not in w.top_groups[0][0]


def test_empty_dataset_errors():
    with pytest.raises(ValueError):
        stats.compute(Dataset(records=[]))


@pytest.mark.parametrize("amount,cur,expected", [
    (950, "USD", "$950"), (0.2, "USD", "$0.20"), (5.4, "CAD", "$5.40"), (12_345, "USD", "$12.3K"), (250_000, "EUR", "€250K"), (500, "JPY", "500 JPY"),
])
def test_money(amount, cur, expected):
    assert stats.money(amount, cur) == expected


# --------------------------------------------------------------------------- #
# Personality
# --------------------------------------------------------------------------- #
def test_ai_pioneer():
    w = stats.compute(ds_from(week_of({"Azure OpenAI": 5, "VMs": 10})))
    assert personality.decide(w).name == "The AI Pioneer"


def test_watcher():
    w = stats.compute(ds_from(week_of({"Log Analytics": 5, "VMs": 10}, start="2026-01-06", days=10)))
    # 10 days from a Tuesday has 2 weekend days, so weekend share stays low
    assert personality.decide(w).name == "The Watcher"


def test_night_owl_when_weekends_cost_the_same():
    w = stats.compute(ds_from(week_of({"VMs": 10, "Storage": 5}, days=7)))
    # 2 of 7 days are weekend = 29%, with no weekend discount
    assert personality.decide(w).name == "The Night Owl"


def test_minimalist_fallback():
    rows = []
    for i in range(10):
        d = date.fromordinal(date(2026, 1, 5).toordinal() + i)
        if d.weekday() < 5:
            rows += [(d.isoformat(), svc, "rg", 2) for svc in ("VMs", "SQL Database", "Storage", "Bandwidth")]
    w = stats.compute(ds_from(rows))
    assert personality.decide(w).name == "The Minimalist"


# --------------------------------------------------------------------------- #
# Narration
# --------------------------------------------------------------------------- #
def test_template_roast_mentions_real_numbers():
    rows = week_of({"VMs": 10})
    rows.append(("2026-01-10", "Log Analytics", "rg-a", 90))
    ds = ds_from(rows, savings=[Saving("Delete idle disks", 500.0)])
    w = stats.compute(ds)
    lines = narrate.template_roast(w, personality.decide(w))
    assert len(lines) == 3
    assert "January 10" in lines[1] and "10.0x" in lines[1]


def test_ai_roast_off_without_key():
    w = stats.compute(ds_from(week_of({"VMs": 10})))
    assert narrate.ai_roast(w, personality.decide(w), env={}) is None


class _Resp:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def test_ai_roast_uses_azure_endpoint_and_parses_json():
    w = stats.compute(ds_from(week_of({"VMs": 10})))
    seen = {}

    def opener(req, timeout):
        seen["url"] = req.full_url
        seen["key"] = req.get_header("Api-key")
        seen["body"] = json.loads(req.data)
        seen["facts"] = json.loads(seen["body"]["messages"][1]["content"])
        reply = {"roast": ["one", "two", "three"], "tip": "do a thing"}
        return _Resp(json.dumps({"choices": [{"message": {"content": json.dumps(reply)}}]}).encode())

    env = {"AI_API_KEY": "k", "AI_ENDPOINT": "https://x.openai.azure.com/"}
    out = narrate.ai_roast(w, personality.decide(w), env=env, opener=opener)
    assert out == (["one", "two", "three"], "do a thing")
    assert seen["url"] == "https://x.openai.azure.com/openai/v1/chat/completions" and seen["key"] == "k"
    assert seen["facts"]["top_service"] == "VMs"
    assert seen["body"]["max_completion_tokens"] == 2000 and seen["body"]["reasoning_effort"] == "low"


def test_ai_roast_falls_back_on_garbage():
    w = stats.compute(ds_from(week_of({"VMs": 10})))
    env = {"AI_API_KEY": "k", "AI_ENDPOINT": "https://x.openai.azure.com/"}
    out = narrate.ai_roast(w, personality.decide(w), env=env, opener=lambda r, timeout: _Resp(b"OK"))
    assert out is None


# --------------------------------------------------------------------------- #
# Rendering + CLI
# --------------------------------------------------------------------------- #
def test_card_is_valid_svg_and_escapes_names():
    w = stats.compute(ds_from(week_of({'Storage <script>&"': 10})))
    p = personality.decide(w)
    svg = render.card_svg(w, p, ["a & b < c"])
    ET.fromstring(svg)  # raises if not well-formed
    assert "<script>" not in svg
    assert "E.M" in svg


def test_card_without_signature():
    w = stats.compute(ds_from(week_of({"VMs": 10})))
    assert "E.M" not in render.card_svg(w, personality.decide(w), ["x"], signature=False)


def test_wrap_keeps_two_lines():
    lines = render._wrap("word " * 60, 20)
    assert len(lines) == 2 and lines[1].endswith("…")


def test_cli_demo_end_to_end(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    rc = cli.main(["--demo", "--out", str(tmp_path), "--name", "Test Sub"])
    assert rc == 0
    html = (tmp_path / "wrapped.html").read_text()
    assert "Cloud Wrapped 2026" in html and "Test Sub" in html
    ET.fromstring((tmp_path / "card.svg").read_text())
    assert "Personality:" in capsys.readouterr().out


def test_cli_reports_bad_csv(tmp_path, capsys):
    f = tmp_path / "bad.csv"
    f.write_text("nothing,useful\n1,2\n")
    assert cli.main(["--csv", str(f), "--out", str(tmp_path / "o")]) == 1
    assert "error:" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# Roast or hype
# --------------------------------------------------------------------------- #
def test_tidy_year_gets_hyped():
    w = stats.compute(ds_from(week_of({"VMs": 10, "Storage": 6, "SQL Database": 5}, start="2026-01-06", days=10)))
    assert narrate.waste_signals(w) == []
    lines, tip, ai, mode = narrate.roast(w, personality.decide(w), use_ai=False)
    assert mode == "hype" and len(lines) == 3 and not ai
    assert "sleeps better" in lines[0]


def test_wasteful_year_gets_roasted():
    rows = week_of({"VMs": 10})  # 14 days incl. 2 full weekends at full price
    rows.append(("2026-01-10", "Log Analytics", "rg-a", 90))
    w = stats.compute(ds_from(rows))
    assert len(narrate.waste_signals(w)) >= 2
    assert narrate.roast(w, personality.decide(w), use_ai=False)[3] == "roast"


def test_demo_year_is_a_roast():
    w = stats.compute(sources.demo())
    assert narrate.decide_mode(w) == "roast"


def test_mode_can_be_forced():
    w = stats.compute(sources.demo())
    lines, _, _, mode = narrate.roast(w, personality.decide(w), use_ai=False, mode="hype")
    assert mode == "hype" and lines == narrate.template_hype(w, personality.decide(w))


def test_ai_gets_mode_and_pg_rules():
    w = stats.compute(ds_from(week_of({"VMs": 10})))
    seen = {}

    def opener(req, timeout):
        body = json.loads(req.data)
        seen["system"] = body["messages"][0]["content"]
        seen["facts"] = json.loads(body["messages"][1]["content"])
        reply = {"lines": ["a", "b", "c"], "tip": "t"}
        return _Resp(json.dumps({"choices": [{"message": {"content": json.dumps(reply)}}]}).encode())

    env = {"AI_API_KEY": "k", "AI_ENDPOINT": "https://x.openai.azure.com/"}
    assert narrate.ai_roast(w, personality.decide(w), env=env, opener=opener, mode="hype") == (["a", "b", "c"], "t")
    assert seen["facts"]["mode"] == "hype"
    assert "PG" in seen["system"] and "no swearing" in seen["system"]


def test_story_heading_follows_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    assert cli.main(["--demo", "--out", str(tmp_path), "--mode", "hype"]) == 0
    assert "You crushed it" in (tmp_path / "wrapped.html").read_text()


def test_ai_lines_lose_their_dashes():
    assert narrate._clean("Steady all year \u2014 impressive") == "Steady all year, impressive"
    assert "\u2014" not in narrate._clean("a\u2014b")


def test_prompt_bans_dashes_and_summaries():
    assert "em dashes" in narrate.SYSTEM_PROMPT and "12 words or fewer" in narrate.SYSTEM_PROMPT


def test_template_lines_are_short():
    for ds in (sources.demo(), ds_from(week_of({"VMs": 10, "Storage": 6, "SQL Database": 5}, start="2026-01-06", days=10))):
        w = stats.compute(ds)
        p = personality.decide(w)
        for line in narrate.template_roast(w, p) + narrate.template_hype(w, p):
            assert len(line.split()) <= 14, line


def test_semicolons_become_periods():
    assert narrate._clean("Steady; impressive") == "Steady. impressive"


def test_wrap_avoids_a_lonely_last_word():
    lines = render._wrap("Virtual Machines carried the year like gym bros, 55% of the load.", 64)
    assert len(lines) == 2 and len(lines[1].split()) >= 3
