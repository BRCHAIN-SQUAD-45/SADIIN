"""Persistência do último conteúdo válido das páginas de doenças.

O banco é usado como cache durável: uma falha de conexão com ele nunca deve impedir
que a consulta à fonte oficial seja apresentada ao usuário.
"""

import logging
from datetime import datetime, timezone

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.database.connection import conectar_banco

logger = logging.getLogger(__name__)


def salvar_conteudo(slug: str, conteudo: dict, source_url: str) -> bool:
    """Insere ou atualiza o backup de uma doença. Retorna False se o banco falhar."""
    try:
        with conectar_banco() as conexao:
            with conexao.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO condition_content_backup (slug, content, source_url, fetched_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (slug) DO UPDATE SET
                        content = EXCLUDED.content,
                        source_url = EXCLUDED.source_url,
                        fetched_at = EXCLUDED.fetched_at,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (slug, Jsonb(conteudo), source_url, datetime.now(timezone.utc), datetime.now(timezone.utc)),
                )
        return True
    except Exception as exc:  # backup é contingência; não pode derrubar a consulta principal
        logger.warning("Não foi possível salvar o backup da doença %s: %s", slug, exc)
        return False


def obter_conteudo(slug: str) -> dict | None:
    """Recupera o último conteúdo salvo para a doença, ou None se não houver backup."""
    try:
        with conectar_banco() as conexao:
            with conexao.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    """
                    SELECT content, source_url, fetched_at
                    FROM condition_content_backup
                    WHERE slug = %s
                    """,
                    (slug,),
                )
                registro = cursor.fetchone()
        if not registro:
            return None
        conteudo = registro["content"]
        if not isinstance(conteudo, dict):
            return None
        return {
            **conteudo,
            "_backup_fetched_at": registro["fetched_at"].isoformat()
            if registro["fetched_at"]
            else None,
            "_backup_source_url": registro["source_url"],
        }
    except Exception as exc:  # banco indisponível: mantém o comportamento anterior
        logger.warning("Não foi possível recuperar o backup da doença %s: %s", slug, exc)
        return None
