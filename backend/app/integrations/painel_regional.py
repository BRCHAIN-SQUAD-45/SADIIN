"""Painel "Saúde em Dados" da Home: CNES + IBGE (Censo 2022) + DEMAS. Issue #85.

Junta as três fontes em paralelo. Se uma falhar, o indicador dela vai como `null` (o front
mostra "Não informado") e `meta.is_stale` fica `true`; nada de número inventado nem de série
histórica falsa (a `series` vai vazia porque nenhuma das fontes publica uma série mensal
comparável).
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from app.database.indicadores_backup import obter_painel_regional, salvar_painel_regional
from app.integrations.indicadores_regionais import buscar_leitos_sus, buscar_populacao_municipio
from app.integrations.units import buscar_todas_unidades_municipais, eh_unidade_basica

logger = logging.getLogger(__name__)

# A 1ª consulta de leitos de uma UF grande leva dezenas de segundos no DEMAS. Esperamos até
# este limite; depois respondemos sem o número e o download continua em segundo plano,
# deixando o cache pronto para a próxima visita.
LEITOS_TIMEOUT_SECONDS = 20.0
# Tipos CNES que a rede municipal busca: 15 = unidade mista, 20 = pronto-socorro geral.
_TIPOS_URGENCIA = {15, 20}
_BRT = timezone(timedelta(hours=-3))
SOURCE_LABEL = "CNES / IBGE / DEMAS"

# Grava no máximo 1 snapshot completo por município a cada 6 h (em segundo plano).
BACKUP_TTL_SECONDS = 6 * 3600
_downloads_em_andamento: set[asyncio.Task] = set()
_ultimo_backup_em: dict[str, float] = {}


class FontesIndisponiveis(Exception):
    """Nenhuma das três fontes respondeu."""


def _inteiro_br(valor: int) -> str:
    return f"{valor:,}".replace(",", ".")


def _decimal_br(valor: float) -> str:
    return f"{valor:.1f}".replace(".", ",")


async def _unidades(city_ibge: str) -> tuple[dict, list[dict]] | None:
    try:
        return await buscar_todas_unidades_municipais(city_ibge)
    except Exception as exc:  # noqa: BLE001 - inclui o RetryError do tenacity no CNES
        logger.warning("CNES indisponível para o painel regional de %s: %s", city_ibge, exc)
        return None


async def _leitos(uf: str, city_ibge: str) -> dict | None:
    tarefa = asyncio.create_task(buscar_leitos_sus(uf, city_ibge))
    _downloads_em_andamento.add(tarefa)
    tarefa.add_done_callback(_downloads_em_andamento.discard)
    try:
        return await asyncio.wait_for(asyncio.shield(tarefa), LEITOS_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.info("Leitos DEMAS de %s ainda carregando; painel sai sem o número", uf)
        return None
    except Exception as exc:  # noqa: BLE001 - fonte com problema não derruba o painel
        logger.warning("Leitos DEMAS indisponíveis para %s: %s", uf, exc)
        return None


async def _persistir_backup(city_ibge: str, uf: str | None, painel: dict) -> None:
    try:
        await asyncio.to_thread(salvar_painel_regional, city_ibge, uf, painel)
    except RuntimeError:
        # DATABASE_URL não configurada (ambiente local sem PostgreSQL ou testes).
        _ultimo_backup_em.pop(city_ibge, None)
        logger.debug("Backup em PostgreSQL ignorado para %s (DATABASE_URL ausente).", city_ibge)
    except Exception as exc:  # noqa: BLE001 - falha no banco nunca derruba consulta online
        _ultimo_backup_em.pop(city_ibge, None)
        logger.warning("Não foi possível salvar backup regional de %s no PostgreSQL: %s", city_ibge, exc)


def _agendar_backup_se_necessario(city_ibge: str, uf: str | None, painel: dict) -> None:
    """Agenda backup em segundo plano no máximo 1x por cidade a cada 6h, apenas se completo."""
    if (painel.get("meta") or {}).get("is_stale"):
        return
    agora = time.monotonic()
    ultimo = _ultimo_backup_em.get(city_ibge)
    if ultimo is not None and (agora - ultimo) < BACKUP_TTL_SECONDS:
        return
    _ultimo_backup_em[city_ibge] = agora
    tarefa = asyncio.create_task(_persistir_backup(city_ibge, uf, painel))
    _downloads_em_andamento.add(tarefa)
    tarefa.add_done_callback(_downloads_em_andamento.discard)


async def _recuperar_backup(city_ibge: str) -> dict | None:
    try:
        backup = await asyncio.to_thread(obter_painel_regional, city_ibge)
    except RuntimeError:
        return None
    except Exception as exc:  # noqa: BLE001 - banco indisponível mantém resposta 503
        logger.warning("Não foi possível ler backup regional de %s no PostgreSQL: %s", city_ibge, exc)
        return None

    if not backup:
        return None

    payload = dict(backup["payload"])
    meta = dict(payload.get("meta") or {})
    coletado_em = backup.get("coletado_em")
    if coletado_em is not None:
        meta["fetched_at"] = (
            coletado_em.isoformat() if hasattr(coletado_em, "isoformat") else str(coletado_em)
        )
    meta["is_stale"] = True
    payload["meta"] = meta
    return payload


async def montar_painel_regional(
    city_ibge: str,
    uf: str | None = None,
    *,
    persistir: bool = True,
    usar_backup: bool = True,
) -> dict:
    """Payload de `GET /dashboard/regional` no formato do `RegionalDashboardSchema`.

    `uf` só confirma o município: se não bater com a UF do código IBGE, gera `ValueError`.
    Se as três fontes falharem e `usar_backup=True`, tenta recuperar o último backup do
    PostgreSQL (`is_stale = true`) antes de gerar `FontesIndisponiveis`.
    """
    unidades_res, populacao = await asyncio.gather(
        _unidades(city_ibge), buscar_populacao_municipio(city_ibge)
    )

    cidade = unidades_res[0] if unidades_res else None
    nome = (cidade or {}).get("name") or (populacao or {}).get("name")
    uf_cidade = (cidade or {}).get("uf") or (populacao or {}).get("uf")
    if uf and uf_cidade and uf.upper() != uf_cidade:
        raise ValueError(f"O município {city_ibge} não pertence à UF {uf.upper()}.")
    uf_cidade = uf_cidade or (uf.upper() if uf else None)

    leitos = await _leitos(uf_cidade, city_ibge) if uf_cidade else None

    if unidades_res is None and populacao is None and leitos is None:
        if usar_backup:
            backup = await _recuperar_backup(city_ibge)
            if backup is not None:
                return backup
        raise FontesIndisponiveis(city_ibge)

    unidades = unidades_res[1] if unidades_res else None
    total = len(unidades) if unidades is not None else None
    basicas = sum(1 for u in unidades if eh_unidade_basica(u)) if unidades is not None else None
    urgencia = (
        sum(1 for u in unidades if u.get("id_tipo_unidade") in _TIPOS_URGENCIA)
        if unidades is not None
        else None
    )
    habitantes = populacao["population"] if populacao else None
    por_100k = (
        total / habitantes * 100_000 if total is not None and habitantes else None
    )

    local = f"{nome} ({uf_cidade})" if nome and uf_cidade else (nome or city_ibge)
    detalhes = []
    if basicas is not None:
        # Só cita urgência quando o CNES trouxe unidade mista ou pronto-socorro (nada de "0").
        detalhes.append(
            f"{_inteiro_br(basicas)} de atenção básica"
            + (f" e {_inteiro_br(urgencia)} de urgência" if urgencia else "")
        )
    if habitantes:
        detalhes.append(f"população de {_inteiro_br(habitantes)} habitantes (Censo 2022)")

    if leitos is None:
        leitos_valor, leitos_caption = None, "Fonte temporariamente indisponível"
    else:
        leitos_valor = _inteiro_br(leitos["beds_sus"]) if leitos["beds_sus"] is not None else None
        if leitos["hospitals"] == 0:
            leitos_caption = "Nenhum hospital do município na base do DEMAS"
        elif leitos["beds_total"] is not None:
            leitos_caption = (
                f"{_inteiro_br(leitos['hospitals'])} hospitais · "
                f"{_inteiro_br(leitos['beds_total'])} leitos no total"
            )
        else:
            leitos_caption = f"{_inteiro_br(leitos['hospitals'])} hospitais no município"

    agora = datetime.now(timezone.utc)
    painel = {
        "headline": {
            "kicker": f"REDE PÚBLICA SUS · {local.upper()}",
            "title": "Unidades de saúde do SUS ativas no município",
            "value_label": f"{_inteiro_br(total)} unidades" if total is not None else None,
            "delta_pct": None,
            "comparison_label": ("Inclui " + "; ".join(detalhes)) if detalhes else None,
            "series": [],
            "source_label": SOURCE_LABEL,
            "reference_period": "Censo 2022 · CNES atual · DEMAS (competência mais recente)",
            "updated_label": f"Atualizado em {agora.astimezone(_BRT):%d/%m/%Y}",
        },
        "stats": [
            {
                "key": "primary_care_units",
                "label": "REDE DE ATENÇÃO BÁSICA (UBS)",
                "value": _inteiro_br(basicas) if basicas is not None else None,
                "caption": "Unidades básicas ativas que atendem o SUS",
                "source_label": "CNES",
                "tone": "green",
            },
            {
                "key": "units_per_100k",
                "label": "UNIDADES SUS POR 100 MIL HAB.",
                "value": _decimal_br(por_100k) if por_100k is not None else None,
                "caption": "Unidades do SUS em relação à população residente",
                "source_label": "CNES / IBGE",
                "tone": "blue",
            },
            {
                "key": "sus_beds",
                "label": "LEITOS HOSPITALARES SUS",
                "value": leitos_valor,
                "caption": leitos_caption,
                "source_label": "DEMAS",
                "tone": "amber",
            },
        ],
        "meta": {
            "source": SOURCE_LABEL,
            "fetched_at": agora.isoformat(),
            "is_estimate": False,
            "is_stale": unidades_res is None or populacao is None or leitos is None,
        },
    }
    if persistir:
        _agendar_backup_se_necessario(city_ibge, uf_cidade, painel)
    return painel
