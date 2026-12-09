"""Renders the story page (HTML) and the shareable card (SVG, 1080x1350 for LinkedIn/Instagram)."""
from __future__ import annotations

from html import escape

from .personality import Personality
from .stats import Wrapped, money

PALETTE = ["#ff4d8d", "#ffb547", "#4dd4ff", "#8b7bff", "#3ee0a1"]


def _esc(s) -> str:
    return escape(str(s), quote=True)


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _times(ratio: float) -> str:
    return f"{ratio:.1f}x" if ratio < 10 else f"{ratio:.0f}x"


def _wrap(text: str, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    if len(lines) > 2:  # keep the card tidy: two lines max
        lines = [lines[0], _clip(" ".join(lines[1:]), width)]
    if len(lines) == 2 and len(lines[1].split()) < 3:
        # Don't leave one lonely word on line two: split the text roughly in half instead.
        words = text.split()
        best = min(range(1, len(words)),
                   key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
        lines = [" ".join(words[:best]), " ".join(words[best:])]
    return lines


# --------------------------------------------------------------------------- #
# Card
# --------------------------------------------------------------------------- #
def signature_svg(x: float, y: float, scale: float = 1.0, color: str = "#ffffff") -> str:
    """'E.M' with a small smiley, drawn with shapes so it looks the same everywhere."""
    s = scale
    return f'''<g transform="translate({x} {y}) scale({s})" fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round">
    <text x="0" y="0" font-family="Georgia, 'Times New Roman', serif" font-style="italic" font-weight="700" font-size="34" fill="{color}" stroke="none">E.M</text>
    <circle cx="84" cy="-11" r="14" stroke-width="2.6"/>
    <circle cx="79" cy="-15" r="1.8" fill="{color}" stroke="none"/>
    <circle cx="89" cy="-15" r="1.8" fill="{color}" stroke="none"/>
    <path d="M77 -8 Q84 -1 91 -8" stroke-width="2.4"/>
  </g>'''


def card_svg(w: Wrapped, p: Personality, roast_lines: list[str], signature: bool = True) -> str:
    year = w.end.year
    bars = []
    top = w.top_services[:5]
    max_cost = top[0][1] if top else 1
    for i, (svc, cost) in enumerate(top):
        y = 680 + i * 60
        width = max(24, 340 * cost / max_cost)
        bars.append(
            f'<text x="80" y="{y + 30}" class="label">{i + 1}. {_esc(_clip(svc, 24))}</text>'
            f'<rect x="520" y="{y + 6}" width="{width:.0f}" height="34" rx="17" fill="{PALETTE[i % len(PALETTE)]}"/>'
            f'<text x="{520 + width + 14:.0f}" y="{y + 32}" class="small">{_esc(money(cost, w.currency))}</text>'
        )
    spike = ""
    if w.spike:
        spike = (f'<text x="80" y="1036" class="k">BIGGEST SPIKE</text>'
                 f'<text x="80" y="1080" class="v">{w.spike.day:%b %d}</text>'
                 f'<text x="80" y="1114" class="small">{_times(w.spike.times_normal)} a normal day · '
                 f'{_esc(_clip(w.spike.top_service, 22))}</text>')
    savings = ""
    if w.savings_total:
        savings = (f'<text x="580" y="1036" class="k">LEFT ON THE TABLE</text>'
                   f'<text x="580" y="1080" class="v">{_esc(money(w.savings_total, w.currency))}/yr</text>'
                   f'<text x="580" y="1114" class="small">per Azure Advisor</text>')
    else:
        savings = (f'<text x="580" y="1036" class="k">WEEKEND SPEND</text>'
                   f'<text x="580" y="1080" class="v">{w.weekend_share:.0%}</text>'
                   f'<text x="580" y="1114" class="small">of the whole year</text>')
    quote = _wrap(roast_lines[0], 64)[:2] if roast_lines else []
    if quote:
        quote[0] = "\u201c" + quote[0]
        quote[-1] = quote[-1] + "\u201d"
    quote_svg = "".join(f'<text x="80" y="{1176 + k * 38}" class="quote">{_esc(q)}</text>' for k, q in enumerate(quote))
    sig = signature_svg(890, 1300, 1.0) if signature else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1350" viewBox="0 0 1080 1350">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1b0b3a"/><stop offset="0.55" stop-color="#3a0f5c"/><stop offset="1" stop-color="#0b3a7a"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.85" cy="0.1" r="0.6">
      <stop offset="0" stop-color="#ff4d8d" stop-opacity="0.55"/><stop offset="1" stop-color="#ff4d8d" stop-opacity="0"/>
    </radialGradient>
    <style>
      text {{ font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill: #fff; }}
      .k {{ font-size: 22px; letter-spacing: 3px; font-weight: 700; fill: #ffb547; }}
      .v {{ font-size: 40px; font-weight: 800; }}
      .label {{ font-size: 28px; font-weight: 600; }}
      .small {{ font-size: 24px; fill: #d9d2f5; }}
      .quote {{ font-size: 27px; font-style: italic; fill: #f2ecff; }}
    </style>
  </defs>
  <rect width="1080" height="1350" fill="url(#bg)"/>
  <rect width="1080" height="1350" fill="url(#glow)"/>
  <circle cx="960" cy="1210" r="260" fill="#4dd4ff" opacity="0.08"/>

  <text x="80" y="120" class="k">CLOUD WRAPPED {year}</text>
  <text x="80" y="178" class="small">{_esc(_clip(w.scope_name, 46))}</text>

  <text x="80" y="300" class="small">This year in Azure you spent</text>
  <text x="80" y="410" font-size="128" font-weight="900">{_esc(money(w.total, w.currency))}</text>

  <text x="80" y="500" class="k">YOUR CLOUD PERSONALITY</text>
  <text x="80" y="562" font-size="54" font-weight="800" fill="#4dd4ff">{_esc(p.name)}</text>
  <text x="80" y="604" class="small">{_esc(_clip("because " + p.why, 70))}</text>

  <text x="80" y="668" class="k">TOP SERVICES</text>
  {''.join(bars)}

  {spike}
  {savings}

  {quote_svg}

  <text x="80" y="1300" class="small">{w.service_count} services · {w.days} days · {_esc(money(w.daily_avg, w.currency))}/day</text>
  {sig}
</svg>'''


# --------------------------------------------------------------------------- #
# Story page
# --------------------------------------------------------------------------- #
def _month_chart(w: Wrapped) -> str:
    mx = max(c for _, c in w.monthly) or 1
    n = len(w.monthly)
    bw = 600 / max(n, 1)
    parts = []
    for i, (m, c) in enumerate(w.monthly):
        h = 260 * c / mx
        color = "#ff4d8d" if m == w.busiest_month[0] else "#8b7bff"
        x = i * bw
        parts.append(f'<rect x="{x + 6:.1f}" y="{280 - h:.1f}" width="{bw - 12:.1f}" height="{h:.1f}" rx="6" fill="{color}"/>'
                     f'<text x="{x + bw / 2:.1f}" y="306" text-anchor="middle" font-size="16" fill="#cfc6f0">{m[:3]}</text>')
    return f'<svg viewBox="0 0 600 320" class="chart" role="img" aria-label="Monthly spend">{"".join(parts)}</svg>'


def story_html(w: Wrapped, p: Personality, roast_lines: list[str], tip: str, ai_used: bool, card: str,
               mode: str = "roast") -> str:
    year = w.end.year
    top_svc, top_cost = w.top_services[0]
    slides = []

    slides.append(f'<h1>Cloud Wrapped<br>{year}</h1><p class="sub">{_esc(w.scope_name)}</p><p class="hint">Tap or press → to start</p>')
    slides.append(f'<p class="pre">This year you spent</p><div class="big">{_esc(money(w.total, w.currency))}</div>'
                  f'<p class="sub">across {w.service_count} services, about {_esc(money(w.daily_avg, w.currency))} a day.</p>')
    slides.append(f'<p class="pre">Your number one was</p><div class="mid">{_esc(top_svc)}</div>'
                  f'<p class="sub">{_esc(money(top_cost, w.currency))}, or {top_cost / w.total:.0%} of everything.</p>')
    rows = "".join(f'<li><span>{i + 1}. {_esc(s)}</span><b>{_esc(money(c, w.currency))}</b></li>'
                   for i, (s, c) in enumerate(w.top_services))
    slides.append(f'<p class="pre">Your top 5</p><ol class="list">{rows}</ol>')
    slides.append(f'<p class="pre">Your biggest month was</p><div class="mid">{_esc(w.busiest_month[0])}</div>'
                  f'<p class="sub">{_esc(money(w.busiest_month[1], w.currency))}</p>{_month_chart(w)}')
    if w.spike:
        slides.append(f'<p class="pre">Remember {w.spike.day:%B %d}?</p><div class="big">{_times(w.spike.times_normal)}</div>'
                      f'<p class="sub">a normal day. {_esc(money(w.spike.cost, w.currency))} in one day, '
                      f'{_esc(money(w.spike.top_service_cost, w.currency))} of it on {_esc(w.spike.top_service)}.</p>')
    slides.append(f'<p class="pre">Weekends were</p><div class="big">{w.weekend_share:.0%}</div>'
                  f'<p class="sub">of your spend. ' + ("Your cloud does not take Saturdays off." if w.weekend_share > 0.27
                                                     else "Nice, things actually slow down on weekends.") + '</p>')
    if w.fastest_grower:
        svc, e, l = w.fastest_grower
        slides.append(f'<p class="pre">Fastest growing</p><div class="mid">{_esc(svc)}</div>'
                      f'<p class="sub">from {_esc(money(e, w.currency))} a day to {_esc(money(l, w.currency))} a day.</p>')
    slides.append(f'<p class="pre">Your cloud personality</p><div class="mid accent">{_esc(p.name)}</div>'
                  f'<p class="sub">{_esc(p.tagline)}</p><p class="why">Because {_esc(p.why)}.</p>')
    roast = "".join(f"<li>{_esc(l)}</li>" for l in roast_lines)
    heading = "The roast" if mode == "roast" else "Honestly? You crushed it"
    slides.append(f'<p class="pre">{heading}{" (written by AI)" if ai_used else ""}</p><ul class="roast">{roast}</ul>')
    if w.savings_total:
        items = "".join(f'<li><span>{_esc(s.title)}</span><b>{_esc(money(s.annual_savings, w.currency))}/yr</b></li>'
                        for s in w.savings)
        slides.append(f'<p class="pre">Left on the table</p><div class="big">{_esc(money(w.savings_total, w.currency))}</div>'
                      f'<p class="sub">a year, according to Azure Advisor</p><ol class="list">{items}</ol>')
    slides.append(f'<p class="pre">One thing to do in {year + 1}</p><div class="tip">{_esc(tip)}</div>')
    slides.append(f'<div class="cardwrap">{card}</div><p class="hint">Right-click the card to save it, or use card.png from the output folder.</p>')

    sections = "\n".join(f'<section class="slide s{i % 5}">{s}</section>' for i, s in enumerate(slides))
    bars = "".join("<i></i>" for _ in slides)
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cloud Wrapped {year}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ height: 100%; background: #12052a; color: #fff;
    font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; overflow: hidden; }}
  .bars {{ position: fixed; top: 14px; left: 14px; right: 14px; display: flex; gap: 6px; z-index: 5; }}
  .bars i {{ flex: 1; height: 4px; border-radius: 2px; background: rgba(255,255,255,.25); }}
  .bars i.on {{ background: #fff; }}
  .slide {{ position: absolute; inset: 0; display: none; flex-direction: column; justify-content: center;
    padding: 8vh 8vw; animation: in .5s ease both; }}
  .slide.active {{ display: flex; }}
  @keyframes in {{ from {{ opacity: 0; transform: translateY(24px); }} to {{ opacity: 1; transform: none; }} }}
  .s0 {{ background: radial-gradient(circle at 80% 10%, #ff4d8d55, transparent 50%), linear-gradient(135deg, #1b0b3a, #3a0f5c); }}
  .s1 {{ background: radial-gradient(circle at 10% 90%, #4dd4ff44, transparent 50%), linear-gradient(135deg, #0b1f4a, #0b3a7a); }}
  .s2 {{ background: radial-gradient(circle at 90% 80%, #ffb54744, transparent 50%), linear-gradient(135deg, #3a0f2c, #5c0f3a); }}
  .s3 {{ background: radial-gradient(circle at 20% 20%, #3ee0a144, transparent 50%), linear-gradient(135deg, #062a2a, #0b4a4a); }}
  .s4 {{ background: radial-gradient(circle at 70% 30%, #8b7bff55, transparent 50%), linear-gradient(135deg, #1b0b3a, #22106a); }}
  h1 {{ font-size: clamp(48px, 10vw, 120px); line-height: 1; font-weight: 900; }}
  .pre {{ font-size: clamp(20px, 3vw, 32px); color: #ffb547; font-weight: 700; margin-bottom: 2vh; }}
  .big {{ font-size: clamp(72px, 16vw, 200px); font-weight: 900; line-height: 1; }}
  .mid {{ font-size: clamp(40px, 8vw, 96px); font-weight: 900; line-height: 1.05; }}
  .accent {{ color: #4dd4ff; }}
  .sub {{ font-size: clamp(18px, 2.6vw, 30px); margin-top: 2.5vh; color: #e7e0ff; max-width: 900px; }}
  .why {{ margin-top: 2vh; color: #bdb3e6; font-size: clamp(16px, 2vw, 22px); }}
  .hint {{ margin-top: 4vh; color: #bdb3e6; }}
  .list {{ list-style: none; max-width: 760px; }}
  .list li {{ display: flex; justify-content: space-between; gap: 24px; font-size: clamp(18px, 2.6vw, 30px);
    padding: 1.4vh 0; border-bottom: 1px solid rgba(255,255,255,.15); }}
  .roast {{ list-style: none; max-width: 900px; }}
  .roast li {{ font-size: clamp(20px, 3vw, 36px); font-weight: 700; margin: 2vh 0; line-height: 1.25; }}
  .tip {{ font-size: clamp(26px, 4vw, 52px); font-weight: 800; max-width: 900px; line-height: 1.2; }}
  .chart {{ width: min(600px, 84vw); margin-top: 4vh; }}
  .cardwrap svg {{ height: 78vh; width: auto; max-width: 84vw; border-radius: 18px; box-shadow: 0 20px 60px #0008; }}
  .nav {{ position: fixed; inset: 0; display: flex; z-index: 4; }}
  .nav div {{ flex: 1; cursor: pointer; }}
</style>
</head>
<body>
<div class="bars">{bars}</div>
{sections}
<div class="nav"><div id="prev"></div><div id="next"></div></div>
<script>
  const slides = [...document.querySelectorAll('.slide')];
  const bars = [...document.querySelectorAll('.bars i')];
  let i = 0;
  function show(n) {{
    i = Math.max(0, Math.min(slides.length - 1, n));
    slides.forEach((s, k) => s.classList.toggle('active', k === i));
    bars.forEach((b, k) => b.classList.toggle('on', k <= i));
    // The last slide holds the card: let clicks reach it so it can be saved.
    document.querySelector('.nav').style.pointerEvents = i === slides.length - 1 ? 'none' : 'auto';
  }}
  document.getElementById('next').onclick = () => show(i + 1);
  document.getElementById('prev').onclick = () => show(i - 1);
  document.addEventListener('keydown', e => {{
    if (['ArrowRight', ' ', 'Enter'].includes(e.key)) show(i + 1);
    if (e.key === 'ArrowLeft') show(i - 1);
  }});
  show(0);
</script>
</body>
</html>'''
