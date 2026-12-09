"""Audit 1.11 — une seule version annoncée partout.

BUG 1.11-B1 : la 1.10 annonçait « 1.9.0 » (moteur /api/health, interface, application de bureau et nom de l'installateur),
car les numéros étaient écrits à trois endroits et n'avaient pas été relevés. Ce test les compare.
"""
import json

from conftest import ROOT


def test_version_identique_moteur_interface_bureau(client):
    from app.config import APP_VERSION

    front = json.loads((ROOT / "web" / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]
    desk = json.loads((ROOT / "desktop" / "electron" / "package.json").read_text(encoding="utf-8"))["version"]
    lock = json.loads((ROOT / "desktop" / "electron" / "package-lock.json").read_text(encoding="utf-8"))
    assert APP_VERSION == front == desk == lock["version"] == lock["packages"][""]["version"], (APP_VERSION, front, desk)
    assert client.get("/api/health").json()["version"] == APP_VERSION
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{APP_VERSION}]" in changelog or f"## {APP_VERSION}" in changelog, "version absente du CHANGELOG"
