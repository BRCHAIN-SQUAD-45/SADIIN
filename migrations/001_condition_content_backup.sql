-- Backup persistente do conteúdo das páginas de doenças do Ministério da Saúde.
-- Execute este arquivo uma única vez em cada banco PostgreSQL do SADIIN.

CREATE TABLE IF NOT EXISTS condition_content_backup (
    slug VARCHAR(120) PRIMARY KEY,
    content JSONB NOT NULL,
    source_url TEXT NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_condition_content_backup_fetched_at
    ON condition_content_backup (fetched_at DESC);

COMMENT ON TABLE condition_content_backup IS
    'Última cópia válida do conteúdo de doenças obtido no Ministério da Saúde, usada como contingência quando a fonte estiver indisponível.';
