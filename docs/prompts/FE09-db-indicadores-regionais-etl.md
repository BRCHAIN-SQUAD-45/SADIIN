# Prompt FE09 — Persistência, ETL e Fallback em PostgreSQL dos Indicadores Regionais (#87)

- **Responsável:** Lia (`@LiaCost`)
- **Versão:** `v1.1`
- **Data:** 30/11/2026
- **Issue Relacionada:** [#87](https://github.com/BRCHAIN-SQUAD-45/SADIIN/issues/87) (branch `feat/db-indicadores-regionais-87`)

---

## Prompt Utilizado (`v1.0`)

> Implemente a Issue #87 (Fase 2 — Banco de Dados, ETL e fallback dos indicadores regionais) no branch `feat/db-indicadores-regionais-87`:
>
> 1. **`backend/app/database/schema.sql`:**
>    - Adicionar tabelas `indicador_regional` (com `UNIQUE (codigo_ibge, indicador, periodo_referencia)` e coluna `payload JSONB` para snapshot completo) e `sincronizacao_fonte` (auditoria com status `SUCESSO`, `PARCIAL` ou `ERRO`).
> 2. **`backend/app/database/indicadores_backup.py`:**
>    - Implementar `salvar_painel_regional` (upsert com `psycopg.types.json.Jsonb` + indicadores individuais normalizados + registro em `sincronizacao_fonte`), `obter_painel_regional` e `registrar_sincronizacao`.
> 3. **`backend/app/integrations/painel_regional.py`:**
>    - Persistir snapshots via `asyncio.to_thread` quando a consulta ao vivo funcionar (sem derrubar a API caso `DATABASE_URL` não esteja configurada ou o banco falhe).
>    - Quando todas as 3 fontes externas falharem, recuperar o último backup do PostgreSQL marcando `meta.is_stale = true` e `meta.fetched_at` com a data real do backup (mantendo `503` apenas se não houver backup).
> 4. **`backend/app/database/etl_indicadores.py`:**
>    - Criar rotina CLI (`python -m app.database.etl_indicadores`, piloto DF `5300108`) para carga controlada e registro de erros em `sincronizacao_fonte`.
> 5. **`backend/tests/test_indicadores_backup.py`:**
>    - Adicionar testes `pytest` sem banco real cobrindo upsert com `Jsonb`, fallback `200 + is_stale`, `503` sem backup e ETL.

---

## Histórico de Evolução

- **`v1.0`:** Schema SQL, módulo de persistência/fallback com `Jsonb`, integração resiliente no `painel_regional.py`, rotina ETL CLI com piloto DF (`5300108`) e 5 novos testes `pytest` (**111/111** passando).
- **`v1.1`:** Revisão do PR #91: `connect_timeout=5` em `connection.py`, isolamento de `DATABASE_URL` no `conftest.py`, throttle de 6h em segundo plano (sem bloquear resposta) + bloqueio de sobrescrita por snapshot parcial (`is_stale=True`) e `COALESCE` contra `NULL`, histórico mensal `AAAA-MM`, `usar_backup=False` no ETL e mapeamento direto da UF pelo prefixo IBGE (**113/113** testes `pytest`).
