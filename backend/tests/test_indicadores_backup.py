"""Testes de persistência, fallback em PostgreSQL e ETL dos indicadores regionais (Issue #87)."""

import asyncio
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.database import etl_indicadores, indicadores_backup
from app.integrations import painel_regional
from app.main import app


class _FakeResult:
    def __init__(self, row=None):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeConn:
    def __init__(self, row=None):
        self.calls: list[tuple[str, tuple]] = []
        self._row = row

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params: tuple = ()):
        self.calls.append((sql, params))
        return _FakeResult(self._row)


def _painel_exemplo(*, is_stale: bool = False) -> dict:
    return {
        "headline": {
            "kicker": "REDE PÚBLICA SUS · BRASÍLIA (DF)",
            "title": "Unidades de saúde do SUS ativas no município",
            "value_label": "183 unidades",
            "delta_pct": None,
            "comparison_label": "Inclui 183 de atenção básica; população de 2.817.381 habitantes (Censo 2022)",
            "series": [],
            "source_label": "CNES / IBGE / DEMAS",
            "reference_period": "Censo 2022 · CNES atual · DEMAS (competência mais recente)",
            "updated_label": "Atualizado em 30/11/2026",
        },
        "stats": [
            {
                "key": "primary_care_units",
                "label": "REDE DE ATENÇÃO BÁSICA (UBS)",
                "value": "183",
                "caption": "Unidades básicas ativas que atendem o SUS",
                "source_label": "CNES",
                "tone": "green",
            },
            {
                "key": "units_per_100k",
                "label": "UNIDADES SUS POR 100 MIL HAB.",
                "value": "6,5",
                "caption": "Unidades do SUS em relação à população residente",
                "source_label": "CNES / IBGE",
                "tone": "blue",
            },
            {
                "key": "sus_beds",
                "label": "LEITOS HOSPITALARES SUS",
                "value": "5.564",
                "caption": "72 hospitais · 10.831 leitos no total",
                "source_label": "DEMAS",
                "tone": "amber",
            },
        ],
        "meta": {
            "source": "CNES / IBGE / DEMAS",
            "fetched_at": "2026-11-30T15:00:00+00:00",
            "is_estimate": False,
            "is_stale": is_stale,
        },
    }


def test_salvar_painel_regional_faz_upsert_com_jsonb_e_registra_sincronizacao(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(indicadores_backup, "conectar_banco", lambda: conn)
    inicio = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)

    qtd = indicadores_backup.salvar_painel_regional(
        "5300108", "df", _painel_exemplo(), iniciado_em=inicio
    )

    assert qtd == 4  # 1 snapshot + 3 indicadores normalizados
    # 4 upserts em indicador_regional + 1 insert em sincronizacao_fonte
    assert len(conn.calls) == 5

    sql_snapshot, params_snapshot = conn.calls[0]
    assert "INSERT INTO indicador_regional" in sql_snapshot
    assert "ON CONFLICT (codigo_ibge, indicador, periodo_referencia) DO UPDATE" in sql_snapshot
    assert params_snapshot[0] == "5300108"
    assert params_snapshot[1] == "DF"
    assert params_snapshot[2] == "painel_regional"
    assert params_snapshot[6] == "2026-12"  # período mensal AAAA-MM para histórico
    assert isinstance(params_snapshot[8], Jsonb)

    # Verifica conversão numérica BR ("6,5" -> 6.5, "5.564" -> 5564.0) e proteção COALESCE contra NULL
    assert "COALESCE(EXCLUDED.valor_numerico, indicador_regional.valor_numerico)" in conn.calls[1][0]
    assert conn.calls[2][1][3] == 6.5
    assert conn.calls[3][1][3] == 5564.0

    sql_sync, params_sync = conn.calls[4]
    assert "INSERT INTO sincronizacao_fonte" in sql_sync
    assert params_sync[3] == "SUCESSO"
    assert params_sync[4] == 4


def test_salvar_painel_parcial_pula_snapshot_e_registra_parcial(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(indicadores_backup, "conectar_banco", lambda: conn)

    qtd = indicadores_backup.salvar_painel_regional("5300108", "DF", _painel_exemplo(is_stale=True))

    assert qtd == 3  # apenas os 3 indicadores individuais, sem gravar snapshot
    assert len(conn.calls) == 4  # 3 upserts individuais + 1 insert em sincronizacao_fonte
    assert all(params[2] != indicadores_backup.INDICADOR_SNAPSHOT_KEY for _, params in conn.calls[:3])
    assert conn.calls[3][1][3] == "PARCIAL"


def test_montar_painel_limita_gravacao_e_ignora_parcial(monkeypatch):
    gravacoes: list[str] = []

    async def fake_cnes(_code):
        return (
            {"ibge_code": "5300108", "name": "Brasília", "uf": "DF"},
            [{"id_tipo_unidade": 2}],
        )

    async def fake_pop(_code):
        return {"ibge_code": "5300108", "name": "Brasília", "uf": "DF", "population": 2817381}

    async def fake_leitos(_uf, _code):
        return {"beds_sus": 5564, "beds_total": 10831, "hospitals": 72}

    async def fake_leitos_none(_uf, _code):
        return None

    def fake_salvar(code, uf, painel):
        gravacoes.append(code)
        return 4

    monkeypatch.setattr(painel_regional, "buscar_todas_unidades_municipais", fake_cnes)
    monkeypatch.setattr(painel_regional, "buscar_populacao_municipio", fake_pop)
    monkeypatch.setattr(painel_regional, "salvar_painel_regional", fake_salvar)

    async def rodar():
        # 1) Painel parcial (is_stale=True): não deve gravar
        monkeypatch.setattr(painel_regional, "buscar_leitos_sus", fake_leitos_none)
        await painel_regional.montar_painel_regional("5300108")
        if painel_regional._downloads_em_andamento:
            await asyncio.gather(*list(painel_regional._downloads_em_andamento))
        assert gravacoes == []

        # 2) 5 visitas completas seguidas: grava apenas 1 vez dentro da janela de 6h
        monkeypatch.setattr(painel_regional, "buscar_leitos_sus", fake_leitos)
        for _ in range(5):
            await painel_regional.montar_painel_regional("5300108")
        if painel_regional._downloads_em_andamento:
            await asyncio.gather(*list(painel_regional._downloads_em_andamento))
        assert gravacoes == ["5300108"]

    asyncio.run(rodar())


def test_obter_painel_regional_retorna_ultimo_snapshot(monkeypatch):
    ts = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    conn = _FakeConn(row=(_painel_exemplo(), ts))
    monkeypatch.setattr(indicadores_backup, "conectar_banco", lambda: conn)

    backup = indicadores_backup.obter_painel_regional("5300108")
    assert backup is not None
    assert backup["payload"]["headline"]["value_label"] == "183 unidades"
    assert backup["coletado_em"] == ts


def test_dashboard_regional_usa_fallback_do_banco_quando_fontes_falham(monkeypatch):
    ts = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)

    async def fail_cnes(_code):
        raise RuntimeError("CNES fora")

    async def fail_none(*_args, **_kwargs):
        return None

    monkeypatch.setattr(painel_regional, "buscar_todas_unidades_municipais", fail_cnes)
    monkeypatch.setattr(painel_regional, "buscar_populacao_municipio", fail_none)
    monkeypatch.setattr(painel_regional, "buscar_leitos_sus", fail_none)
    monkeypatch.setattr(
        painel_regional,
        "obter_painel_regional",
        lambda code: {"payload": _painel_exemplo(), "coletado_em": ts} if code == "5300108" else None,
    )

    resp = TestClient(app).get("/api/v1/dashboard/regional", params={"city_ibge": "5300108"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["headline"]["value_label"] == "183 unidades"
    assert body["meta"]["is_stale"] is True
    assert body["meta"]["fetched_at"] == ts.isoformat()


def test_dashboard_regional_retorna_503_quando_fontes_e_banco_falham(monkeypatch):
    async def fail_none(*_args, **_kwargs):
        return None

    def sem_banco(_code):
        raise RuntimeError("DATABASE_URL não configurada")

    monkeypatch.setattr(painel_regional, "buscar_todas_unidades_municipais", fail_none)
    monkeypatch.setattr(painel_regional, "buscar_populacao_municipio", fail_none)
    monkeypatch.setattr(painel_regional, "buscar_leitos_sus", fail_none)
    monkeypatch.setattr(painel_regional, "obter_painel_regional", sem_banco)

    resp = TestClient(app).get("/api/v1/dashboard/regional", params={"city_ibge": "5300108"})
    assert resp.status_code == 503


def test_etl_executa_piloto_df_e_nao_regrava_backup_antigo_quando_fontes_falham(monkeypatch):
    salvos: list[tuple] = []
    erros: list[tuple] = []

    async def fake_montar(code: str, uf=None, *, persistir: bool = True, usar_backup: bool = True):
        assert persistir is False
        assert usar_backup is False
        if code == "5300108":
            assert uf == "DF"
            return _painel_exemplo()
        raise painel_regional.FontesIndisponiveis(code)

    def fake_salvar(code, uf, painel, inicio):
        salvos.append((code, uf))
        return 4

    def fake_sync(fonte, status, qtd, code, erro, inicio):
        erros.append((code, status, erro))

    monkeypatch.setattr(etl_indicadores, "montar_painel_regional", fake_montar)
    monkeypatch.setattr(etl_indicadores, "salvar_painel_regional", fake_salvar)
    monkeypatch.setattr(etl_indicadores, "registrar_sincronizacao", fake_sync)

    res = asyncio.run(etl_indicadores.executar_etl(["5300108", "9999999"]))

    assert res[0] == {"codigo_ibge": "5300108", "status": "SUCESSO", "quantidade_registros": 4}
    assert salvos == [("5300108", "DF")]
    assert res[1]["codigo_ibge"] == "9999999"
    assert res[1]["status"] == "ERRO"
    assert erros == [("9999999", "ERRO", "9999999")]
