"""Basis voor alle check-modules."""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import AuditContext, Finding


class Check(ABC):
    """Eén audit-check(groep). Subclasses implementeren run().

    Richtlijnen voor implementaties:
    - Bundel hetzelfde probleem over meerdere pagina's in ÉÉN Finding met alle
      URL's in `urls` (dus niet 40 losse findings voor 40 ontbrekende titles).
    - Gebruik ctx.html_pages voor on-page checks; ctx.pages bevat ook fouten/redirects.
    - Extra HTTP-verkeer alleen via ctx.http (rate-limited) en cache statussen in
      ctx.resource_status via ctx.http.status_of(url, ctx.resource_status).
    - Nooit een exception naar buiten laten lekken die de hele audit stopt;
      de runner vangt ze af, maar vang verwachte fouten zelf netjes af.
    - Alle gebruikersgerichte tekst in het Nederlands.
    """

    name: str = ""          # leesbare naam voor voortgangsweergave, NL
    category: str = ""      # zie models.Finding.category

    @abstractmethod
    def run(self, ctx: AuditContext) -> list[Finding]:
        ...
