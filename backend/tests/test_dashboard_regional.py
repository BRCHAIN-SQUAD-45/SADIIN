"""Issue #85: GET /api/v1/dashboard/regional com CNES + IBGE + DEMAS (sem internet)."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from tenacity import RetryError

from app.integrations import painel_regional
from app.main import app

BRASILIA = {"ibge_code": "5300108", "name": "Brasília", "uf": "DF"}


def _unidade(tipo: int, nome: str) -> dict:
    return {"id_tipo_unidade": tipo, "nome_fantasia": nome, "ativo": True, "atende_sus": "SIM"}


UNIDADES_DF = (
    [_unidade(2, f"UBS {i}") for i in range(170)]
    + [_unidade(1, "POSTO RURAL")]
    + [_unidade(20, f"UPA {i}") for i in range(4)]
    + [_unidade(15, "UNIDADE MISTA")]
)

POPULACAO_DF = {
    "ibge_code": "5300108",
    "name": "Brasília",
    "uf": "DF",
    "population": 2817381,
    "reference_year": 2022,
    "source": "IBGE - Censo Demográfico 2022",
}

LEITOS_DF = {
    "uf": "DF",
    "city_ibge": "5300108",
    "hospitals": 72,
    "beds_total": 10831,
    "beds_sus": 5564,
    "hospitals_without_bed_data": 0,
    "reference": "Competência mais recente publicada pelo DEMAS",
    "source": "Ministério da Saúde - DEMAS (Hospitais e Leitos)",
}


def _fontes(monkeypatch, unidades=None, populacao=None, leitos=None):
    """Troca as três fontes; `Exception` simula a fonte fora do ar."""

    async def fake_unidades(city_ibge):
        if isinstance(unidades, Exception):
            raise unidades
        return BRASILIA, UNIDADES_DF if unidades is None else unidades

    async def fake_populacao(city_ibge):
        return POPULACAO_DF if populacao is None else populacao or None

    async def fake_leitos(uf, city_ibge=None):
        if leitos == "lento":
            await asyncio.sleep(5)
        return LEITOS_DF if leitos is None else leitos or None

    monkeypatch.setattr(painel_regional, "buscar_todas_unidades_municipais", fake_unidades)
    monkeypatch.setattr(painel_regional, "buscar_populacao_municipio", fake_populacao)
    monkeypatch.setattr(painel_regional, "buscar_leitos_sus", fake_leitos)


def _get(params):
    with TestClient(app) as client:
        return client.get("/api/v1/dashboard/regional", params=params)


def test_resposta_completa_para_brasilia(monkeypatch):
    _fontes(monkeypatch)

    response = _get({"uf": "DF", "city_ibge": "5300108"})

    assert response.status_code == 200
    body = response.json()
    headline = body["headline"]
    assert headline["kicker"] == "REDE PÚBLICA SUS · BRASÍLIA (DF)"
    assert headline["value_label"] == "176 unidades"
    assert headline["delta_pct"] is None
    assert headline["series"] == []  # sem série histórica inventada
    assert "171 de atenção básica e 5 de urgência" in headline["comparison_label"]
    assert "2.817.381 habitantes (Censo 2022)" in headline["comparison_label"]
    assert headline["source_label"] == "CNES / IBGE / DEMAS"
    assert headline["reference_period"]
    assert headline["updated_label"].startswith("Atualizado em ")

    stats = {s["key"]: s for s in body["stats"]}
    assert stats["primary_care_units"]["value"] == "171"
    assert stats["units_per_100k"]["value"] == "6,2"  # 176 / 2.817.381 * 100 mil
    assert stats["sus_beds"]["value"] == "5.564"
    assert stats["sus_beds"]["caption"] == "72 hospitais · 10.831 leitos no total"
    assert body["meta"]["is_estimate"] is False
    assert body["meta"]["is_stale"] is False


def test_demas_fora_do_ar_nao_quebra_a_rota(monkeypatch):
    _fontes(monkeypatch, leitos=False)

    response = _get({"uf": "DF", "city_ibge": "5300108"})

    assert response.status_code == 200
    body = response.json()
    stats = {s["key"]: s for s in body["stats"]}
    assert stats["sus_beds"]["value"] is None  # "Não informado", nunca 0
    assert stats["sus_beds"]["caption"] == "Fonte temporariamente indisponível"
    assert stats["primary_care_units"]["value"] == "171"
    assert body["meta"]["is_stale"] is True


def test_demas_lento_responde_sem_esperar(monkeypatch):
    _fontes(monkeypatch, leitos="lento")
    monkeypatch.setattr(painel_regional, "LEITOS_TIMEOUT_SECONDS", 0.05)

    response = _get({"city_ibge": "5300108"})

    assert response.status_code == 200
    stats = {s["key"]: s for s in response.json()["stats"]}
    assert stats["sus_beds"]["value"] is None
    assert response.json()["meta"]["is_stale"] is True


@pytest.mark.parametrize(
    "erro",
    [httpx.ConnectTimeout("timeout"), RetryError(None)],  # o CNES usa tenacity
)
def test_cnes_fora_do_ar_usa_nome_do_ibge(monkeypatch, erro):
    _fontes(monkeypatch, unidades=erro)

    response = _get({"uf": "DF", "city_ibge": "5300108"})

    assert response.status_code == 200
    body = response.json()
    assert body["headline"]["kicker"] == "REDE PÚBLICA SUS · BRASÍLIA (DF)"
    assert body["headline"]["value_label"] is None
    stats = {s["key"]: s for s in body["stats"]}
    assert stats["primary_care_units"]["value"] is None
    assert stats["units_per_100k"]["value"] is None
    assert stats["sus_beds"]["value"] == "5.564"
    assert body["meta"]["is_stale"] is True


def test_sem_populacao_nao_calcula_indice(monkeypatch):
    _fontes(monkeypatch, populacao=False)

    body = _get({"city_ibge": "5300108"}).json()

    stats = {s["key"]: s for s in body["stats"]}
    assert stats["units_per_100k"]["value"] is None
    assert "habitantes" not in body["headline"]["comparison_label"]
    assert body["meta"]["is_stale"] is True


def test_municipio_so_com_atencao_basica_nao_cita_urgencia(monkeypatch):
    _fontes(monkeypatch, unidades=[_unidade(2, f"UBS {i}") for i in range(3)])

    body = _get({"city_ibge": "5300108"}).json()

    assert body["headline"]["comparison_label"].startswith("Inclui 3 de atenção básica;")
    assert "urgência" not in body["headline"]["comparison_label"]


def test_leitos_com_erro_inesperado_nao_derruba(monkeypatch):
    _fontes(monkeypatch)

    async def quebra(uf, city_ibge=None):
        raise RuntimeError("bug")

    monkeypatch.setattr(painel_regional, "buscar_leitos_sus", quebra)
    response = _get({"city_ibge": "5300108"})

    assert response.status_code == 200
    assert response.json()["meta"]["is_stale"] is True


def test_municipio_sem_hospital(monkeypatch):
    sem_hospital = dict(LEITOS_DF, hospitals=0, beds_total=0, beds_sus=0)
    _fontes(monkeypatch, leitos=sem_hospital)

    body = _get({"city_ibge": "5300108"}).json()

    stats = {s["key"]: s for s in body["stats"]}
    assert stats["sus_beds"]["value"] == "0"
    assert stats["sus_beds"]["caption"] == "Nenhum hospital do município na base do DEMAS"
    assert body["meta"]["is_stale"] is False


def test_todas_as_fontes_fora_do_ar_responde_503(monkeypatch):
    _fontes(
        monkeypatch,
        unidades=httpx.ConnectError("fora"),
        populacao=False,
        leitos=False,
    )

    response = _get({"city_ibge": "5300108"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SOURCE_UNAVAILABLE"


def test_uf_que_nao_bate_com_o_municipio(monkeypatch):
    _fontes(monkeypatch)

    response = _get({"uf": "SP", "city_ibge": "5300108"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("params", [{"city_ibge": "123"}, {"uf": "D1"}])
def test_parametros_invalidos(monkeypatch, params):
    _fontes(monkeypatch)
    assert _get(params).status_code == 422
