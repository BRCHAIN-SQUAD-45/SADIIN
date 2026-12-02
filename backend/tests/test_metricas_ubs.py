"""Ficha da UBS: métricas sem zeros inventados e variação pelo último mês publicado."""

from fastapi.testclient import TestClient

from app.main import app


def _producao(monkeypatch, valores: dict[int, int]):
    async def fake(cnes):
        return [{"_competence": c, "qt_procedimento": v} for c, v in valores.items()]

    monkeypatch.setattr("app.api.routers.ubs.buscar_producao_cnes", fake)


def test_usa_o_ultimo_mes_por_data_e_nao_o_maior_valor(monkeypatch):
    # O maior valor do ano (3517) está em fevereiro; o último mês publicado é junho (114).
    _producao(monkeypatch, {202601: 1, 202602: 3517, 202603: 16, 202605: 36, 202606: 114})
    corpo = TestClient(app).get("/api/v1/ubs/2026996/metrics").json()

    assert corpo["attendances_month"] == 114
    assert corpo["reference_month"] == "2026-06"
    assert corpo["attendances_delta_pct"] == round((114 - 36) / 36 * 100, 1)
    assert corpo["is_partial"] is True


def test_campos_sem_fonte_vem_null_e_nao_zero(monkeypatch):
    _producao(monkeypatch, {202606: 50})
    corpo = TestClient(app).get("/api/v1/ubs/1/metrics").json()

    assert corpo["avg_wait_minutes"] is None
    assert corpo["capacity_pct"] is None
    assert corpo["registered_coverage"] is None
    assert corpo["attendances_delta_pct"] == 0  # sem mês anterior para comparar


def test_sem_producao_publicada(monkeypatch):
    _producao(monkeypatch, {})
    corpo = TestClient(app).get("/api/v1/ubs/1/metrics").json()
    assert corpo["attendances_month"] == 0
    assert corpo["reference_month"] is None


def test_movimento_agora_nao_e_deduzido_da_producao_mensal(monkeypatch):
    # Mesmo com muitos procedimentos no mês, não há dado em tempo real para "Movimento agora".
    _producao(monkeypatch, {202606: 5000})
    corpo = TestClient(app).get("/api/v1/ubs/1/metrics").json()
    assert corpo["movement_level"] is None
def test_historico_e_mensal_com_rotulo_curto_e_media_por_mes(monkeypatch):
    # Issues #20 e #21: o SIA publica meses, então cada barra é uma competência mensal.
    _producao(monkeypatch, {202512: 30, 202601: 10, 202602: 20})
    corpo = TestClient(app).get("/api/v1/ubs/1/attendance-history", params={"days": 2}).json()

    assert [d["weekday_label"] for d in corpo["days"]] == ["Jan/2026", "Fev/2026"]
    assert [d["date"] for d in corpo["days"]] == ["2026-01-01", "2026-02-01"]
    assert corpo["total"] == 30
    assert corpo["daily_average"] == 15  # média por mês do período
