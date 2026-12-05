"""La documentation d'API interactive ne doit pas être exposée par défaut.

Swagger (`/docs`), ReDoc (`/redoc`) et le schéma `/openapi.json` dressaient la carte
complète de l'API — 80 routes, dont la structure multi-établissement et les webhooks
Twilio — sans authentification (audit sécurité du 05/12/2026). Les routes elles-mêmes
restaient protégées, mais ce plan offert fait gagner du temps à qui prépare une attaque.

Comme `/metrics` et `/supervision` : pas de réglage = pas de route. Il faut
EXPOSER_DOCS_API=1 pour les rouvrir ; conftest ne le pose pas, donc la suite voit
l'application telle qu'elle tourne en production.
"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


class TestDocsFermeesParDefaut:
    def test_swagger_absente(self):
        assert client.get("/docs").status_code == 404

    def test_redoc_absente(self):
        assert client.get("/redoc").status_code == 404

    def test_schema_openapi_absent(self):
        assert client.get("/openapi.json").status_code == 404

    def test_lapplication_ne_declare_aucune_url_de_schema(self):
        # La ceinture et les bretelles : même si une route servait un 404 pour une autre
        # raison, l'application elle-même ne doit annoncer aucune de ces trois URL.
        assert app.docs_url is None
        assert app.redoc_url is None
        assert app.openapi_url is None
