"""Testes do backup persistente do conteúdo de doenças (Issue #44)."""

import asyncio
from datetime import datetime, timezone

import pytest

from app.database import condition_backup
from app.data.doencas_az import TOPICOS
from app.integrations import doencas


class BancoFalso:
    def __init__(self, armazenamento):
        self.armazenamento = armazenamento

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, parametros):
        if "INSERT INTO condition_content_backup" in sql:
            slug, content, source_url = parametros
            # psycopg recebe Jsonb(obj) no INSERT; ao ler JSONB, devolve dict.
            content = getattr(content, "obj", content)
            self.armazenamento[slug] = {
                "content": content,
                "source_url": source_url,
                "fetched_at": datetime.now(timezone.utc),
            }
            return self
        if "SELECT content, source_url, fetched_at" in sql:
            self.row = self.armazenamento.get(parametros[0])
            return self
        raise AssertionError(f"SQL inesperado no teste: {sql}")

    def fetchone(self):
        if self.row is None:
            return None
        return (
            self.row["content"],
            self.row["source_url"],
            self.row["fetched_at"],
        )


def test_salva_e_recupera_conteudo_com_banco_simulado(monkeypatch):
    armazenamento = {}
    monkeypatch.setattr(
        condition_backup,
        "conectar_banco",
        lambda: BancoFalso(armazenamento),
    )
    conteudo = {
        "main_symptoms": ["Febre"],
        "prevention": ["Eliminar água parada"],
        "treatment": ["Procurar atendimento de saúde"],
        "summary": "Resumo oficial",
        "image_url": None,
    }

    condition_backup.salvar_conteudo(
        "dengue", conteudo, "https://www.gov.br/saude/dengue"
    )
    recuperado = condition_backup.obter_conteudo("dengue")

    assert recuperado is not None
    assert recuperado["content"] == conteudo
    assert recuperado["source_url"] == "https://www.gov.br/saude/dengue"
    assert recuperado["fetched_at"] is not None


def test_salvar_atualiza_registro_existente_upsert(monkeypatch):
    armazenamento = {}
    monkeypatch.setattr(
        condition_backup,
        "conectar_banco",
        lambda: BancoFalso(armazenamento),
    )

    condition_backup.salvar_conteudo("dengue", {"summary": "Antigo"}, "url-antiga")
    condition_backup.salvar_conteudo("dengue", {"summary": "Novo"}, "url-nova")

    assert len(armazenamento) == 1
    assert condition_backup.obter_conteudo("dengue")["content"] == {"summary": "Novo"}


def test_banco_indisponivel_nao_esconde_excecao_do_modulo_de_backup(monkeypatch):
    def banco_indisponivel():
        raise RuntimeError("PostgreSQL indisponível")

    monkeypatch.setattr(condition_backup, "conectar_banco", banco_indisponivel)

    with pytest.raises(RuntimeError, match="PostgreSQL indisponível"):
        condition_backup.salvar_conteudo("dengue", {"summary": "x"}, "url")
    with pytest.raises(RuntimeError, match="PostgreSQL indisponível"):
        condition_backup.obter_conteudo("dengue")


def test_conteudo_da_pagina_recupera_backup_quando_gov_br_falha(monkeypatch):
    topico = next(t for t in TOPICOS if t.nome == "Dengue")
    backup = {
        "content": {
            "main_symptoms": ["Febre alta"],
            "prevention": ["Eliminar água parada"],
            "treatment": ["Hidratação"],
            "summary": "Conteúdo salvo anteriormente",
            "image_url": None,
        },
        "source_url": "https://www.gov.br/saude/dengue",
        "fetched_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
    }

    async def gov_br_falha(_topico):
        raise doencas.httpx.ConnectError("gov.br indisponível")

    monkeypatch.setattr(doencas, "_baixar_pagina", gov_br_falha)
    monkeypatch.setattr(doencas, "obter_conteudo", lambda slug: backup)

    pagina = asyncio.run(doencas.conteudo_da_pagina(topico))

    assert pagina["main_symptoms"] == ["Febre alta"]
    assert pagina["_backup_fetched_at"] == "2026-01-02T00:00:00+00:00"


def test_banco_indisponivel_e_gov_br_fora_do_ar_retorna_none(monkeypatch):
    topico = next(t for t in TOPICOS if t.nome == "Dengue")

    async def gov_br_falha(_topico):
        raise doencas.httpx.ConnectError("gov.br indisponível")

    def banco_falha(_slug):
        raise RuntimeError("PostgreSQL indisponível")

    monkeypatch.setattr(doencas, "_baixar_pagina", gov_br_falha)
    monkeypatch.setattr(doencas, "obter_conteudo", banco_falha)

    assert asyncio.run(doencas.conteudo_da_pagina(topico)) is None


def test_baixar_pagina_salva_backup_apos_resposta_oficial(monkeypatch):
    topico = next(t for t in TOPICOS if t.nome == "Dengue")
    chamadas = []

    class RespostaFalsa:
        text = "<html><body><main><h2>Sintomas</h2><p>Febre alta.</p></main></body></html>"

        def raise_for_status(self):
            return None

    class ClienteFalso:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url):
            chamadas.append(("get", url))
            return RespostaFalsa()

    monkeypatch.setattr(doencas.httpx, "AsyncClient", lambda **kwargs: ClienteFalso())
    monkeypatch.setattr(
        doencas,
        "salvar_conteudo",
        lambda slug, conteudo, source_url: chamadas.append(
            ("save", slug, conteudo, source_url)
        ),
    )
    doencas._pagina_cache.clear()

    pagina = asyncio.run(doencas._baixar_pagina(topico))

    assert pagina["main_symptoms"] == ["Febre alta."]
    assert chamadas[0][0] == "get"
    assert chamadas[1][0] == "save"
    assert chamadas[1][1] == doencas._id(topico)
