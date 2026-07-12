"""Rapportage: terminal-samenvatting en volledig Markdown-rapport."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from .models import AuditResult, Finding, Priority
from .urlutils import display_url

_PRIO_ORDER = [Priority.P0, Priority.P1, Priority.P2, Priority.P3]
_PRIO_EMOJI = {Priority.P0: "🔴", Priority.P1: "🟠", Priority.P2: "🟡", Priority.P3: "⚪"}


def _pages(n: int) -> str:
    """Nederlandse enkelvoud/meervoud voor pagina-aantallen (1 pagina / 2 pagina's)."""
    return "1 pagina" if n == 1 else f"{n} pagina's"


def _counts(findings: list[Finding]) -> Counter:
    return Counter(f.priority for f in findings)


def _quick_wins(findings: list[Finding]) -> list[Finding]:
    """Hoge impact, lage inspanning — eerst oppakken voor snel resultaat."""
    wins = [f for f in findings if f.impact >= 4 and f.effort <= 2]
    return sorted(wins, key=lambda f: (f.priority.sort_key, -f.impact, f.effort))


# ---------- terminal ----------

def render_terminal(result: AuditResult) -> str:
    findings = result.sorted_findings()
    counts = _counts(findings)
    lines: list[str] = []
    st = result.site_type

    lines.append("")
    lines.append("═" * 68)
    lines.append(f"  SEO-AUDIT  ·  {result.base_url}")
    lines.append("═" * 68)
    lines.append(f"  Sitetype   : {st.site_type.value}" + (f"  (zekerheid {st.confidence:.0%})" if not st.overridden else "  (handmatig opgegeven)"))
    if result.wp.is_wordpress:
        seo = result.wp.seo_plugin_name or "geen SEO-plugin herkend"
        rest = "REST beschikbaar" if result.wp.rest_available else "REST niet bereikbaar"
        lines.append(f"  WordPress  : ja · {seo} · {rest}")
    else:
        lines.append("  WordPress  : niet gedetecteerd (automatische fixes werken alleen op WordPress)")
    stats = result.stats
    lines.append(
        f"  Gecrawld   : {stats.get('pages_crawled', 0)} pagina's"
        f" · {stats.get('html_pages', 0)} HTML · {stats.get('errors', 0)} fouten"
    )
    lines.append("─" * 68)
    total = sum(counts.values())
    lines.append(f"  Bevindingen: {total} totaal")
    for prio in _PRIO_ORDER:
        n = counts.get(prio, 0)
        if n:
            lines.append(f"     {_PRIO_EMOJI[prio]} {prio.value} {prio.label:8s}: {n}")
    lines.append("─" * 68)

    wins = _quick_wins(findings)
    if wins:
        lines.append("  QUICK WINS (veel effect, weinig werk):")
        for f in wins[:6]:
            lines.append(f"     • {f.title}  ({_pages(len(f.urls))})")
        lines.append("─" * 68)

    lines.append("  BELANGRIJKSTE BEVINDINGEN:")
    for f in findings[:12]:
        fixflag = "  [auto-fix]" if f.fixable else ""
        lines.append(f"   {_PRIO_EMOJI[f.priority]} {f.priority.value}  {f.title}{fixflag}")
        lines.append(f"        {_short(f.description, 92)}")
    if len(findings) > 12:
        lines.append(f"   … en nog {len(findings) - 12} bevindingen (zie het volledige rapport).")
    lines.append("═" * 68)
    return "\n".join(lines)


# ---------- markdown ----------

def render_markdown(result: AuditResult) -> str:
    findings = result.sorted_findings()
    counts = _counts(findings)
    st = result.site_type
    out: list[str] = []

    out.append(f"# SEO-audit — {result.base_url}")
    out.append("")
    out.append(f"*Uitgevoerd met wp-seo-audit op {result.finished_at or result.started_at}.*")
    out.append("")

    # Managementsamenvatting
    out.append("## Samenvatting")
    out.append("")
    out.append(f"- **Website:** {result.base_url}")
    out.append(f"- **Sitetype:** {st.site_type.value}" + (" (handmatig opgegeven)" if st.overridden else f" (automatisch bepaald, zekerheid {st.confidence:.0%})"))
    if result.wp.is_wordpress:
        out.append(f"- **WordPress:** ja — {result.wp.seo_plugin_name or 'geen SEO-plugin herkend'}"
                   + (", REST API beschikbaar" if result.wp.rest_available else ", REST API niet bereikbaar"))
    else:
        out.append("- **WordPress:** niet gedetecteerd")
    out.append(f"- **Pagina's gecrawld:** {result.stats.get('pages_crawled', 0)}")
    out.append(f"- **Totaal bevindingen:** {sum(counts.values())}")
    out.append("")
    out.append("| Prioriteit | Aantal |")
    out.append("|---|---|")
    for prio in _PRIO_ORDER:
        out.append(f"| {_PRIO_EMOJI[prio]} {prio.value} — {prio.label} | {counts.get(prio, 0)} |")
    out.append("")
    n_fix = sum(1 for f in findings if f.fixable)
    if n_fix:
        out.append(f"> **{n_fix}** bevinding(en) kunnen na goedkeuring automatisch worden opgelost "
                   f"via de WordPress REST API (`wp-seo-audit fix`).")
        out.append("")

    if st.signals:
        out.append("### Waarom dit sitetype")
        out.append("")
        for s in st.signals[:8]:
            out.append(f"- {s}")
        out.append("")

    # Quick wins
    wins = _quick_wins(findings)
    if wins:
        out.append("## Quick wins")
        out.append("")
        out.append("Grootste effect voor de minste inspanning — begin hier.")
        out.append("")
        for f in wins[:10]:
            out.append(f"- **{f.title}** — {f.recommendation} _(prioriteit {f.priority.value}, "
                       f"{_pages(len(f.urls))})_")
        out.append("")

    # Bevindingen per prioriteit
    out.append("## Bevindingen")
    out.append("")
    by_prio: dict[Priority, list[Finding]] = defaultdict(list)
    for f in findings:
        by_prio[f.priority].append(f)
    for prio in _PRIO_ORDER:
        group = by_prio.get(prio, [])
        if not group:
            continue
        out.append(f"### {_PRIO_EMOJI[prio]} {prio.value} — {prio.label} ({len(group)})")
        out.append("")
        for f in group:
            out.extend(_finding_md(f))
        out.append("")

    # Bijlage
    out.append("## Bijlage: crawl-statistieken")
    out.append("")
    for key, label in [
        ("pages_crawled", "Pagina's gecrawld"),
        ("html_pages", "HTML-pagina's (status 200)"),
        ("errors", "Netwerkfouten"),
        ("redirects", "Pagina's met redirect"),
        ("sitemaps", "Sitemaps gevonden"),
        ("sitemap_urls", "URL's in sitemap(s)"),
        ("avg_response_ms", "Gemiddelde responstijd (ms)"),
    ]:
        if key in result.stats:
            out.append(f"- {label}: {result.stats[key]}")
    statuscodes = result.stats.get("status_codes")
    if statuscodes:
        out.append("- Statuscodes: " + ", ".join(f"{k}×{v}" for k, v in sorted(statuscodes.items())))
    out.append("")
    out.append("---")
    out.append("")
    out.append("*Gegenereerd door [wp-seo-audit](https://github.com/dstouthamer/ai). "
               "Automatische fixes worden pas doorgevoerd na jouw expliciete goedkeuring.*")
    out.append("")
    return "\n".join(out)


def _finding_md(f: Finding) -> list[str]:
    out: list[str] = []
    fixflag = " · 🔧 automatisch te fixen" if f.fixable else ""
    out.append(f"#### {f.title}{fixflag}")
    out.append("")
    out.append(f"*Categorie: {f.category} · impact {f.impact}/5 · inspanning {f.effort}/5 · code `{f.code}`*")
    out.append("")
    out.append(f"{f.description}")
    out.append("")
    out.append(f"**Aanbeveling:** {f.recommendation}")
    out.append("")
    if f.urls:
        out.append(f"**Betreft {_pages(len(f.urls))}:**")
        out.append("")
        for u in f.urls[:10]:
            out.append(f"- {display_url(u, 110)}")
        if len(f.urls) > 10:
            out.append(f"- … en nog {len(f.urls) - 10} andere")
        out.append("")
    return out


def _short(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"
