"""Registry van alle checks. `run_all` draait ze in vaste volgorde."""
from __future__ import annotations

import traceback
from typing import Callable, Optional

from ..models import AuditContext, Finding
from .base import Check


def all_checks() -> list[Check]:
    """Instantieer alle checks. Import gebeurt hier zodat een kapotte module
    de rest niet meesleept (de runner rapporteert de fout per module)."""
    checks: list[Check] = []
    from .technical import TechnicalChecks
    from .onpage import OnPageChecks
    from .content import ContentChecks
    from .images import ImageChecks
    from .links import LinkChecks
    from .schema import SchemaChecks
    from .social import SocialChecks
    from .performance import PerformanceChecks
    from .wordpress import WordPressChecks

    checks.extend(
        [
            TechnicalChecks(),
            OnPageChecks(),
            ContentChecks(),
            ImageChecks(),
            LinkChecks(),
            SchemaChecks(),
            SocialChecks(),
            PerformanceChecks(),
            WordPressChecks(),
        ]
    )
    return checks


def run_all(
    ctx: AuditContext,
    on_progress: Optional[Callable[[str], None]] = None,
) -> list[Finding]:
    """Draai alle checks; een crashende check levert een audit-waarschuwing op
    in plaats van de hele run te stoppen."""
    findings: list[Finding] = []
    for check in all_checks():
        if on_progress:
            on_progress(check.name or type(check).__name__)
        try:
            findings.extend(check.run(ctx))
        except Exception:
            from ..models import Priority

            findings.append(
                Finding(
                    code="AUDIT_CHECK_ERROR",
                    priority=Priority.P3,
                    category="techniek",
                    title=f"Check '{check.name or type(check).__name__}' is vastgelopen",
                    description=(
                        "Deze check kon niet worden afgerond; de overige resultaten zijn "
                        "volledig. Technische details:\n" + traceback.format_exc(limit=3)
                    ),
                    recommendation="Meld dit als bug bij wp-seo-audit; de audit zelf is bruikbaar.",
                )
            )
    return findings
