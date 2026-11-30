from fastapi.testclient import TestClient

from app.integrations import geocoding
from app.main import app


def _reset_caches():
    geocoding._search_cache.clear()
    geocoding._reverse_cache.clear()


def test_geocode_cep_prioriza_nominatim_do_bairro(monkeypatch):
    _reset_caches()

    async def fake_viacep(cep: str):
        assert cep == "72620400"
        return {
            "cep": "72620-400",
            "logradouro": "Quadra 303",
            "bairro": "Recanto das Emas",
            "localidade": "Brasília",
            "uf": "DF",
            "ibge": "5300108",
        }

    async def fake_nominatim(query: str):
        if "Quadra 303" in query:
            return None
        assert "Recanto das Emas" in query
        return {"lat": "-15.9025481", "lon": "-48.0607778"}

    monkeypatch.setattr(geocoding, "_consultar_viacep", fake_viacep)
    monkeypatch.setattr(geocoding, "_nominatim_search", fake_nominatim)

    response = TestClient(app).get("/api/v1/locations/geocode", params={"q": "72620-400"})
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "ibgeCode": "5300108",
        "uf": "DF",
        "cityName": "Brasília",
        "lat": -15.9025481,
        "lng": -48.0607778,
        "label": "Recanto das Emas, Brasília - DF",
    }


def test_geocode_cep_fallback_brasilapi_quando_nominatim_falha(monkeypatch):
    _reset_caches()

    async def fake_viacep(cep: str):
        return {
            "cep": "72620-400",
            "logradouro": "Quadra 303",
            "bairro": "Recanto das Emas",
            "localidade": "Brasília",
            "uf": "DF",
            "ibge": "5300108",
        }

    async def fake_nominatim(query: str):
        return None

    async def fake_brasilapi(cep: str):
        return {
            "cep": "72620400",
            "state": "DF",
            "city": "Brasília",
            "neighborhood": "Recanto das Emas",
            "location": {
                "type": "Point",
                "coordinates": {"longitude": "-48.0621", "latitude": "-15.9082"},
            },
        }

    monkeypatch.setattr(geocoding, "_consultar_viacep", fake_viacep)
    monkeypatch.setattr(geocoding, "_nominatim_search", fake_nominatim)
    monkeypatch.setattr(geocoding, "_consultar_brasilapi_cep", fake_brasilapi)

    response = TestClient(app).get("/api/v1/locations/geocode", params={"q": "72620400"})
    assert response.status_code == 200
    body = response.json()
    assert body["ibgeCode"] == "5300108"
    assert body["lat"] == -15.9082
    assert body["lng"] == -48.0621
    assert body["label"] == "Recanto das Emas, Brasília - DF"


def test_geocode_cep_inexistente_retorna_404(monkeypatch):
    _reset_caches()

    async def fake_none(cep: str):
        return None

    monkeypatch.setattr(geocoding, "_consultar_viacep", fake_none)
    monkeypatch.setattr(geocoding, "_consultar_brasilapi_cep", fake_none)

    response = TestClient(app).get("/api/v1/locations/geocode", params={"q": "00000-000"})
    assert response.status_code == 404


def test_geocode_por_bairro(monkeypatch):
    _reset_caches()

    async def fake_nominatim(query: str):
        return {
            "lat": "-15.908",
            "lon": "-48.062",
            "address": {"suburb": "Recanto das Emas"},
        }

    async def fake_municipio(lat: float, lng: float):
        return {"ibge_code": "5300108", "uf": "DF", "name": "Brasília"}

    monkeypatch.setattr(geocoding, "_nominatim_search", fake_nominatim)
    monkeypatch.setattr(geocoding, "municipio_por_coordenadas", fake_municipio)

    response = TestClient(app).get("/api/v1/locations/geocode", params={"q": "Recanto das Emas, DF"})
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "ibgeCode": "5300108",
        "uf": "DF",
        "cityName": "Brasília",
        "lat": -15.908,
        "lng": -48.062,
        "label": "Recanto das Emas, Brasília - DF",
    }
