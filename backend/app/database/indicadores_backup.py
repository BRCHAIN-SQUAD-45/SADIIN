"""Persistência e fallback em PostgreSQL dos indicadores regionais (Issue #87).

As funções são síncronas porque o driver `psycopg` é síncrono. Chamadores assíncronos
devem executá-las com `asyncio.to_thread` para não bloquear o event loop do FastAPI.
"""

from datetime import datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb

from app.database.connection import conectar_banco

INDICADOR_SNAPSHOT_KEY = "painel_regional"


def _parse_numero_br(valor: str | None) -> float | None:
    """Converte strings formatadas no padrão brasileiro ("5.564", "6,5") para float."""
    if not valor:
        return None
    limpo = valor.strip().replace(".", "").replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return None


def registrar_sincronizacao(
    fonte: str,
    status: str,
    quantidade_registros: int = 0,
    codigo_ibge: str | None = None,
    mensagem_erro: str | None = None,
    iniciado_em: datetime | None = None,
) -> None:
    """Grava o histórico de execução de uma sincronização/ETL em `sincronizacao_fonte`."""
    inicio = iniciado_em or datetime.now(timezone.utc)
    fim = datetime.now(timezone.utc)
    with conectar_banco() as conn:
        conn.execute(
            """
            INSERT INTO sincronizacao_fonte (
                fonte, codigo_ibge, iniciado_em, finalizado_em,
                status, quantidade_registros, mensagem_erro
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (fonte, codigo_ibge, inicio, fim, status, quantidade_registros, mensagem_erro),
        )


def salvar_painel_regional(
    city_ibge: str,
    uf: str | None,
    painel: dict[str, Any],
    iniciado_em: datetime | None = None,
) -> int:
    """Salva o snapshot completo e os indicadores normalizados do painel regional.

    Usa `ON CONFLICT (codigo_ibge, indicador, periodo_referencia)` para evitar duplicidade
    e registra o status na tabela `sincronizacao_fonte`. Retorna a quantidade de registros gravados.
    """
    headline = painel.get("headline") or {}
    meta = painel.get("meta") or {}
    stats = painel.get("stats") or []

    inicio = iniciado_em or datetime.now(timezone.utc)
    # Usa o mês da coleta (AAAA-MM) para preservar histórico mensal em vez de sobrescrever sempre.
    periodo = f"{inicio:%Y-%m}"
    fonte_geral = str(headline.get("source_label") or meta.get("source") or "CNES / IBGE / DEMAS")
    uf_norm = uf.upper() if uf else None
    registros = 0

    with conectar_banco() as conn:
        # 1. Snapshot completo do payload para fallback direto do endpoint.
        # Se o painel for parcial (is_stale=True), não sobrescreve um snapshot completo já salvo.
        snapshot_conflict = (
            "ON CONFLICT (codigo_ibge, indicador, periodo_referencia) DO NOTHING"
            if meta.get("is_stale")
            else """ON CONFLICT (codigo_ibge, indicador, periodo_referencia) DO UPDATE SET
                uf = COALESCE(EXCLUDED.uf, indicador_regional.uf),
                valor_texto = COALESCE(EXCLUDED.valor_texto, indicador_regional.valor_texto),
                fonte = EXCLUDED.fonte,
                payload = EXCLUDED.payload,
                coletado_em = CURRENT_TIMESTAMP"""
        )
        conn.execute(
            f"""
            INSERT INTO indicador_regional (
                codigo_ibge, uf, indicador, valor_numerico, valor_texto,
                unidade, periodo_referencia, fonte, payload, coletado_em
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            {snapshot_conflict}
            """,
            (
                city_ibge,
                uf_norm,
                INDICADOR_SNAPSHOT_KEY,
                None,
                headline.get("value_label"),
                "snapshot",
                periodo,
                fonte_geral,
                Jsonb(painel),
            ),
        )
        registros += 1

        # 2. Indicadores individuais normalizados para consultas analíticas
        for stat in stats:
            key = str(stat.get("key") or "").strip()
            if not key:
                continue
            valor_texto = stat.get("value")
            valor_num = _parse_numero_br(valor_texto)
            fonte_stat = str(stat.get("source_label") or fonte_geral)
            conn.execute(
                """
                INSERT INTO indicador_regional (
                    codigo_ibge, uf, indicador, valor_numerico, valor_texto,
                    unidade, periodo_referencia, fonte, payload, coletado_em
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL, CURRENT_TIMESTAMP)
                ON CONFLICT (codigo_ibge, indicador, periodo_referencia) DO UPDATE SET
                    uf = COALESCE(EXCLUDED.uf, indicador_regional.uf),
                    valor_numerico = COALESCE(EXCLUDED.valor_numerico, indicador_regional.valor_numerico),
                    valor_texto = COALESCE(EXCLUDED.valor_texto, indicador_regional.valor_texto),
                    fonte = EXCLUDED.fonte,
                    coletado_em = CURRENT_TIMESTAMP
                """,
                (
                    city_ibge,
                    uf_norm,
                    key,
                    valor_num,
                    valor_texto,
                    stat.get("label"),
                    periodo,
                    fonte_stat,
                ),
            )
            registros += 1

        status = "PARCIAL" if meta.get("is_stale") else "SUCESSO"
        conn.execute(
            """
            INSERT INTO sincronizacao_fonte (
                fonte, codigo_ibge, iniciado_em, finalizado_em,
                status, quantidade_registros, mensagem_erro
            )
            VALUES (%s, %s, %s, CURRENT_TIMESTAMP, %s, %s, NULL)
            """,
            (fonte_geral, city_ibge, inicio, status, registros),
        )

    return registros


def obter_painel_regional(city_ibge: str) -> dict[str, Any] | None:
    """Recupera o último snapshot salvo de `painel_regional` no PostgreSQL, ou `None`."""
    with conectar_banco() as conn:
        row = conn.execute(
            """
            SELECT payload, coletado_em
            FROM indicador_regional
            WHERE codigo_ibge = %s
              AND indicador = %s
              AND payload IS NOT NULL
            ORDER BY coletado_em DESC
            LIMIT 1
            """,
            (city_ibge, INDICADOR_SNAPSHOT_KEY),
        ).fetchone()

    if row is None:
        return None

    payload, coletado_em = row
    if not isinstance(payload, dict):
        return None

    return {
        "payload": payload,
        "coletado_em": coletado_em,
    }
