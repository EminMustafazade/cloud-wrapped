# Cloud Wrapped

[![CI](https://github.com/EminMustafazade/cloud-wrapped/actions/workflows/ci.yml/badge.svg)](https://github.com/EminMustafazade/cloud-wrapped/actions/workflows/ci.yml)

Spotify Wrapped, but for your Azure bill.

Point it at a subscription and it builds a year-in-review story: what you spent, your top services, your biggest month, the day your bill spiked (and what caused it), how much of your spend landed on weekends, which service grew fastest, your "cloud personality", a roast or a hype-up depending on how the year went, and how much Azure Advisor thinks you're leaving on the table. It also makes a 1080x1350 card sized for LinkedIn and Instagram.

![Cloud Wrapped card](docs/card-demo.png)

![How it works](docs/architecture.png)

**[Click through a live demo](https://eminmustafazade.github.io/cloud-wrapped/demo/)** (made-up data, nothing to install)

## Try it

```bash
pip install -e .            # or just run: python -m cloud_wrapped ...

cloud-wrapped --demo        # made-up data, no Azure needed
open wrapped-out/wrapped.html
```

On your own subscription:

```bash
az login
cloud-wrapped --azure --subscription "My Subscription" --redact
```

Or from a Cost Management export:

```bash
cloud-wrapped --csv ./costs.csv --name "Team Platform"
```

Output goes to `wrapped-out/`:

| File | What it is |
|---|---|
| `wrapped.html` | The story. Click or use the arrow keys. One self-contained file. |
| `card.svg` | The shareable card |
| `card.png` | Same card as PNG, if `cairosvg` or `rsvg-convert` is installed |

## Where the numbers come from

- **Costs:** the [Cost Management Query API](https://learn.microsoft.com/rest/api/cost-management/query/usage), called through `az rest` with your existing login. It asks for actual daily cost from January 1 to today, grouped by service and resource group, and follows `nextLink` pages. The API rate-limits hard, so 429s are retried with backoff.
- **Savings:** `az advisor recommendation list --category Cost`, summed by annual savings.
- **Resource count:** `az resource list`.

You need Cost Management Reader (or Reader) on the subscription. Nothing is written anywhere and nothing leaves your machine, unless you turn on the AI roast (below), which sends the summary numbers to your model.

## What it calculates

| Slide | How |
|---|---|
| Total and daily average | Sum of actual cost over the period |
| Top services | Grouped by `ServiceName` |
| Biggest month | Sum by calendar month |
| Biggest spike | The most expensive day, compared to the median day. Shown only if it's at least 1.5x a normal day. The cause is the service with the highest cost that day. |
| Weekends | Share of spend on Saturday and Sunday. Dev clusters that never scale down show up here. |
| Fastest grower | Daily average of each service in the first vs last quarter of the period |
| Cloud personality | Rules, not vibes: AI Pioneer, Night Owl, Watcher, Collector, Data Hoarder, Explorer, Heavy Lifter or Minimalist, with the reason shown |
| Roast or hype | Counts waste signals: a spike over 3x, full-price weekends, Advisor savings over 10% of spend, a service that grew 3x, one service over 60% of the bill. Two or more and you get roasted, otherwise you get hyped up. Force it with `--mode roast` or `--mode hype`. Always PG. |
| Left on the table | Azure Advisor's annual savings estimate |

## Optional: AI writer

Uses the same settings as [ai-terraform-pr-reviewer](https://github.com/EminMustafazade/ai-terraform-pr-reviewer):

```bash
export AI_ENDPOINT=https://<name>.openai.azure.com/
export AI_API_KEY=...
export AI_MODEL=gpt-5-mini        # your deployment name
cloud-wrapped --azure
```

The model only gets the summary facts (totals, top service, spike date and so on), never resource names, and is told not to invent numbers. It is also told to keep it PG. If the call fails or returns something unusable, the template lines are used. `--no-ai` turns it off.

## Sharing safely

- `--redact` replaces resource group names with short hashes before anything is rendered.
- `--name "Something Generic"` replaces the subscription name on the card.
- Subscription IDs are never rendered.

## Tests

```bash
pip install pytest && pytest -q
```

They cover parsing real Cost Management and Advisor response shapes, paging and 429 retries (against a fake `az`), CSV exports, every stat, every personality rule, the AI call and its fallback, HTML escaping, and an end-to-end run.
