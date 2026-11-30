"""População oficial (IBGE, Censo 2022) e leitos hospitalares (DEMAS) por município. Issue #84.

Alimentam os indicadores regionais da Home. As duas funções públicas nunca derrubam a
aplicação por causa da fonte externa: se o IBGE ou o DEMAS falharem, elas devolvem `None`
e quem chama mostra "Dados ainda não disponíveis".

Sobre o DEMAS (`/assistencia-a-saude/hospitais-e-leitos`):
- a API só filtra por `uf` e não traz a competência (mês) de cada linha;
- a base é uma série mensal (desde 2007) em ordem cronológica: cada mês repete a lista de
  hospitais da UF. São Paulo passa de 200 mil linhas.
Por isso não baixamos tudo. Descobrimos onde a base termina com consultas de 1 linha em
paralelo, baixamos só as últimas páginas e ficamos com o último bloco mensal: lendo de trás
para frente, o bloco acaba quando um hospital se repete.
"""

import asyncio
import logging
import re

import httpx

from app.integrations.cache import TTLCache

logger = logging.getLogger(__name__)

IBGE_POPULACAO_URL = (
    "https://servicodados.ibge.gov.br/api/v3/agregados/4714/periodos/2022/variaveis/93"
)
IBGE_POPULACAO_SOURCE = "IBGE - Censo Demográfico 2022"
POPULACAO_ANO_REFERENCIA = 2022

DEMAS_LEITOS_URL = "https://apidadosabertos.saude.gov.br/assistencia-a-saude/hospitais-e-leitos"
DEMAS_LEITOS_SOURCE = "Ministério da Saúde - DEMAS (Hospitais e Leitos)"

DEMAS_PAGE_SIZE = 1000
DEMAS_PROBES_PARALELOS = 12
DEMAS_MAX_CONCORRENCIA = 8
# Maior offset testado na primeira rodada (1000 * 2^10 ≈ 1 milhão de linhas por UF).
DEMAS_MAX_EXPOENTE = 10
DEMAS_TIMEOUT = httpx.Timeout(60.0, connect=15.0)

_populacao_cache: TTLCache[dict] = TTLCache(ttl_seconds=24 * 3600, max_entries=6000)
_leitos_uf_cache: TTLCache[list[dict]] = TTLCache(ttl_seconds=6 * 3600, max_entries=64)

_HEADERS = {"Accept": "application/json", "User-Agent": "SADIIN/1.0"}
_NOME_COM_UF = re.compile(r"^(?P<nome>.+?)\s*\((?P<uf>[A-Z]{2})\)$")


def _novo_cliente() -> httpx.AsyncClient:
    """Isolado para os testes trocarem por um cliente com transporte simulado."""
    return httpx.AsyncClient(timeout=DEMAS_TIMEOUT, headers=_HEADERS)


def _validar_codigo_ibge(city_ibge: str) -> str:
    code = str(city_ibge).strip()
    if not code.isdigit() or len(code) != 7:
        raise ValueError("O código IBGE do município deve ter sete dígitos.")
    return code


def _validar_uf(uf: str) -> str:
    code = str(uf).strip().upper()
    if len(code) != 2 or not code.isalpha():
        raise ValueError("A UF deve conter duas letras.")
    return code


# ---------------------------------------------------------------------------
# População (IBGE, Censo 2022)
# ---------------------------------------------------------------------------


def _parse_populacao(payload: object, code: str) -> dict:
    try:
        serie = payload[0]["resultados"][0]["series"][0]  # type: ignore[index]
        localidade = serie["localidade"]
        valor = serie["serie"][str(POPULACAO_ANO_REFERENCIA)]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"Município {code} sem população no Censo 2022.") from exc

    if str(localidade.get("id")) != code:
        raise ValueError(f"O IBGE respondeu outro município para o código {code}.")
    # O SIDRA usa "-", "..." ou "X" quando não há valor: nesse caso não inventamos número.
    if not str(valor).isdigit():
        raise ValueError(f"População do município {code} não informada pelo IBGE.")

    nome_completo = str(localidade.get("nome") or "").strip()
    match = _NOME_COM_UF.match(nome_completo)
    return {
        "ibge_code": code,
        "name": match.group("nome") if match else nome_completo,
        "uf": match.group("uf") if match else None,
        "population": int(valor),
        "reference_year": POPULACAO_ANO_REFERENCIA,
        "source": IBGE_POPULACAO_SOURCE,
    }


async def _baixar_populacao(code: str) -> dict:
    async with _novo_cliente() as client:
        response = await client.get(IBGE_POPULACAO_URL, params={"localidades": f"N6[{code}]"})
        response.raise_for_status()
        return _parse_populacao(response.json(), code)


async def buscar_populacao_municipio(city_ibge: str) -> dict | None:
    """População residente do município no Censo 2022.

    Devolve `{ibge_code, name, uf, population, reference_year, source}` ou `None` se o IBGE
    estiver fora do ar ou não tiver o dado. Código inválido gera `ValueError`.
    """
    code = _validar_codigo_ibge(city_ibge)
    try:
        return await _populacao_cache.get_or_load(code, lambda: _baixar_populacao(code))
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("População IBGE indisponível para %s: %s", code, exc)
        return None


# ---------------------------------------------------------------------------
# Leitos hospitalares (DEMAS)
# ---------------------------------------------------------------------------


async def _pagina_demas(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, uf: str, offset: int, limit: int
) -> list[dict]:
    async with sem:
        response = await client.get(
            DEMAS_LEITOS_URL, params={"uf": uf, "limit": limit, "offset": offset}
        )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("hospitais_leitos") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Resposta inesperada da API de hospitais e leitos.")
    return [row for row in rows if isinstance(row, dict)]


async def _existe_linha(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, uf: str, offset: int
) -> bool:
    return bool(await _pagina_demas(client, sem, uf, offset, 1))


async def _limites_do_fim(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, uf: str
) -> tuple[int, int]:
    """Intervalo (lo, hi) com uma linha em `lo` e nenhuma em `hi`, com hi - lo <= 4 páginas.

    Cada rodada testa vários offsets ao mesmo tempo, então são ~3 rodadas em vez de ~18
    consultas em sequência (offsets altos demoram alguns segundos cada no DEMAS).
    """
    offsets = [DEMAS_PAGE_SIZE * 2**k for k in range(DEMAS_MAX_EXPOENTE + 1)]
    existe = await asyncio.gather(*(_existe_linha(client, sem, uf, o) for o in offsets))
    if not existe[0]:
        return 0, DEMAS_PAGE_SIZE
    if all(existe):
        raise ValueError(f"Base de leitos da UF {uf} maior que o esperado.")
    hi_index = existe.index(False)
    lo, hi = offsets[hi_index - 1], offsets[hi_index]

    while hi - lo > 4 * DEMAS_PAGE_SIZE:
        passo = (hi - lo) / (DEMAS_PROBES_PARALELOS + 1)
        pontos = sorted({lo + int(passo * (i + 1)) for i in range(DEMAS_PROBES_PARALELOS)})
        resultados = await asyncio.gather(
            *(_existe_linha(client, sem, uf, p) for p in pontos)
        )
        novo_lo, novo_hi = lo, hi
        for ponto, tem in zip(pontos, resultados):
            if tem:
                novo_lo = ponto
            else:
                novo_hi = ponto
                break
        lo, hi = novo_lo, novo_hi
    return lo, hi


def _chave_hospital(row: dict) -> tuple:
    return (
        row.get("nome_do_hospital"),
        row.get("nome_da_razao_social_do_hospital"),
        row.get("numero_do_cep_do_hospital"),
        row.get("enderco_do_hospital"),
        row.get("numero_do_endereco_do_hospital"),
    )


def ultima_competencia(rows: list[dict], *, inicio_da_base: bool) -> list[dict] | None:
    """Último bloco mensal: lê de trás para frente até um hospital se repetir.

    Sem repetição, só dá para afirmar que temos o bloco inteiro se as linhas começam no
    início da base (offset 0); senão devolve `None` para buscar páginas anteriores.
    """
    vistos: set[tuple] = set()
    bloco: list[dict] = []
    for row in reversed(rows):
        chave = _chave_hospital(row)
        if chave in vistos:
            return bloco
        vistos.add(chave)
        bloco.append(row)
    return bloco if inicio_da_base else None


def _resumo_hospital(row: dict) -> dict:
    codigo = row.get("codigo_ibge_do_municipio")
    return {
        "city_ibge6": str(codigo).zfill(6) if codigo not in (None, "") else None,
        "city_name": str(row.get("nome_do_municipio_onde_fica_o_hospital") or "").strip(),
        "beds_total": row.get("quantidade_total_de_leitos_do_hosptial"),
        "beds_sus": row.get("quantidade_total_de_leitos_sus_do_hosptial"),
    }


async def _baixar_leitos_uf(uf: str) -> list[dict]:
    sem = asyncio.Semaphore(DEMAS_MAX_CONCORRENCIA)
    async with _novo_cliente() as client:
        lo, hi = await _limites_do_fim(client, sem, uf)
        fim = hi
        inicio = max(0, lo - 2 * DEMAS_PAGE_SIZE)
        rows: list[dict] = []
        while True:
            paginas = await asyncio.gather(
                *(
                    _pagina_demas(client, sem, uf, offset, DEMAS_PAGE_SIZE)
                    for offset in range(inicio, fim, DEMAS_PAGE_SIZE)
                )
            )
            rows = [row for pagina in paginas for row in pagina] + rows
            bloco = ultima_competencia(rows, inicio_da_base=inicio == 0)
            if bloco is not None:
                return [_resumo_hospital(row) for row in bloco]
            fim = inicio
            inicio = max(0, inicio - 2 * DEMAS_PAGE_SIZE)


def _somar(valores: list) -> int | None:
    """Soma ignorando nulos; se nenhum hospital informou o campo, devolve `None`."""
    informados = [v for v in valores if isinstance(v, (int, float))]
    return int(sum(informados)) if informados else None


def agregar_leitos(hospitais: list[dict], uf: str, city_ibge: str | None) -> dict:
    if city_ibge:
        alvo = city_ibge[:6]
        hospitais = [h for h in hospitais if h["city_ibge6"] == alvo]
    total = [h["beds_total"] for h in hospitais]
    sus = [h["beds_sus"] for h in hospitais]
    return {
        "uf": uf,
        "city_ibge": city_ibge,
        "hospitals": len(hospitais),
        # Município sem hospital na base: 0 leitos é o dado oficial, não uma estimativa.
        "beds_total": _somar(total) if hospitais else 0,
        "beds_sus": _somar(sus) if hospitais else 0,
        "hospitals_without_bed_data": sum(
            1 for h in hospitais if h["beds_total"] is None or h["beds_sus"] is None
        ),
        "reference": "Competência mais recente publicada pelo DEMAS",
        "source": DEMAS_LEITOS_SOURCE,
    }


async def buscar_leitos_sus(uf: str, city_ibge: str | None = None) -> dict | None:
    """Leitos existentes e leitos SUS da UF (ou só do município, se `city_ibge` vier).

    Usa a competência mais recente do DEMAS, com cache de 6 h por UF. Devolve `None` se a
    fonte falhar. Entrada inválida gera `ValueError`.
    """
    code_uf = _validar_uf(uf)
    city = _validar_codigo_ibge(city_ibge) if city_ibge else None
    try:
        hospitais = await _leitos_uf_cache.get_or_load(
            code_uf, lambda: _baixar_leitos_uf(code_uf)
        )
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Leitos DEMAS indisponíveis para %s: %s", code_uf, exc)
        return None
    return agregar_leitos(hospitais, code_uf, city)
