"""Rotina ETL para carga de indicadores regionais no PostgreSQL (Issue #87).

Uso (a partir de `backend/`):
    python -m app.database.etl_indicadores              # carrega o piloto DF (5300108)
    python -m app.database.etl_indicadores 5300108 3550308
"""

import asyncio
import logging
import sys
from collections.abc import Sequence
from datetime import datetime, timezone

from app.database.indicadores_backup import registrar_sincronizacao, salvar_painel_regional
from app.integrations.painel_regional import (
    SOURCE_LABEL,
    FontesIndisponiveis,
    montar_painel_regional,
)

logger = logging.getLogger(__name__)
PILOTO_DF_IBGE = "5300108"

# Prefixo de 2 dígitos do código IBGE do município -> UF oficial.
_UF_POR_PREFIXO_IBGE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def uf_por_codigo_ibge(codigo_ibge: str) -> str | None:
    return _UF_POR_PREFIXO_IBGE.get(str(codigo_ibge).strip()[:2])


async def executar_etl(codigos_ibge: Sequence[str] = (PILOTO_DF_IBGE,)) -> list[dict]:
    """Coleta indicadores reais das APIs oficiais e persiste snapshots no PostgreSQL.

    Usa `usar_backup=False` para nunca regravar um backup antigo como se fosse coleta nova.
    """
    resultados: list[dict] = []
    for codigo in codigos_ibge:
        code = str(codigo).strip()
        uf = uf_por_codigo_ibge(code)
        inicio = datetime.now(timezone.utc)
        try:
            painel = await montar_painel_regional(
                code, uf=uf, persistir=False, usar_backup=False
            )
            qtd = await asyncio.to_thread(salvar_painel_regional, code, uf, painel, inicio)
            status = "PARCIAL" if (painel.get("meta") or {}).get("is_stale") else "SUCESSO"
            resultados.append(
                {"codigo_ibge": code, "status": status, "quantidade_registros": qtd}
            )
            logger.info("ETL %s concluído (%s): %s registros gravados.", code, status, qtd)
        except (FontesIndisponiveis, ValueError, Exception) as exc:  # noqa: BLE001
            erro = str(exc) or exc.__class__.__name__
            logger.error("ETL falhou para %s: %s", code, erro)
            try:
                await asyncio.to_thread(
                    registrar_sincronizacao,
                    SOURCE_LABEL,
                    "ERRO",
                    0,
                    code,
                    erro,
                    inicio,
                )
            except Exception:  # noqa: BLE001
                logger.warning("Não foi possível registrar erro de ETL em sincronizacao_fonte.")
            resultados.append(
                {
                    "codigo_ibge": code,
                    "status": "ERRO",
                    "quantidade_registros": 0,
                    "erro": erro,
                }
            )
    return resultados


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = list(argv if argv is not None else sys.argv[1:])
    codigos = args or [PILOTO_DF_IBGE]
    resultados = asyncio.run(executar_etl(codigos))
    erros = [r for r in resultados if r["status"] == "ERRO"]
    return 1 if len(erros) == len(resultados) else 0


if __name__ == "__main__":
    raise SystemExit(main())
