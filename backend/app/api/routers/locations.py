import httpx
from fastapi import APIRouter, HTTPException, Query
from app.integrations.ibge import IbgeConector
from app.integrations.geocoding import localizacao_por_consulta, municipio_por_coordenadas

router = APIRouter()

@router.get("/states")
async def list_states():
    async with IbgeConector() as ibge:
        return await ibge.listar_estados()

@router.get("/states/{uf}/cities")
async def list_cities(uf: str):
    async with IbgeConector() as ibge:
        return await ibge.listar_municipios(uf)

@router.get("/resolve")
async def resolve_location(lat: float, lng: float):
    """
    Resolve coordenadas GPS para município (ibgeCode, uf, cityName).
    Usado quando o usuário clica em 'Usar GPS' na HomePage.
    
    Issue #76: Bug GPS não atualiza ibgeCode/uf/cityName
    """
    result = await municipio_por_coordenadas(lat, lng)
    if not result:
        raise HTTPException(
            status_code=404, 
            detail="Município não encontrado para as coordenadas fornecidas"
        )
    
    return {
        "ibgeCode": result["ibge_code"],  # ✅ Corrigido
        "uf": result["uf"],
        "cityName": result["name"]        # ✅ Corrigido
    }


@router.get("/geocode")
async def geocode_location(
    q: str = Query(..., min_length=2, max_length=120, description="CEP (ex.: 72600-000) ou bairro/endereço"),
):
    """Resolve CEP ou bairro/endereço para coordenadas + município IBGE."""
    try:
        return await localizacao_por_consulta(q)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Não foi possível consultar o serviço de localização no momento.",
        ) from exc