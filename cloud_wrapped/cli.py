"""cloud-wrapped: a Spotify-Wrapped-style year in review for your Azure bill."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from . import narrate, personality, render, sources, stats


def build(ds, out: Path, use_ai: bool = True, redact_names: bool = False, signature: bool = True,
          mode: str = "auto") -> dict:
    w = stats.compute(ds, redact_names=redact_names)
    p = personality.decide(w)
    lines, tip, ai_used, mode = narrate.roast(w, p, use_ai=use_ai, mode=mode)
    card = render.card_svg(w, p, lines, signature=signature)
    out.mkdir(parents=True, exist_ok=True)
    (out / "card.svg").write_text(card, encoding="utf-8")
    (out / "wrapped.html").write_text(render.story_html(w, p, lines, tip, ai_used, card, mode=mode), encoding="utf-8")
    png = _to_png(out / "card.svg", out / "card.png")
    return {"wrapped": w, "personality": p, "roast": lines, "tip": tip, "ai_used": ai_used, "mode": mode, "png": png}


def _to_png(svg: Path, png: Path) -> bool:
    """Best effort: cairosvg if installed, else rsvg-convert. The SVG is always there."""
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=str(svg), write_to=str(png))
        return True
    except Exception:  # noqa: BLE001 - optional dependency
        pass
    if shutil.which("rsvg-convert"):
        return subprocess.run(["rsvg-convert", str(svg), "-o", str(png)]).returncode == 0
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cloud-wrapped", description=__doc__)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--azure", action="store_true", help="read your subscription with your current az login")
    src.add_argument("--csv", metavar="FILE", help="a Cost Management export CSV")
    src.add_argument("--demo", action="store_true", help="use a made-up year of data")
    ap.add_argument("--subscription", help="subscription name or ID (default: az account show)")
    ap.add_argument("--year", type=int, help="calendar year (default: this year, up to today)")
    ap.add_argument("--name", help="what to call the subscription on the card")
    ap.add_argument("--out", default="wrapped-out", help="output folder (default: wrapped-out)")
    ap.add_argument("--no-ai", action="store_true", help="skip the AI writer even if AI_API_KEY is set")
    ap.add_argument("--mode", choices=["auto", "roast", "hype"], default="auto",
                    help="auto (default) roasts a wasteful year and hypes up a tidy one")
    ap.add_argument("--redact", action="store_true", help="hash resource group names before anything is rendered")
    ap.add_argument("--no-signature", action="store_true", help="leave the E.M signature off the card")
    args = ap.parse_args(argv)

    try:
        if args.azure:
            print("Reading costs from Azure (this can take a minute)...", file=sys.stderr)
            ds = sources.from_azure(args.subscription, args.year)
        elif args.csv:
            ds = sources.from_csv(args.csv)
        else:
            ds = sources.demo(args.year or 2026)
    except (sources.AzureError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if args.name:
        ds.scope_name = args.name

    try:
        result = build(ds, Path(args.out), use_ai=not args.no_ai, redact_names=args.redact,
                       signature=not args.no_signature, mode=args.mode)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    w, p = result["wrapped"], result["personality"]
    print(f"\n  {w.scope_name}: {stats.money(w.total, w.currency)} from {w.start} to {w.end}")
    print(f"  Personality: {p.name}")
    print(f"  Verdict: {'roast' if result['mode'] == 'roast' else 'hype'}")
    for line in result["roast"]:
        print(f"  - {line}")
    print(f"\n  Story:  {Path(args.out) / 'wrapped.html'}")
    print(f"  Card:   {Path(args.out) / ('card.png' if result['png'] else 'card.svg')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
