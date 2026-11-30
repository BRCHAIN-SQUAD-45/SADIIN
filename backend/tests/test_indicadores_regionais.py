"""Issue #84: população (IBGE Censo 2022) e leitos SUS (DEMAS), sem acessar a internet."""

import asyncio

import httpx
import pytest

from app.integrations import indicadores_regionais as ir

IBGE_BRASILIA = [
    {
        "id": "93",
        "variavel": "População residente",
        "unidade": "Pessoas",
        "resultados": [
            {
                "classificacoes": [],
                "series": [
                    {
                        "localidade": {
                            "id": "5300108",
                            "nivel": {"id": "N6", "nome": "Município"},
                            "nome": "Brasília (DF)",
                        },
                        "serie": {"2022": "2817381"},
                    }
                ],
            }
        ],
    }
]


def _hospital(nome: str, ibge6: int | None, total, sus, municipio: str = "BRASILIA") -> dict:
    return {
        "nome_do_hospital": nome,
        "nome_da_razao_social_do_hospital": f"{nome} LTDA",
        "numero_do_cep_do_hospital": "70000000",
        "enderco_do_hospital": "RUA A",
        "numero_do_endereco_do_hospital": "1",
        "nome_do_municipio_onde_fica_o_hospital": municipio,
        "codigo_ibge_do_municipio": ibge6,
        "quantidade_total_de_leitos_do_hosptial": total,
        "quantidade_total_de_leitos_sus_do_hosptial": sus,
    }


def _base_demas(meses: int, hospitais_por_mes) -> list[dict]:
    """Série mensal em ordem cronológica, como o DEMAS publica (sem coluna de mês)."""
    linhas: list[dict] = []
    for mes in range(meses):
        linhas.extend(hospitais_por_mes(mes))
    return linhas


def _cliente(handler):
    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _servidor_demas(base: dict[str, list[dict]], chamadas: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        uf = request.url.params["uf"]
        limit = int(request.url.params["limit"])
        offset = int(request.url.params["offset"])
        if chamadas is not None:
            chamadas.append((uf, limit, offset))
        linhas = base.get(uf, [])
        return httpx.Response(200, json={"hospitais_leitos": linhas[offset : offset + limit]})

    return handler


@pytest.fixture(autouse=True)
def caches_limpos():
    ir._populacao_cache.clear()
    ir._leitos_uf_cache.clear()
    yield


# ---------------------------------------------------------------------------
# População
# ---------------------------------------------------------------------------


def test_populacao_sucesso_e_cache(monkeypatch):
    chamadas = []

    def handler(request: httpx.Request) -> httpx.Response:
        chamadas.append(str(request.url))
        assert request.url.params["localidades"] == "N6[5300108]"
        return httpx.Response(200, json=IBGE_BRASILIA)

    monkeypatch.setattr(ir, "_novo_cliente", _cliente(handler))

    primeira = asyncio.run(ir.buscar_populacao_municipio("5300108"))
    segunda = asyncio.run(ir.buscar_populacao_municipio("5300108"))

    assert primeira == {
        "ibge_code": "5300108",
        "name": "Brasília",
        "uf": "DF",
        "population": 2817381,
        "reference_year": 2022,
        "source": "IBGE - Censo Demográfico 2022",
    }
    assert segunda == primeira
    assert len(chamadas) == 1  # a segunda veio do cache


def test_populacao_falha_de_rede_devolve_none_e_nao_guarda_no_cache(monkeypatch):
    def fora_do_ar(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout", request=request)

    monkeypatch.setattr(ir, "_novo_cliente", _cliente(fora_do_ar))
    assert asyncio.run(ir.buscar_populacao_municipio("5300108")) is None

    monkeypatch.setattr(
        ir, "_novo_cliente", _cliente(lambda r: httpx.Response(200, json=IBGE_BRASILIA))
    )
    assert asyncio.run(ir.buscar_populacao_municipio("5300108"))["population"] == 2817381


def test_populacao_sem_valor_nao_inventa_numero(monkeypatch):
    sem_valor = [
        {
            "resultados": [
                {
                    "series": [
                        {
                            "localidade": {"id": "5300108", "nome": "Brasília (DF)"},
                            "serie": {"2022": "..."},
                        }
                    ]
                }
            ]
        }
    ]
    monkeypatch.setattr(
        ir, "_novo_cliente", _cliente(lambda r: httpx.Response(200, json=sem_valor))
    )
    assert asyncio.run(ir.buscar_populacao_municipio("5300108")) is None


def test_populacao_erro_http_devolve_none(monkeypatch):
    monkeypatch.setattr(ir, "_novo_cliente", _cliente(lambda r: httpx.Response(503)))
    assert asyncio.run(ir.buscar_populacao_municipio("3550308")) is None


def test_populacao_codigo_invalido():
    with pytest.raises(ValueError):
        asyncio.run(ir.buscar_populacao_municipio("123"))


# ---------------------------------------------------------------------------
# Leitos
# ---------------------------------------------------------------------------


def test_leitos_usa_so_a_competencia_mais_recente(monkeypatch):
    # 30 meses x 90 hospitais = 2.700 linhas; só o último mês conta.
    def mes(m: int) -> list[dict]:
        linhas = [_hospital(f"H{i}", 530010, 100, 10) for i in range(88)]
        ultimo = m == 29
        linhas.append(_hospital("HBDF", 530010, 500 if ultimo else 1, 300 if ultimo else 1))
        linhas.append(
            _hospital("SANTA CASA", 355030, 50, 20, municipio="SAO PAULO")
        )
        return linhas

    base = {"DF": _base_demas(30, mes)}
    monkeypatch.setattr(ir, "_novo_cliente", _cliente(_servidor_demas(base)))

    resultado = asyncio.run(ir.buscar_leitos_sus("df", "5300108"))

    assert resultado["uf"] == "DF"
    assert resultado["hospitals"] == 89
    assert resultado["beds_total"] == 88 * 100 + 500
    assert resultado["beds_sus"] == 88 * 10 + 300
    assert resultado["hospitals_without_bed_data"] == 0
    assert resultado["source"] == ir.DEMAS_LEITOS_SOURCE


def test_leitos_nao_baixa_a_base_inteira(monkeypatch):
    chamadas: list = []
    base = {"SP": _base_demas(60, lambda m: [_hospital(f"H{i}", 355030, 10, 5) for i in range(500)])}
    monkeypatch.setattr(ir, "_novo_cliente", _cliente(_servidor_demas(base, chamadas)))

    resultado = asyncio.run(ir.buscar_leitos_sus("SP", "3550308"))

    assert resultado["hospitals"] == 500
    assert resultado["beds_total"] == 5000
    paginas_grandes = [c for c in chamadas if c[1] == ir.DEMAS_PAGE_SIZE]
    # 30.000 linhas seriam 30 páginas; baixamos só o fim.
    assert len(paginas_grandes) <= 7


def test_leitos_uf_inteira_e_cache_por_uf(monkeypatch):
    chamadas: list = []
    base = {
        "SP": _base_demas(
            3,
            lambda m: [
                _hospital("A", 355030, 100, 60, municipio="SAO PAULO"),
                _hospital("B", 350950, 40, 40, municipio="CAMPINAS"),
            ],
        )
    }
    monkeypatch.setattr(ir, "_novo_cliente", _cliente(_servidor_demas(base, chamadas)))

    uf = asyncio.run(ir.buscar_leitos_sus("SP"))
    antes = len(chamadas)
    campinas = asyncio.run(ir.buscar_leitos_sus("SP", "3509502"))

    assert (uf["hospitals"], uf["beds_total"], uf["beds_sus"]) == (2, 140, 100)
    assert (campinas["hospitals"], campinas["beds_total"], campinas["beds_sus"]) == (1, 40, 40)
    assert len(chamadas) == antes  # mesmo cache da UF


def test_municipio_sem_leitos(monkeypatch):
    base = {"SP": _base_demas(2, lambda m: [_hospital("A", 355030, 100, 60)])}
    monkeypatch.setattr(ir, "_novo_cliente", _cliente(_servidor_demas(base)))

    resultado = asyncio.run(ir.buscar_leitos_sus("SP", "3500105"))  # Adamantina

    assert resultado["hospitals"] == 0
    assert resultado["beds_total"] == 0
    assert resultado["beds_sus"] == 0


def test_leitos_nulos_nao_viram_zero(monkeypatch):
    base = {
        "RJ": [
            _hospital("A", 330455, 100, None),
            _hospital("B", 330455, None, None),
        ]
    }
    monkeypatch.setattr(ir, "_novo_cliente", _cliente(_servidor_demas(base)))

    resultado = asyncio.run(ir.buscar_leitos_sus("RJ", "3304557"))

    assert resultado["hospitals"] == 2
    assert resultado["beds_total"] == 100  # soma só o que foi informado
    assert resultado["beds_sus"] is None  # nenhum hospital informou: não inventa 0
    assert resultado["hospitals_without_bed_data"] == 2


def test_leitos_falha_de_rede_devolve_none(monkeypatch):
    def fora_do_ar(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    monkeypatch.setattr(ir, "_novo_cliente", _cliente(fora_do_ar))
    assert asyncio.run(ir.buscar_leitos_sus("DF", "5300108")) is None


def test_leitos_resposta_inesperada_devolve_none(monkeypatch):
    monkeypatch.setattr(
        ir, "_novo_cliente", _cliente(lambda r: httpx.Response(200, json={"erro": "x"}))
    )
    assert asyncio.run(ir.buscar_leitos_sus("DF")) is None


def test_leitos_entrada_invalida():
    with pytest.raises(ValueError):
        asyncio.run(ir.buscar_leitos_sus("Distrito"))
    with pytest.raises(ValueError):
        asyncio.run(ir.buscar_leitos_sus("DF", "53"))


def test_ultima_competencia_pede_mais_linhas_quando_nao_acha_o_inicio_do_mes():
    linhas = [_hospital("A", 1, 1, 1), _hospital("B", 1, 1, 1)]
    assert ir.ultima_competencia(linhas, inicio_da_base=False) is None
    assert len(ir.ultima_competencia(linhas, inicio_da_base=True)) == 2
