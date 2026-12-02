import logging
import os
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter

from app.api.responses import api_error
from app.integrations.cnes import CnesConector

router = APIRouter(tags=["Metadados e Localização"])
logger = logging.getLogger(__name__)
DEFAULT_CITY_IBGE = os.getenv("SADIIN_DEFAULT_CITY_IBGE", "3550308")

# Fontes oficiais que o portal consulta de fato. `/meta` conta a partir desta lista, então o
# número do topo da Home e a seção "Fontes de dados" nunca ficam diferentes.
FONTES_OFICIAIS = [
    {"id": "cnes", "name": "CNES", "subtitle": "Unidades, equipes e serviços (DATASUS)"},
    {"id": "sia-sih", "name": "SIA / SIH", "subtitle": "Produção ambulatorial e hospitalar"},
    {"id": "anvisa", "name": "ANVISA", "subtitle": "Catálogo de medicamentos"},
    {"id": "saude-a-z", "name": "Saúde de A a Z", "subtitle": "Doenças e sintomas (gov.br)"},
    {"id": "cid10", "name": "CID-10", "subtitle": "Códigos de doenças (DATASUS)"},
    {"id": "ministerio-saude", "name": "gov.br/saude", "subtitle": "Notícias do Ministério da Saúde"},
    {"id": "ibge", "name": "IBGE", "subtitle": "Municípios e população (Censo 2022)"},
    {"id": "demas", "name": "DEMAS", "subtitle": "Hospitais e leitos SUS"},
]

@router.get("/health")
async def healthcheck():
    return {"status": "ok"}

@router.get("/meta")
async def get_meta():
    try:
        async with CnesConector() as cnes:
            units = await cnes.buscar_unidades_por_municipio(
                DEFAULT_CITY_IBGE, tipo_unidade=2, limit=20
            )
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Falha ao consultar metadados CNES: %s", exc)
        return api_error(
            502,
            "UPSTREAM_UNAVAILABLE",
            "Não foi possível consultar a atualização do CNES.",
            "/meta",
        )

    update_dates = [unit["data_atualizacao"] for unit in units if unit.get("data_atualizacao")]
    latest_update = max(update_dates) if update_dates else None
    updated_at = (
        datetime.fromisoformat(latest_update).replace(tzinfo=timezone.utc).isoformat()
        if latest_update
        else None
    )
    return {
        "data_updated_at": updated_at,
        "establishments_count": None,
        "sources_count": len(FONTES_OFICIAIS),
    }

@router.get("/sources")
async def get_sources():
    return FONTES_OFICIAIS


@router.get("/")
async def api_root():
    return {"name": "SADIIN API", "status": "ok"}