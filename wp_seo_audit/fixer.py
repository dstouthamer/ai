"""Voert goedgekeurde fixes uit tegen een live WordPress-site.

Veiligheidsprincipes:
- Niets wordt geschreven zonder expliciete bevestiging (interactief per fix, of
  vooraf met --yes-all). --dry-run schrijft nooit.
- Vóór elke schrijfactie wordt de ACTUELE waarde opgehaald. Wijkt die af van wat
  in het plan stond (`current`), dan wordt gewaarschuwd: de site is sinds de
  audit veranderd, en de gebruiker beslist.
- Elke succesvolle schrijfactie wordt geverifieerd (opnieuw ophalen) en gelogd
  naar een rollback-bestand, zodat `wp-seo-audit rollback` alles kan terugdraaien.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from .models import Finding, FixType
from .wp_client import WPClient, WPError, WPObject

# Antwoorden op de interactieve prompt.
YES, NO, ALL, EDIT, SKIP_REST, QUIT = "j", "n", "a", "b", "s", "q"


@dataclass
class PlannedFix:
    """Eén concrete schrijfactie, afgeleid uit een Finding + FixTarget."""

    fix_type: FixType
    url: str
    current: str
    proposed: str
    media_src: Optional[str]
    finding_code: str
    finding_title: str


@dataclass
class FixOutcome:
    fix: PlannedFix
    status: str          # "applied" | "skipped" | "unchanged" | "failed" | "unresolved" | "drifted-skip"
    message: str = ""
    object_id: Optional[int] = None
    rest_base: str = ""
    meta_key: str = ""
    previous: str = ""   # waarde vóór de wijziging (voor rollback)


# Prompt-functie: krijgt een PlannedFix + huidige live-waarde, geeft (keuze, evt. bewerkte waarde).
PromptFn = Callable[[PlannedFix, str], tuple[str, str]]


class Fixer:
    def __init__(
        self,
        client: WPClient,
        dry_run: bool = False,
        prompt_fn: Optional[PromptFn] = None,
        log: Callable[[str], None] = print,
    ):
        self.client = client
        self.dry_run = dry_run
        self.prompt_fn = prompt_fn
        self.log = log
        self.outcomes: list[FixOutcome] = []
        self._apply_all = False   # gezet door de 'alles'-keuze

    def collect_fixes(self, findings: list[Finding]) -> list[PlannedFix]:
        """Zet fixbare findings om in een platte lijst schrijfacties."""
        fixes: list[PlannedFix] = []
        for f in findings:
            if not f.fixable:
                continue
            for t in f.targets:
                if not t.proposed.strip():
                    continue
                fixes.append(
                    PlannedFix(
                        fix_type=f.fix_type,
                        url=t.url,
                        current=t.current,
                        proposed=t.proposed,
                        media_src=t.media_src,
                        finding_code=f.code,
                        finding_title=f.title,
                    )
                )
        return fixes

    def run(self, fixes: list[PlannedFix], yes_all: bool = False) -> list[FixOutcome]:
        self._apply_all = yes_all
        for fix in fixes:
            try:
                outcome = self._apply_one(fix)
            except WPError as e:
                outcome = FixOutcome(fix=fix, status="failed", message=str(e))
            except Exception as e:  # onverwacht: log en ga door, nooit de hele run stoppen
                outcome = FixOutcome(fix=fix, status="failed", message=f"Onverwachte fout: {e}")
            self.outcomes.append(outcome)
            if outcome.status == "quit":
                break
        return self.outcomes

    # ---------- kern ----------

    def _apply_one(self, fix: PlannedFix) -> FixOutcome:
        if fix.fix_type == FixType.ALT_TEXT:
            return self._apply_alt(fix)
        if fix.fix_type in (FixType.SEO_TITLE, FixType.SEO_DESCRIPTION):
            return self._apply_seo(fix)
        return FixOutcome(fix=fix, status="skipped", message="Dit type fix wordt niet automatisch uitgevoerd.")

    def _apply_seo(self, fix: PlannedFix) -> FixOutcome:
        obj = self.client.resolve_url(fix.url)
        if obj is None or obj.id == 0:
            return FixOutcome(
                fix=fix, status="unresolved",
                message="Kon de bijbehorende WordPress-pagina niet vinden via de REST API.",
            )
        title_now, desc_now = self.client.read_seo_meta(obj)
        live = title_now if fix.fix_type == FixType.SEO_TITLE else desc_now
        meta_key = self._meta_key_for(fix.fix_type)

        decision, value = self._decide(fix, live)
        if decision == "quit":
            return FixOutcome(fix=fix, status="quit", message="Gestopt op verzoek.")
        if decision in ("skip", "skip_rest"):
            return FixOutcome(fix=fix, status="skipped", message="Overgeslagen.")
        if decision == "drift":
            return FixOutcome(
                fix=fix, status="drifted-skip",
                message=f"Live-waarde ({live!r}) wijkt af van het plan; overgeslagen om niets te overschrijven.",
            )
        if value == live:
            return FixOutcome(fix=fix, status="unchanged", message="Waarde is al gelijk aan het voorstel.")

        if self.dry_run:
            return FixOutcome(
                fix=fix, status="skipped", message="[dry-run] zou zijn geschreven.",
                object_id=obj.id, rest_base=obj.rest_base, meta_key=meta_key, previous=live,
            )

        if fix.fix_type == FixType.SEO_TITLE:
            self.client.write_seo_title(obj, value)
        else:
            self.client.write_seo_description(obj, value)
        fix.proposed = value  # eventueel bewerkte waarde vastleggen
        return FixOutcome(
            fix=fix, status="applied", message="Aangepast en geverifieerd.",
            object_id=obj.id, rest_base=obj.rest_base, meta_key=meta_key, previous=live,
        )

    def _apply_alt(self, fix: PlannedFix) -> FixOutcome:
        if not fix.media_src:
            return FixOutcome(fix=fix, status="skipped", message="Geen afbeeldings-URL bekend.")
        media = self.client.resolve_media(fix.media_src)
        if media is None or media.id == 0:
            return FixOutcome(
                fix=fix, status="unresolved",
                message="Kon de afbeelding niet vinden in de mediabibliotheek.",
            )
        live = self.client.read_alt(media)
        decision, value = self._decide(fix, live)
        if decision == "quit":
            return FixOutcome(fix=fix, status="quit", message="Gestopt op verzoek.")
        if decision in ("skip", "skip_rest"):
            return FixOutcome(fix=fix, status="skipped", message="Overgeslagen.")
        if decision == "drift":
            return FixOutcome(
                fix=fix, status="drifted-skip",
                message=f"De afbeelding heeft al alt-tekst ({live!r}); overgeslagen.",
            )
        if value == live:
            return FixOutcome(fix=fix, status="unchanged", message="Alt-tekst is al gelijk.")
        if self.dry_run:
            return FixOutcome(
                fix=fix, status="skipped", message="[dry-run] zou zijn geschreven.",
                object_id=media.id, rest_base="media", meta_key="alt_text", previous=live,
            )
        self.client.write_alt(media, value)
        fix.proposed = value
        return FixOutcome(
            fix=fix, status="applied", message="Alt-tekst aangepast en geverifieerd.",
            object_id=media.id, rest_base="media", meta_key="alt_text", previous=live,
        )

    def _decide(self, fix: PlannedFix, live: str) -> tuple[str, str]:
        """Bepaal wat te doen. Geeft (actie, waarde) waarbij actie in
        {'write','skip','skip_rest','drift','quit'}."""
        # Drift: de site heeft nu een niet-lege waarde die noch overeenkomt met wat we
        # tijdens de audit zagen (fix.current), noch met ons voorstel. Dan is de waarde
        # sinds de audit door iemand aangepast en overschrijven we hem niet zonder meer.
        # (Let op: voor SEO-title/description is fix.current de gerenderde waarde uit de
        # audit en is live de ruwe plugin-meta; die kunnen legitiem verschillen. Daarom
        # erren we bewust naar de veilige kant: bij twijfel overslaan i.p.v. overschrijven.
        # In de interactieve modus ziet de gebruiker de live-waarde en beslist zelf.)
        drifted = (
            bool(live.strip())
            and _norm(live) != _norm(fix.current)
            and _norm(live) != _norm(fix.proposed)
        )

        # In dry-run tonen we élke fix als 'zou zijn geschreven', ook zonder --yes-all
        # en zonder interactieve prompt (er wordt toch niets geschreven).
        if self.dry_run:
            return "write", fix.proposed

        if self._apply_all:
            if drifted:
                return "drift", ""
            return "write", fix.proposed

        if self.prompt_fn is None:
            # Niet-interactief zonder yes_all: veilige default is overslaan.
            return "skip", ""

        choice, edited = self.prompt_fn(fix, live)
        if choice == QUIT:
            return "quit", ""
        if choice == SKIP_REST:
            self._apply_all = False
            return "skip_rest", ""
        if choice == NO:
            return "skip", ""
        if choice == ALL:
            self._apply_all = True
            if drifted:
                return "drift", ""
            return "write", fix.proposed
        if choice == EDIT:
            return ("write", edited) if edited.strip() else ("skip", "")
        # YES
        return "write", fix.proposed

    def _meta_key_for(self, fix_type: FixType) -> str:
        from .wp_client import SEO_META_KEYS

        keys = SEO_META_KEYS.get(self.client.seo_plugin, ("", ""))
        return keys[0] if fix_type == FixType.SEO_TITLE else keys[1]

    # ---------- rollback-log ----------

    def write_rollback_log(self, path: str) -> Optional[str]:
        """Schrijf een rollback-bestand voor alle toegepaste wijzigingen. Geeft het
        pad terug, of None als er niets toepasbaars is."""
        applied = [o for o in self.outcomes if o.status == "applied"]
        if not applied:
            return None
        entries = []
        for o in applied:
            entries.append(
                {
                    "fix_type": o.fix.fix_type.value,
                    "url": o.fix.url,
                    "object_id": o.object_id,
                    "rest_base": o.rest_base,
                    "meta_key": o.meta_key,
                    "media_src": o.fix.media_src,
                    "previous_value": o.previous,
                    "new_value": o.fix.proposed,
                }
            )
        doc = {
            "tool": "wp-seo-audit",
            "kind": "rollback-log",
            "base_url": self.client.base_url,
            "seo_plugin": self.client.seo_plugin,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "entries": entries,
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
        return path


def rollback(client: WPClient, log_path: str, log: Callable[[str], None] = print) -> dict[str, int]:
    """Draai een eerder uitgevoerde fix-run terug op basis van het rollback-log."""
    with open(log_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if doc.get("tool") != "wp-seo-audit" or doc.get("kind") != "rollback-log":
        raise WPError("Dit is geen geldig wp-seo-audit rollback-logbestand.")

    stats = {"restored": 0, "skipped": 0, "failed": 0}
    for entry in doc.get("entries", []):
        prev = entry.get("previous_value", "")
        ft = entry.get("fix_type")
        try:
            if ft == FixType.ALT_TEXT.value:
                media = WPObject(id=int(entry["object_id"]), rest_base="media", link=entry.get("media_src", ""))
                client.write_alt(media, prev)
            else:
                obj = WPObject(
                    id=int(entry["object_id"]),
                    rest_base=entry.get("rest_base", "posts"),
                    link=entry.get("url", ""),
                )
                if ft == FixType.SEO_TITLE.value:
                    client.write_seo_title(obj, prev)
                else:
                    client.write_seo_description(obj, prev)
            log(f"  hersteld: {entry.get('url')} ({entry.get('meta_key')}) → {prev!r}")
            stats["restored"] += 1
        except WPError as e:
            log(f"  MISLUKT: {entry.get('url')} — {e}")
            stats["failed"] += 1
    return stats


def _norm(s: str) -> str:
    return " ".join((s or "").split()).strip().lower()
