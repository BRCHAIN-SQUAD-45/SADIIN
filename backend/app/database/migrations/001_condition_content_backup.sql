-- Guarda a última versão conhecida do conteúdo das páginas Saúde de A a Z.
CREATE TABLE IF NOT EXISTS condition_content_backup (
    slug TEXT PRIMARY KEY,
    content JSONB NOT NULL,
    source_url TEXT NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_condition_content_backup_fetched_at
    ON condition_content_backup (fetched_at);
