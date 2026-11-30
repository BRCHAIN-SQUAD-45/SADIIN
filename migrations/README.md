# Migrações do banco de dados

## 001 - Backup persistente de doenças

Esta migração cria `condition_content_backup`, que mantém a última resposta válida obtida das páginas de doenças do Ministério da Saúde. O registro é identificado pelo `slug`; uma atualização substitui o conteúdo anterior, mantendo apenas a cópia mais recente de cada doença.

Execute uma vez no PostgreSQL utilizado pelo backend, a partir da raiz do repositório:

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f backend/app/database/migrations/001_condition_content_backup.sql
```

A variável `DATABASE_URL` deve apontar para o mesmo banco configurado no arquivo `backend/.env`.

Depois da migração, não é necessário preencher a tabela manualmente: o backend salva/atualiza o backup quando consegue consultar uma página oficial. Se a fonte oficial ficar indisponível, tenta recuperar a última cópia salva. Se ainda não houver cópia ou o próprio PostgreSQL estiver indisponível, o catálogo local CID-10 continua funcionando e o detalhe não inventa informações clínicas.
