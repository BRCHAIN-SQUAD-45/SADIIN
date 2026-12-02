# Migrações do banco de dados

Execute as migrações SQL uma vez em cada banco PostgreSQL do ambiente.

## Backup do conteúdo de doenças (Issue #44)

Execute o arquivo `001_condition_content_backup.sql` no banco configurado em
`DATABASE_URL`. A migração cria a tabela `condition_content_backup`, que mantém
um registro por doença (`slug`) e atualiza esse registro quando uma nova versão
da página oficial é obtida.

Exemplo usando `psql` a partir da pasta `backend/`:

```bash
psql "$DATABASE_URL" -f app/database/migrations/001_condition_content_backup.sql
```

A aplicação continua funcionando se o PostgreSQL estiver indisponível: a falha
ao gravar ou consultar o backup é registrada no log, sem derrubar a consulta
principal. Quando a fonte oficial falhar, o sistema usa o último conteúdo salvo,
se existir.
