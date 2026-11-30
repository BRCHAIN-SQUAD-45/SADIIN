"""Persistência do último conteúdo oficial consultado para cada doença.

As funções são síncronas porque o driver psycopg é síncrono. Chamadores assíncronos
 devem executá-las com asyncio.to_thread para não bloquear o event loop.
"""

from typing import Any

from psycopg.types.json import Jsonb

from app.database.connection import conectar_banco


def salvar_conteudo(slug: str, conteudo: dict[str, Any], source_url: str) -> None:
    """Insere ou atualiza (upsert) o último conteúdo obtido da fonte oficial."""
    with conectar_banco() as conn:
        conn.execute(
            """
            INSERT INTO condition_content_backup (slug, content, source_url, fetched_at)
            VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (slug) DO UPDATE SET
                content = EXCLUDED.content,
                source_url = EXCLUDED.source_url,
                fetched_at = CURRENT_TIMESTAMP
            """,
            (slug, Jsonb(conteudo), source_url),
        )


def obter_conteudo(slug: str) -> dict[str, Any] | None:
    """Retorna o último conteúdo salvo ou None quando ainda não há backup."""
    with conectar_banco() as conn:
        row = conn.execute(
            """
            SELECT content, source_url, fetched_at
            FROM condition_content_backup
            WHERE slug = %s
            """,
            (slug,),
        ).fetchone()

    if row is None:
        return None

    # psycopg devolve JSONB como dict e timestamp como datetime.
    content, source_url, fetched_at = row
    return {
        "content": content,
        "source_url": source_url,
        "fetched_at": fetched_at,
    }
