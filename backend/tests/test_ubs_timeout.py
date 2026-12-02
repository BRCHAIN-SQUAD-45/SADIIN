import httpx
from fastapi.testclient import TestClient

from app.main import app


def test_ubs_nearby_timeout_retorna_502(monkeypatch):
    async def fake(city_ibge):
        raise httpx.ReadTimeout("Timeout simulado do CNES")

    monkeypatch.setattr(
        "app.api.routers.ubs.buscar_todas_unidades_municipais",
        fake,
    )

    resposta = TestClient(app).get(
        "/api/v1/ubs/nearby?city_ibge=3550308"
    )

    assert resposta.status_code == 502
    assert resposta.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    