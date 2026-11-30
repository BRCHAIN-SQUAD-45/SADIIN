# Prompt FE08 — Seção "Saúde em Dados" com Indicadores Regionais Reais na Home (#46)

- **Responsável:** Lia (`@LiaCost`)
- **Versão:** `v1.0`
- **Data:** 30/11/2026
- **Issue Relacionada:** [#46](https://github.com/BRCHAIN-SQUAD-45/SADIIN/issues/46) (branch `feat/saude-em-dados-home`)

---

## Prompt Utilizado (`v1.0`)

> Atualize a seção **"Saúde em Dados — O retrato da saúde no Brasil"** na Home (`frontend/`) para suportar o novo contrato de indicadores regionais reais (CNES + IBGE + DEMAS) que substitui a dependência do e-SUS APS:
>
> 1. **`frontend/src/api/schemas.ts` (`RegionalDashboardSchema`):**
>    - Suportar `value_label`, `delta_pct` opcional/nulo, `comparison_label` opcional/nulo, `series` opcional (padrão `[]`) e `reference_period` no `headline`.
>    - Suportar `value: string | null`, `trend_pct` opcional/nulo e `source_label` por card em `stats`.
>
> 2. **`frontend/src/pages/HomePage.tsx`:**
>    - Mostrar a cidade/UF selecionada no subtítulo da seção (`Indicadores públicos atualizados para {cityName} ({uf})`).
>    - Renderizar `value_label` (ou `delta_pct` quando houver), omitir `.mini-chart` quando `series` vier vazia, exibir fonte + período de referência + data de atualização, e mostrar `"Não informado"` quando algum card vier com `value: null`.
>    - Remover o botão inativo `"Explorar todos os indicadores"` (`aria-disabled="true"`).
>
> 3. **Mocks e testes (`meta.ts`, `handlers.ts`, `integration.test.tsx`):**
>    - Adicionar fixture realista de DF (`5300108`) no MSW com dados no formato CNES + IBGE + DEMAS e teste unitário validando `RegionalDashboardSchema` sem série temporal e com valor `null`.
>    - Validar com `format:check`, `typecheck`, `lint`, `vitest` e `build`.

---

## Histórico de Evolução

- **`v1.0`:** Evolução do schema `RegionalDashboardSchema`, atualização visual da seção "Saúde em Dados" na `HomePage.tsx` com remoção do botão inativo, cenário MSW dinâmico por UF/município e 1 novo teste em `integration.test.tsx` (70/70 testes Vitest passando, 0 erros/avisos de lint).
