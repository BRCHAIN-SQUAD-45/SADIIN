import asyncio
import logging
import os
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.api.responses import api_error, source_unavailable
from app.integrations.cache import TTLCache
from app.integrations.cnes import CnesConector
from app.integrations.cnes_resources import (
    CACHE_TTL_SECONDS,
    buscar_producao_cnes,
    buscar_recurso_cnes,
    buscar_recurso_cnes_com_competencia,
    formatar_competencia,
    metadados_cnes_recursos,
)
from app.integrations.demas import buscar_servicos_cnes
from app.integrations.geocoding import municipio_por_coordenadas
from app.integrations.ibge import IbgeConector
from app.integrations.units import (
    CNES_PAGE_LIMIT,
    CNES_SOURCE,
    buscar_todas_unidades_municipais,
    distancia_metros,
    eh_unidade_basica,
    metadados_cnes,
    nome_unidade,
    unidade_endereco,
    unidade_resumo,
    unidade_tipo,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Unidades de saúde"])

DEFAULT_CITY_IBGE = os.getenv("SADIIN_DEFAULT_CITY_IBGE", "3550308")
_unit_detail_cache: TTLCache[tuple[dict, dict]] = TTLCache(CACHE_TTL_SECONDS)


@router.get("")
async def list_units(
    q: str | None = None,
    city_ibge: str | None = Query(None, min_length=7, max_length=7, pattern=r"^\d{7}$"),
    lat: float | None = Query(None, ge=-90, le=90),
    lng: float | None = Query(None, ge=-180, le=180),
    page: int = Query(1, ge=1),
    page_size: int = Query(CNES_PAGE_LIMIT, ge=1, le=CNES_PAGE_LIMIT),
):
    if (lat is None) != (lng is None):
        return api_error(422, "VALIDATION_ERROR", "Informe latitude e longitude juntas.", "/ubs")
    if lat is not None and lng is not None and city_ibge is None:
        try:
            city_ibge = (await municipio_por_coordenadas(lat, lng))["ibge_code"]
        except httpx.HTTPError as exc:
            logger.warning("Falha na geocodificação GPS da lista de UBS: %s", exc)
            return api_error(
                502,
                "UPSTREAM_UNAVAILABLE",
                "Não foi possível identificar o município da localização atual.",
                "/ubs",
            )
        except ValueError:
            return api_error(
                422,
                "LOCATION_NOT_RESOLVED",
                "Não foi possível associar sua localização a um município do IBGE.",
                "/ubs",
            )

    offset = (page - 1) * page_size
    try:
        city, units = await buscar_todas_unidades_municipais(city_ibge or DEFAULT_CITY_IBGE)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha na consulta de estabelecimentos CNES: %s", exc)
        return api_error(502, "UPSTREAM_UNAVAILABLE", "Não foi possível consultar os estabelecimentos no CNES.", "/ubs")

    if q:
        needle = q.strip().casefold()
        units = [
            unit
            for unit in units
            if needle in str(unit.get("nome_fantasia") or "").casefold()
            or needle in str(unit.get("razao_social") or "").casefold()
            or needle in unidade_endereco(unit).casefold()
        ]
    # Unidades básicas (UBS/AMA/USF) primeiro; com GPS, por distância; sem GPS, ordem alfabética
    # (mesma base e critério do GET /ubs/nearby para consistência entre Home e aba de UBS).
    ranked = []
    for unit in units:
        summary = unidade_resumo(unit, city)
        if summary is None:
            continue
        if lat is not None and lng is not None:
            summary["distance_m"] = distancia_metros(lat, lng, summary["lat"], summary["lng"])
        ranked.append((not eh_unidade_basica(unit), summary))
    ranked.sort(
        key=lambda item: (
            item[0],
            item[1].get("distance_m", float("inf")),
            item[1]["name"].casefold(),
        )
    )
    summaries = [summary for _, summary in ranked]
    return {
        "items": summaries[offset : offset + page_size],
        "page": page,
        "page_size": page_size,
        "total": len(summaries),
        "meta": metadados_cnes(),
    }


@router.get("/nearby")
async def get_nearby_units(
    lat: float | None = None,
    lng: float | None = None,
    radius_km: float = Query(10.0, gt=0, le=100),
    city_ibge: str | None = Query(None, min_length=7, max_length=7, pattern=r"^\d{7}$"),
):
    if (lat is None) != (lng is None):
        return api_error(422, "VALIDATION_ERROR", "Informe latitude e longitude juntas.", "/ubs/nearby")
    if lat is not None and lng is not None and city_ibge is None:
        try:
            gps_city = await municipio_por_coordenadas(lat, lng)
            city_ibge = gps_city["ibge_code"]
        except httpx.HTTPError as exc:
            logger.warning("Falha na geocodificação reversa do GPS: %s", exc)
            return api_error(
                502,
                "UPSTREAM_UNAVAILABLE",
                "Não foi possível identificar o município da localização atual.",
                "/ubs/nearby",
            )
        except ValueError as exc:
            logger.info("Município não resolvido para a localização GPS: %s", exc)
            return api_error(
                422,
                "LOCATION_NOT_RESOLVED",
                "Não foi possível associar sua localização a um município do IBGE.",
                "/ubs/nearby",
            )
    try:
        city, units = await buscar_todas_unidades_municipais(city_ibge or DEFAULT_CITY_IBGE)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha na busca de unidades próximas no CNES: %s", exc)
        return api_error(502, "UPSTREAM_UNAVAILABLE", "Não foi possível consultar unidades no CNES.", "/ubs/nearby")

    ranked = []
    for unit in units:
        summary = unidade_resumo(unit, city)
        if summary is None:
            continue
        if lat is not None and lng is not None:
            distance = distancia_metros(lat, lng, summary["lat"], summary["lng"])
            if distance > radius_km * 1000:
                continue
            summary["distance_m"] = distance
        ranked.append((not eh_unidade_basica(unit), summary))
    # Dentro do raio: unidades básicas (UBS/AMA/USF) primeiro, cada grupo por distância
    # (ou por nome, quando a busca é só pela cidade, sem GPS).
    ranked.sort(
        key=lambda item: (
            item[0],
            item[1].get("distance_m", float("inf")),
            item[1]["name"].casefold(),
        )
    )
    return [summary for _, summary in ranked[:6]]


async def _load_unit_with_city(cnes: str) -> tuple[dict, dict]:
    async with CnesConector() as cnes_api:
        unit = await cnes_api.buscar_unidade(cnes)
    async with IbgeConector() as ibge:
        city = await ibge.buscar_municipio_por_codigo_cnes(unit["id_municipio"], unit["id_uf"])
    return unit, city


@router.get("/{cnes}")
async def get_unit_detail(cnes: str):
    try:
        # Cadastro CNES + município IBGE mudam raramente: cache evita ~2-8 s a cada visita.
        unit, city = await _unit_detail_cache.get_or_load(
            cnes.strip(), lambda: _load_unit_with_city(cnes)
        )
    except httpx.HTTPStatusError as exc:
        status = 404 if exc.response.status_code == 404 else 502
        message = "Estabelecimento não encontrado no CNES." if status == 404 else "Falha ao consultar o CNES."
        return api_error(status, "NOT_FOUND" if status == 404 else "UPSTREAM_UNAVAILABLE", message, f"/ubs/{cnes}")
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("Falha ao carregar detalhe CNES %s: %s", cnes, exc)
        return api_error(502, "UPSTREAM_UNAVAILABLE", "Não foi possível carregar o estabelecimento no CNES.", f"/ubs/{cnes}")

    return {
        "cnes_code": unit["cnes"],
        "name": nome_unidade(unit),
        "address": unidade_endereco(unit),
        "city": city["name"],
        "uf": city["uf"],
        "lat": unit.get("latitude"),
        "lng": unit.get("longitude"),
        "is_open": None,
        "kind": unidade_tipo(unit.get("id_tipo_unidade")),
        "phone": unit.get("telefone"),
        "data_updated_at": _iso_datetime(unit.get("data_atualizacao")),
        "source_label": CNES_SOURCE,
        "turno_atendimento": unit.get("turno_atendimento"),
    }


def _iso_datetime(value: str | None) -> str:
    """Converte a data do CNES ("2026-02-27") para ISO-8601 com timezone, como pede o contrato.

    Sem data na fonte, usa o momento da consulta (a ficha foi lida do CNES agora).
    """
    if value:
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            logger.info("data_atualizacao CNES em formato inesperado: %r", value)
        else:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.isoformat()
    return datetime.now(timezone.utc).isoformat()


def _unavailable(endpoint: str, message: str) -> JSONResponse:
    return source_unavailable(endpoint, message)


@router.get("/{cnes}/metrics")
async def get_unit_metrics(cnes: str):
    try:
        production = await buscar_producao_cnes(cnes)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha ao consultar produção da unidade %s: %s", cnes, exc)
        return api_error(
            502,
            "UPSTREAM_UNAVAILABLE",
            "Não foi possível consultar a produção ambulatorial e hospitalar da unidade.",
            f"/ubs/{cnes}/metrics",
        )

    total = sum(int(float(row.get("qt_procedimento") or 0)) for row in production)
    by_competence: dict[int, int] = {}
    for row in production:
        competence = row.get("_competence")
        if isinstance(competence, int):
            by_competence[competence] = by_competence.get(competence, 0) + int(
                float(row.get("qt_procedimento") or 0)
            )
    # Último mês publicado e o anterior, POR DATA (antes usava o maior e o 2º maior valor do ano).
    meses = sorted(by_competence)
    ultimo = meses[-1] if meses else None
    current = by_competence[ultimo] if ultimo else 0
    previous = by_competence[meses[-2]] if len(meses) > 1 else None
    delta = ((current - previous) / previous * 100) if previous else 0
    return {
        "attendances_month": current,
        "attendances_delta_pct": round(delta, 1),
        # Mês de referência do SIA (publicado com ~5 meses de atraso) e aviso: a API pública
        # devolve 1 procedimento por consulta, então o número é parcial, não o total da UBS.
        "reference_month": f"{ultimo // 100:04d}-{ultimo % 100:02d}" if ultimo else None,
        "is_partial": True,
        # Sem fonte oficial para estes: null ("Não informado"), nunca valor inventado.
        "avg_wait_minutes": None,
        # "Movimento agora" exige dado em tempo real (e-SUS APS, issue #48). Antes era deduzido
        # da produção mensal parcial do SIA com limites arbitrários, o que não diz nada sobre hoje.
        "movement_level": None,
        "capacity_pct": None,
        "best_time_hint": "A produção oficial não informa o melhor horário de atendimento.",
        "registered_coverage": None,
        "meta": metadados_cnes_recursos(),
    }


@router.get("/{cnes}/services")
async def get_unit_services(cnes: str):
    try:
        return await buscar_servicos_cnes(cnes)
    except httpx.HTTPError as exc:
        logger.warning("Falha ao consultar serviços CNES %s: %s", cnes, exc)
        return api_error(
            502,
            "UPSTREAM_UNAVAILABLE",
            "Não foi possível consultar os serviços especializados no CNES.",
            f"/ubs/{cnes}/services",
        )
    except ValueError as exc:
        return api_error(422, "VALIDATION_ERROR", str(exc), f"/ubs/{cnes}/services")


@router.get("/{cnes}/staff")
async def get_unit_staff(cnes: str):
    try:
        competence, professionals = await buscar_recurso_cnes_com_competencia(cnes, "professionals")
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha ao consultar profissionais da unidade %s: %s", cnes, exc)
        return api_error(
            502,
            "UPSTREAM_UNAVAILABLE",
            "Não foi possível consultar os profissionais cadastrados no CNES.",
            f"/ubs/{cnes}/staff",
        )
    # Sem nenhuma competência publicada em 12 meses não há o que mostrar: 501 vira
    # "Dados ainda não disponíveis" no front, em vez de reference_date "" (quebrava o Zod).
    if competence is None:
        return _unavailable(
            f"/ubs/{cnes}/staff",
            "O CNES não publicou profissionais desta unidade nos últimos 12 meses.",
        )
    active = [
        row
        for row in professionals
        if str(row.get("st_atende_sus", "")).upper() == "SIM"
    ]
    teams = {str(row.get("co_ine")) for row in active if row.get("co_ine") not in (None, "-")}
    return {
        "professionals": len(active),
        "rooms": None,
        "esf_teams": len(teams),
        # Competência consultada, mesmo que nenhum profissional ativo atenda SUS nela.
        "reference_date": formatar_competencia(competence),
        "meta": metadados_cnes_recursos(),
    }


_MESES_CURTOS = (
    "Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"
)


@router.get("/{cnes}/attendance-history")
async def get_unit_attendance_history(cnes: str, days: int = Query(7, ge=1, le=90)):
    """Procedimentos registrados no SIA/SUS por mês (issues #20 e #21).

    O SIA só publica competências mensais, então cada item de `days` é um mês (o nome do
    campo vem do contrato original) e `daily_average` é a média por mês. Os números são
    parciais: a API pública devolve um procedimento por consulta.
    """
    try:
        production = await buscar_producao_cnes(cnes)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha ao consultar histórico da unidade %s: %s", cnes, exc)
        return api_error(
            502,
            "UPSTREAM_UNAVAILABLE",
            "Não foi possível consultar o histórico de produção da unidade.",
            f"/ubs/{cnes}/attendance-history",
        )

    totals: dict[int, int] = {}
    for row in production:
        competence = row.get("_competence")
        if isinstance(competence, int):
            totals[competence] = totals.get(competence, 0) + int(float(row.get("qt_procedimento") or 0))
    selected = sorted(totals.items())[-min(days, len(totals)) :]
    history = [
        {
            "date": f"{competence // 100:04d}-{competence % 100:02d}-01",
            # Rótulo curto do mês ("Nov/2026") para caber no eixo do gráfico.
            "weekday_label": f"{_MESES_CURTOS[competence % 100 - 1]}/{competence // 100}",
            "attendances": total,
        }
        for competence, total in selected
    ]
    total = sum(item["attendances"] for item in history)
    return {
        "days": history,
        "total": total,
        "daily_average": total / len(history) if history else 0,
        "meta": metadados_cnes_recursos(),
    }


@router.get("/{cnes}/resources")
async def get_unit_resources(cnes: str):
    try:
        establishments, services, professionals, equipment, beds = await asyncio.gather(
            buscar_recurso_cnes(cnes, "establishments"),
            buscar_recurso_cnes(cnes, "services"),
            buscar_recurso_cnes(cnes, "professionals"),
            buscar_recurso_cnes(cnes, "equipment"),
            buscar_recurso_cnes(cnes, "beds"),
        )
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha ao consultar recursos da unidade %s: %s", cnes, exc)
        return api_error(
            502,
            "UPSTREAM_UNAVAILABLE",
            "Não foi possível consultar os recursos cadastrados no CNES.",
            f"/ubs/{cnes}/resources",
        )
    return {
        "establishments": establishments,
        "services": services,
        "professionals": professionals,
        "equipment": equipment,
        "beds": beds,
        "meta": metadados_cnes_recursos(),
    }