"""Tests voor office365_setup: scriptgeneratie, wizard, verslag en CLI."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from office365_setup.cli import main
from office365_setup.models import (
    Licentie,
    SetupConfig,
    STANDAARD_UITGESLOTEN,
    StapStatus,
    valideer_taal,
)
from office365_setup.report import maak_verslag, schrijf_verslag
from office365_setup.scripts import (
    GeenDesktopAppsError,
    ODT_URL,
    configuration_xml,
    schrijf_scripts,
    setup_ps1,
)
from office365_setup.wizard import Wizard, bouw_stappen


# ======================================================================
# modellen
# ======================================================================

def test_product_ids_per_licentie():
    assert Licentie.FAMILIE.product_id == "O365HomePremRetail"
    assert Licentie.PERSONAL.product_id == "O365HomePremRetail"
    assert Licentie.BUSINESS_STANDARD.product_id == "O365BusinessRetail"
    assert Licentie.BUSINESS_PREMIUM.product_id == "O365BusinessRetail"
    assert Licentie.APPS_BUSINESS.product_id == "O365BusinessRetail"
    assert Licentie.APPS_ENTERPRISE.product_id == "O365ProPlusRetail"
    assert Licentie.BUSINESS_BASIC.product_id is None
    assert not Licentie.BUSINESS_BASIC.heeft_desktop_apps
    assert Licentie.FAMILIE.heeft_desktop_apps


def test_werk_of_school():
    assert not Licentie.FAMILIE.werk_of_school
    assert not Licentie.PERSONAL.werk_of_school
    assert Licentie.BUSINESS_STANDARD.werk_of_school
    assert Licentie.BUSINESS_BASIC.werk_of_school


def test_valideer_taal():
    assert valideer_taal("NL-NL") == "nl-nl"
    assert valideer_taal("en-us") == "en-us"
    assert valideer_taal("matchos") == "MatchOS"
    with pytest.raises(ValueError):
        valideer_taal("nederlands")


# ======================================================================
# configuration.xml
# ======================================================================

def test_configuration_xml_structuur():
    config = SetupConfig(licentie=Licentie.FAMILIE)
    root = ET.fromstring(configuration_xml(config))

    assert root.tag == "Configuration"
    add = root.find("Add")
    assert add.attrib == {"OfficeClientEdition": "64", "Channel": "Current"}
    product = add.find("Product")
    assert product.attrib["ID"] == "O365HomePremRetail"
    assert product.find("Language").attrib["ID"] == "nl-nl"
    uitgesloten = {e.attrib["ID"] for e in product.findall("ExcludeApp")}
    assert uitgesloten == set(STANDAARD_UITGESLOTEN)
    assert root.find("Updates").attrib["Enabled"] == "TRUE"
    assert root.find("RemoveMSI") is not None
    display = root.find("Display")
    assert display.attrib == {"Level": "Full", "AcceptEULA": "TRUE"}


def test_configuration_xml_opties():
    config = SetupConfig(
        licentie=Licentie.APPS_ENTERPRISE,
        taal="en-us",
        editie="32",
        kanaal="SemiAnnual",
        uitgesloten_apps=["Access", "Publisher"],
        verwijder_oude_office=False,
    )
    root = ET.fromstring(configuration_xml(config))
    add = root.find("Add")
    assert add.attrib == {"OfficeClientEdition": "32", "Channel": "SemiAnnual"}
    product = add.find("Product")
    assert product.attrib["ID"] == "O365ProPlusRetail"
    assert product.find("Language").attrib["ID"] == "en-us"
    uitgesloten = {e.attrib["ID"] for e in product.findall("ExcludeApp")}
    assert uitgesloten == {"Access", "Publisher"}
    assert root.find("RemoveMSI") is None


def test_business_basic_geen_script():
    config = SetupConfig(licentie=Licentie.BUSINESS_BASIC)
    with pytest.raises(GeenDesktopAppsError):
        configuration_xml(config)
    with pytest.raises(GeenDesktopAppsError):
        setup_ps1(config)


# ======================================================================
# Office365Setup.ps1
# ======================================================================

def test_ps1_gebruikt_officiele_bron_en_embed_xml():
    config = SetupConfig(klantnaam="Jansen", licentie=Licentie.BUSINESS_STANDARD)
    ps1 = setup_ps1(config)
    assert ODT_URL in ps1
    assert "officecdn.microsoft.com" in ODT_URL
    assert "O365BusinessRetail" in ps1  # ingebedde configuration.xml
    assert "/configure" in ps1
    assert "Start-Transcript" in ps1


def test_ps1_vraagt_nooit_om_wachtwoorden():
    for licentie in Licentie:
        if not licentie.heeft_desktop_apps:
            continue
        ps1 = setup_ps1(SetupConfig(licentie=licentie))
        assert "Get-Credential" not in ps1
        assert "AsSecureString" not in ps1
        for regel in ps1.splitlines():
            if "Read-Host" in regel:
                assert "achtwoord" not in regel.lower()  # geen wachtwoord-prompt
        # het script benoemt juist expliciet dat er nooit om gevraagd wordt
        assert "NOOIT om wachtwoorden" in ps1


def test_ps1_zonder_removemsi():
    config = SetupConfig(licentie=Licentie.FAMILIE, verwijder_oude_office=False)
    ps1 = setup_ps1(config)
    assert "RemoveMSI" not in ps1
    assert "worden verwijderd" not in ps1


def test_schrijf_scripts(tmp_path):
    config = SetupConfig(klantnaam="Jansen", licentie=Licentie.FAMILIE)
    bestanden = schrijf_scripts(config, tmp_path)
    namen = {p.name for p in bestanden}
    assert namen == {"Office365Setup.ps1", "configuration.xml", "INSTRUCTIES.txt"}
    for pad in bestanden:
        assert pad.exists()
    # BOM zodat Windows PowerShell 5.1 de accenten goed leest
    assert (tmp_path / "Office365Setup.ps1").read_bytes()[:3] == b"\xef\xbb\xbf"
    ET.fromstring((tmp_path / "configuration.xml").read_text(encoding="utf-8"))


# ======================================================================
# wizard
# ======================================================================

def _scripted_wizard(config, antwoorden):
    invoer = iter(antwoorden)
    uitvoer: list[str] = []
    wizard = Wizard(config, invoer=lambda _prompt: next(invoer),
                    uitvoer=uitvoer.append)
    return wizard, uitvoer


def test_stappen_familie():
    stappen = bouw_stappen(SetupConfig(licentie=Licentie.FAMILIE))
    keys = [s.key for s in stappen]
    assert keys[0] == "toestemming"
    assert stappen[0].kritiek
    assert "installatie" in keys and "activatie" in keys
    assert "webapps" not in keys
    assert keys[-1] == "afronding"


def test_stappen_business_basic():
    stappen = bouw_stappen(SetupConfig(licentie=Licentie.BUSINESS_BASIC))
    keys = [s.key for s in stappen]
    assert "webapps" in keys
    assert "installatie" not in keys and "activatie" not in keys


def test_wizard_alles_klaar():
    config = SetupConfig(klantnaam="Jansen", licentie=Licentie.FAMILIE)
    aantal = len(bouw_stappen(config))
    wizard, _ = _scripted_wizard(config, ["k"] * aantal)
    sessie = wizard.run()
    assert not sessie.afgebroken
    assert all(r.status is StapStatus.KLAAR for r in sessie.resultaten)


def test_wizard_stopt_zonder_toestemming():
    config = SetupConfig(licentie=Licentie.FAMILIE)
    # 'o' op de kritieke toestemmingsstap, daarna bevestigen met 'j'
    wizard, uitvoer = _scripted_wizard(config, ["o", "j"])
    sessie = wizard.run()
    assert sessie.afgebroken
    assert sessie.resultaten[0].status is StapStatus.NIET_UITGEVOERD
    assert all(r.status is StapStatus.NIET_UITGEVOERD for r in sessie.resultaten)
    assert any("toestemming" in regel.lower() for regel in uitvoer)


def test_wizard_notitie_en_overslaan():
    config = SetupConfig(licentie=Licentie.FAMILIE)
    aantal = len(bouw_stappen(config))
    antwoorden = ["k",                      # toestemming
                  "n", "klant had trage wifi", "k",  # anydesk + notitie
                  "o"]                      # inventarisatie overslaan
    antwoorden += ["k"] * (aantal - 3)
    wizard, _ = _scripted_wizard(config, antwoorden)
    sessie = wizard.run()
    assert not sessie.afgebroken
    assert sessie.resultaten[1].notities == ["klant had trage wifi"]
    assert sessie.resultaten[2].status is StapStatus.OVERGESLAGEN


# ======================================================================
# verslag
# ======================================================================

def test_verslag(tmp_path):
    config = SetupConfig(klantnaam="Jansen", licentie=Licentie.FAMILIE)
    aantal = len(bouw_stappen(config))
    wizard, _ = _scripted_wizard(config, ["k"] * aantal)
    sessie = wizard.run()

    tekst = maak_verslag(config, sessie)
    assert "Jansen" in tekst
    assert Licentie.FAMILIE.label in tekst
    assert "Nazorg-checklist" in tekst
    assert "✓ klaar" in tekst

    pad = schrijf_verslag(config, sessie, tmp_path)
    assert pad.exists()
    assert pad.name.startswith("sessieverslag-jansen-")


# ======================================================================
# cli
# ======================================================================

def test_cli_scripts(tmp_path, capsys):
    code = main(["scripts", "--licentie", "familie", "--klant", "Jansen",
                 "--out-dir", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "Office365Setup.ps1").exists()
    assert "Office365Setup.ps1" in capsys.readouterr().out


def test_cli_scripts_business_basic_weigert(tmp_path, capsys):
    code = main(["scripts", "--licentie", "business-basic",
                 "--out-dir", str(tmp_path)])
    assert code == 2
    assert not (tmp_path / "Office365Setup.ps1").exists()
    assert "web-apps" in capsys.readouterr().err


def test_cli_scripts_zonder_licentie(capsys):
    assert main(["scripts"]) == 2
    assert "--licentie" in capsys.readouterr().err


def test_cli_checklist(capsys):
    code = main(["checklist", "--licentie", "business-basic"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Toestemming" in out
    assert "web" in out.lower()


def test_cli_opties(tmp_path):
    code = main(["scripts", "--licentie", "apps-enterprise", "--taal", "EN-US",
                 "--32-bits", "--kanaal", "semi-annual", "--zonder", "Access",
                 "--behoud-oude-office", "--out-dir", str(tmp_path)])
    assert code == 0
    xml = (tmp_path / "configuration.xml").read_text(encoding="utf-8")
    root = ET.fromstring(xml)
    add = root.find("Add")
    assert add.attrib == {"OfficeClientEdition": "32", "Channel": "SemiAnnual"}
    assert add.find("Product").attrib["ID"] == "O365ProPlusRetail"
    assert add.find("Product").find("Language").attrib["ID"] == "en-us"
    assert root.find("RemoveMSI") is None
