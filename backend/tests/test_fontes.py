"""Fontes oficiais: a lista e o número do topo da Home vêm da mesma fonte."""

from fastapi.testclient import TestClient

from app.api.routers import meta
from app.main import app


def test_sources_lista_todas_as_fontes_usadas_pelo_portal():
    fontes = TestClient(app).get("/api/v1/sources").json()
    ids = {f["id"] for f in fontes}

    assert ids == {"cnes", "sia-sih", "anvisa", "saude-a-z", "cid10", "ministerio-saude", "ibge", "demas"}
    assert all(f["name"] and f["subtitle"] for f in fontes)
    assert len(ids) == len(fontes)  # sem id repetido


def test_meta_conta_as_mesmas_fontes_da_lista(monkeypatch):
    class CnesFalso:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def buscar_unidades_por_municipio(self, *args, **kwargs):
            return [{"data_atualizacao": "2026-10-06"}]

    monkeypatch.setattr(meta, "CnesConector", CnesFalso)
    corpo = TestClient(app).get("/api/v1/meta").json()

    assert corpo["sources_count"] == len(meta.FONTES_OFICIAIS) == 8
