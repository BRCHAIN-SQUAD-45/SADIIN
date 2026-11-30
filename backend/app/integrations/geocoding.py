import asyncio
import re
import time
import unicodedata

import httpx

from app.integrations.ibge import IbgeConector

NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
VIACEP_URL = "https://viacep.com.br/ws/{cep}/json/"
BRASILAPI_CEP_URL = "https://brasilapi.com.br/api/cep/v2/{cep}"
NOMINATIM_MIN_INTERVAL_SECONDS = 1.0
REVERSE_CACHE_TTL_SECONDS = 15 * 60
USER_AGENT = "SADIIN/1.0 (Brazilian public health information portal)"
_CEP_RE = re.compile(r"^\s*(\d{5})-?(\d{3})\s*$")
_request_lock = asyncio.Lock()
_next_request_at = 0.0
_reverse_cache: dict[tuple[float, float], tuple[float, dict[str, str]]] = {}
_search_cache: dict[str, tuple[float, dict[str, object]]] = {}


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    unaccented = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return " ".join(unaccented.casefold().split())


async def _reverse_lookup(lat: float, lng: float) -> dict:
    global _next_request_at
    async with _request_lock:
        wait_seconds = _next_request_at - time.monotonic()
        if wait_seconds > 0:
            await asyncio.sleep(wait_seconds)
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={
                "Accept": "application/json",
                "User-Agent": "SADIIN/1.0 (Brazilian public health information portal)",
            },
        ) as client:
            response = await client.get(
                NOMINATIM_URL,
                params={
                    "lat": lat,
                    "lon": lng,
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "zoom": 10,
                },
            )
            response.raise_for_status()
            _next_request_at = time.monotonic() + NOMINATIM_MIN_INTERVAL_SECONDS
            payload = response.json()
    address = payload.get("address") if isinstance(payload, dict) else None
    if not isinstance(address, dict):
        raise ValueError("A geocodificação não retornou o município da localização.")
    return address


async def municipio_por_coordenadas(lat: float, lng: float) -> dict[str, str]:
    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        raise ValueError("Coordenadas GPS inválidas.")

    cache_key = (round(lat, 3), round(lng, 3))
    now = time.monotonic()
    cached = _reverse_cache.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    address = await _reverse_lookup(lat, lng)
    state_name = address.get("state")
    if not state_name:
        raise ValueError("A geocodificação não identificou o estado.")

    async with IbgeConector() as ibge:
        states = await ibge.listar_estados()
        state = next(
            (item for item in states if _normalize(item["name"]) == _normalize(state_name)),
            None,
        )
        if state is None:
            raise ValueError("O estado retornado pela geocodificação não existe no IBGE.")
        cities = await ibge.listar_municipios(state["uf"])

    place_names = [
        address[key]
        for key in ("city", "town", "village", "municipality", "county")
        if isinstance(address.get(key), str) and address[key].strip()
    ]
    normalized_names = {_normalize(name) for name in place_names}
    city = next(
        (item for item in cities if _normalize(item["name"]) in normalized_names),
        None,
    )
    if city is None and len(cities) == 1:
        city = cities[0]
    if city is None:
        raise ValueError("Não foi possível associar o GPS a um município IBGE.")

    _reverse_cache[cache_key] = (now + REVERSE_CACHE_TTL_SECONDS, city)
    return city


async def _nominatim_search(query: str) -> dict | None:
    global _next_request_at
    async with _request_lock:
        wait_seconds = _next_request_at - time.monotonic()
        if wait_seconds > 0:
            await asyncio.sleep(wait_seconds)
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        ) as client:
            response = await client.get(
                NOMINATIM_SEARCH_URL,
                params={
                    "q": query,
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "countrycodes": "br",
                    "limit": 1,
                },
            )
            response.raise_for_status()
            _next_request_at = time.monotonic() + NOMINATIM_MIN_INTERVAL_SECONDS
            payload = response.json()
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload[0]
    return None


async def _consultar_viacep(cep: str) -> dict | None:
    async with httpx.AsyncClient(
        timeout=8.0,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
    ) as client:
        response = await client.get(VIACEP_URL.format(cep=cep))
        response.raise_for_status()
        data = response.json()
    if not isinstance(data, dict) or data.get("erro"):
        return None
    return data


async def _consultar_brasilapi_cep(cep: str) -> dict | None:
    async with httpx.AsyncClient(
        timeout=6.0,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
    ) as client:
        response = await client.get(BRASILAPI_CEP_URL.format(cep=cep))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
    return data if isinstance(data, dict) else None


def _extrair_coordenadas_brasilapi(data: dict | None) -> tuple[float, float] | None:
    if not data:
        return None
    coords = (data.get("location") or {}).get("coordinates") or {}
    lat = coords.get("latitude")
    lng = coords.get("longitude")
    if lat is None or lng is None:
        return None
    try:
        return float(lat), float(lng)
    except (TypeError, ValueError):
        return None


async def _resolver_cep(cep: str) -> dict[str, object]:
    viacep_data: dict | None = None
    brasilapi_data: dict | None = None
    viacep_error: httpx.HTTPError | None = None

    try:
        viacep_data = await _consultar_viacep(cep)
    except httpx.HTTPError as exc:
        viacep_error = exc

    if viacep_data is None:
        try:
            brasilapi_data = await _consultar_brasilapi_cep(cep)
        except httpx.HTTPError:
            brasilapi_data = None

    if viacep_data is None and brasilapi_data is None:
        if viacep_error is not None:
            raise viacep_error
        raise LookupError("CEP não encontrado.")

    ibge_code = (viacep_data or {}).get("ibge") or ""
    uf = ((viacep_data or {}).get("uf") or (brasilapi_data or {}).get("state") or "").strip().upper()
    city_name = (
        (viacep_data or {}).get("localidade") or (brasilapi_data or {}).get("city") or ""
    ).strip()
    neighborhood = (
        (viacep_data or {}).get("bairro") or (brasilapi_data or {}).get("neighborhood") or ""
    ).strip()
    street = (
        (viacep_data or {}).get("logradouro") or (brasilapi_data or {}).get("street") or ""
    ).strip()

    # Prioriza Nominatim com logradouro/bairro (BrasilAPI frequentemente retorna apenas o
    # centroide do município, ex.: Cruzeiro Velho para qualquer CEP do DF).
    coords: tuple[float, float] | None = None
    candidates: list[str] = []
    if street and neighborhood and city_name and uf:
        candidates.append(f"{street}, {neighborhood}, {city_name}, {uf}, Brasil")
    if neighborhood and city_name and uf:
        candidates.append(f"{neighborhood}, {city_name}, {uf}, Brasil")
    candidates.append(f"{cep[:5]}-{cep[5:]}, Brasil")
    if city_name and uf:
        candidates.append(f"{city_name}, {uf}, Brasil")

    for candidate in candidates:
        try:
            hit = await _nominatim_search(candidate)
        except httpx.HTTPError:
            hit = None
        if hit and hit.get("lat") and hit.get("lon"):
            coords = (float(hit["lat"]), float(hit["lon"]))
            break

    if coords is None:
        if brasilapi_data is None:
            try:
                brasilapi_data = await _consultar_brasilapi_cep(cep)
            except httpx.HTTPError:
                brasilapi_data = None
        coords = _extrair_coordenadas_brasilapi(brasilapi_data)

    if coords is None:
        raise LookupError("Não foi possível localizar as coordenadas para o CEP informado.")

    lat, lng = coords
    if not ibge_code or not city_name or not uf:
        resolved = await municipio_por_coordenadas(lat, lng)
        ibge_code = ibge_code or resolved["ibge_code"]
        uf = uf or resolved["uf"]
        city_name = city_name or resolved["name"]

    label = (
        f"{neighborhood}, {city_name} - {uf}"
        if neighborhood and _normalize(neighborhood) != _normalize(city_name)
        else f"{city_name}, {uf}"
    )
    return {
        "ibgeCode": str(ibge_code),
        "uf": uf,
        "cityName": city_name,
        "lat": lat,
        "lng": lng,
        "label": label,
    }


async def localizacao_por_consulta(query: str) -> dict[str, object]:
    """Resolve um CEP brasileiro ou endereço/bairro para município + coordenadas."""
    cleaned = query.strip()
    if len(cleaned) < 2:
        raise ValueError("Informe um CEP ou bairro/endereço válido.")

    cache_key = _normalize(cleaned)
    now = time.monotonic()
    cached = _search_cache.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    cep_match = _CEP_RE.match(cleaned)
    if cep_match:
        result = await _resolver_cep(f"{cep_match.group(1)}{cep_match.group(2)}")
        _search_cache[cache_key] = (now + REVERSE_CACHE_TTL_SECONDS, result)
        return result

    hit = await _nominatim_search(cleaned)
    if not hit or not hit.get("lat") or not hit.get("lon"):
        raise LookupError("Localização não encontrada. Tente informar um CEP ou bairro e cidade.")

    lat = float(hit["lat"])
    lng = float(hit["lon"])
    city = await municipio_por_coordenadas(lat, lng)
    address = hit.get("address") if isinstance(hit.get("address"), dict) else {}
    neighborhood = next(
        (
            address[key].strip()
            for key in ("suburb", "neighbourhood", "quarter", "city_district")
            if isinstance(address.get(key), str) and address[key].strip()
        ),
        "",
    )
    label = (
        f"{neighborhood}, {city['name']} - {city['uf']}"
        if neighborhood and _normalize(neighborhood) != _normalize(city["name"])
        else f"{city['name']}, {city['uf']}"
    )
    result: dict[str, object] = {
        "ibgeCode": city["ibge_code"],
        "uf": city["uf"],
        "cityName": city["name"],
        "lat": lat,
        "lng": lng,
        "label": label,
    }
    _search_cache[cache_key] = (now + REVERSE_CACHE_TTL_SECONDS, result)
    return result