# SADIIN — BRchain Portal (Squad 45)

Portal web de saúde pública que reúne, em um só lugar, **informações oficiais do SUS** para cidadãos e gestores:
consulta de **medicamentos**, **doenças e sintomas**, **unidades de saúde (UBS) próximas** no mapa, **notícias do Ministério da Saúde** e **indicadores regionais** do município (rede SUS, população e leitos).

> Projeto do **Porto Digital** em parceria com a **BRchain**. Todo dado exibido vem de fonte pública oficial. Quando a fonte não tem a informação, o portal mostra "Não informado" ou "Dados ainda não disponíveis", e nunca um valor inventado.

---

## Sumário

1. [Funcionalidades](#funcionalidades)
2. [Fontes oficiais de dados](#fontes-oficiais-de-dados)
3. [Arquitetura](#arquitetura)
4. [Como rodar o projeto](#como-rodar-o-projeto)
5. [Testes e qualidade](#testes-e-qualidade)
6. [Estrutura de pastas](#estrutura-de-pastas)
7. [Divisão de responsabilidades do squad](#divisão-de-responsabilidades-do-squad)
8. [Engenharia de IA: prompts, falhas e custos](#engenharia-de-ia-prompts-falhas-e-custos)
9. [Limitações conhecidas](#limitações-conhecidas)

---

## Funcionalidades

| Área                   | O que o portal faz                                                                                                                                                                                                                 |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Busca global**       | Busca medicamentos, doenças e UBS ao mesmo tempo, tolerante a erros de digitação ("dprirona" → **"Você quis dizer Dipirona?"**)                                                                                                    |
| **Medicamentos**       | Catálogo da ANVISA com categorias, princípio ativo, apresentações por fabricante e link para a bula oficial                                                                                                                        |
| **Doenças e sintomas** | 100 doenças do "Saúde de A a Z" do Ministério da Saúde com **código CID-10 oficial**, sintomas, prevenção, tratamento e orientação de onde procurar atendimento (192/SAMU primeiro em emergências como AVC e infarto)              |
| **Unidades de saúde**  | UBS reais do CNES no mapa (Leaflet/OpenStreetMap), ordenadas por distância com o GPS, e ficha com endereço, telefone, turno e serviços                                                                                             |
| **Saúde em Dados**     | Painel "O retrato da saúde no Brasil" com dados reais da cidade escolhida: unidades SUS e UBS (CNES), unidades por 100 mil habitantes (CNES + IBGE Censo 2022) e leitos SUS (DEMAS). Fonte que falhar aparece como "Não informado" |
| **Notícias**           | Carrossel com as últimas notícias oficiais do Ministério da Saúde (gov.br), com foto e link                                                                                                                                        |
| **Acessibilidade**     | Alto contraste, fonte A / A+ / A++, link "Pular para o conteúdo" e navegação por teclado                                                                                                                                           |

---

## Fontes oficiais de dados

| Dado                                        | Fonte                                                                |
| ------------------------------------------- | -------------------------------------------------------------------- |
| Unidades de saúde, serviços e profissionais | **CNES / DATASUS** (API de Dados Abertos do Ministério da Saúde)     |
| Produção ambulatorial e hospitalar          | **SIA / SIH** (API de Dados Abertos do Ministério da Saúde)          |
| Medicamentos                                | **ANVISA**: consulta de medicamentos (dados abertos)                 |
| Doenças, sintomas, prevenção e tratamento   | **Saúde de A a Z**: gov.br/saude                                     |
| Códigos e capítulos de doenças              | **CID-10 / DATASUS** (tabelas oficiais em `backend/app/data/cid10/`) |
| Notícias                                    | **Ministério da Saúde**: feed oficial do gov.br/saude                |
| Estados e municípios                        | **IBGE**: API de localidades                                         |
| População dos municípios                    | **IBGE**: Censo Demográfico 2022 (agregado 4714)                     |
| Hospitais e leitos SUS                      | **DEMAS / Ministério da Saúde** (API de Dados Abertos)               |

---

## Arquitetura

```
┌─────────────────────────┐      /api/v1 (JSON)      ┌──────────────────────────┐
│  Front-end (React 18)   │ ───────────────────────▶ │  Back-end (FastAPI)      │
│  Vite + TypeScript      │                          │  Python 3.12+            │
│  React Query + Zod      │ ◀─────────────────────── │  cache em memória/disco  │
│  Leaflet + Recharts     │  respostas validadas     └────────────┬─────────────┘
└─────────────────────────┘  pelo contrato (Zod)                  │ httpx (async)
                                                                  ▼
                       CNES · SIA/SIH · ANVISA · gov.br/saude · IBGE · CID-10 · DEMAS
                       PostgreSQL 15 (carga/backup opcional)
```

- **Contrato da API:** [`frontend/docs/API_CONTRACT.md`](frontend/docs/API_CONTRACT.md). O front valida toda resposta com Zod (`frontend/src/api/schemas.ts`).
- **Integração front ↔ back:** [`frontend/docs/INTEGRATION_GUIDE.md`](frontend/docs/INTEGRATION_GUIDE.md).
- **Desempenho:** as fontes oficiais são lentas, por isso o back-end usa cache com TTL, consultas em paralelo, catálogo da ANVISA salvo em disco e um índice de busca montado uma vez por carga do catálogo. Ao subir, o servidor já carrega em segundo plano a ANVISA, as UBS e os leitos da cidade padrão.

---

## Como rodar o projeto

### Pré-requisitos

- **Python 3.12+**
- **Node.js 20+** e **npm 10+**
- _(Opcional)_ **PostgreSQL 15**, só para as rotas de inserção e backup. O portal funciona sem ele.

### 1. Back-end (FastAPI): terminal 1

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt     # Windows
# source .venv/bin/activate && pip install -r requirements.txt   # Linux/macOS
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

A API fica em http://localhost:8000. A documentação interativa das rotas fica em http://localhost:8000/docs.

### 2. Front-end (React): terminal 2

```bash
cd frontend
cp .env.example .env.local     # no Windows (cmd): copy .env.example .env.local
npm ci
npm run dev
```

Abra http://localhost:5173.

### Modo de dados do front (`frontend/.env.local`)

| `VITE_DATA_MODE` | Uso                                                                |
| ---------------- | ------------------------------------------------------------------ |
| `api`            | Usa o back-end real (padrão para demonstração)                     |
| `mock`           | Dados de demonstração no navegador (MSW), sem precisar do back-end |

### Variáveis do back-end (opcionais, `backend/.env`)

| Variável                   | Para quê                                                                                     |
| -------------------------- | -------------------------------------------------------------------------------------------- |
| `DATABASE_URL`             | PostgreSQL, só para inserção/backup. Ex.: `postgresql://usuario:senha@localhost:5432/sadiin` |
| `SADIIN_DEFAULT_CITY_IBGE` | Município padrão (padrão: `3550308`, São Paulo)                                              |
| `SADIIN_AQUECER_CACHES`    | `1` (padrão) carrega os caches ao subir o servidor; `0` desliga (usado nos testes)           |
| `SADIIN_CACHE_DIR`         | Pasta do cache em disco do catálogo da ANVISA (padrão: `backend/.cache`)                     |

> **Primeira execução:** na primeira vez, o back-end baixa o catálogo da ANVISA e as UBS do município, o que leva de 20 a 50 s. Os leitos do DEMAS de um estado grande podem levar mais de 40 s na primeira consulta; nesse caso o painel aparece sem os leitos e eles entram sozinhos na próxima visita. Depois disso as consultas ficam em cache e respondem em menos de 1 s.

---

## Testes e qualidade

```bash
# Back-end (as chamadas ao DATASUS/gov.br são simuladas: rodam sem internet)
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest

# Front-end
cd frontend
npm run typecheck && npm run lint && npm run format:check && npm test && npm run build

# Contrato ao vivo: valida cada rota do back-end real contra os schemas do front
npm run contract:live
```

Os workflows do GitHub Actions (`.github/workflows/frontend.yml` e `backend.yml`) rodam essas verificações em todo Pull Request.

**Fluxo de trabalho:** a `main` é protegida. Toda mudança entra por Pull Request a partir de uma branch própria (`feat/...`, `fix/...`), com ao menos 1 aprovação. A descrição usa `Closes #número` para o Kanban se atualizar sozinho.

---

## Estrutura de pastas

```
SADIIN/
├── backend/
│   ├── app/
│   │   ├── api/routers/      # rotas /api/v1 (ubs, medications, conditions, dashboard, locations, meta)
│   │   ├── integrations/     # conectores das fontes oficiais (CNES, SIA/SIH, ANVISA, gov.br, IBGE, CID-10, DEMAS)
│   │   ├── search/           # busca tolerante a erros e índice de busca
│   │   ├── data/             # catálogo de doenças e tabelas oficiais da CID-10
│   │   └── database/         # PostgreSQL (schema e conexão)
│   ├── tests/                # testes pytest
│   └── requirements*.txt
├── frontend/
│   ├── src/                  # páginas, componentes, chamadas à API (React + TypeScript)
│   ├── docs/                 # contrato da API e guia de integração
│   └── scripts/              # verificação de contrato ao vivo
├── docs/
│   ├── prompts/              # prompts versionados e registro de prompts que falharam
│   └── CUSTOS_IA.md          # consumo de tokens e custo de IA
└── .github/workflows/        # integração contínua (front e back)
```

---

## Divisão de responsabilidades do squad

| Papel                             | Integrante(s)                            | Principais entregas                                                                                                                                                                                                             |
| --------------------------------- | ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Líder / Tech Lead**             | Lia Costa                                | Arquitetura, contrato `/api/v1`, revisão de PRs, front-end completo (React), acessibilidade                                                                                                                                     |
| **Vice-líder / Gestão**           | Yasmin Espigolani                        | Organização do Kanban e das histórias de usuário, revisão e merge de PRs, apoio no banco de dados                                                                                                                               |
| **Front-end**                     | Lia Costa                                | Telas do protótipo, mapa Leaflet, gráficos, carrossel de notícias, filtros e acessibilidade                                                                                                                                     |
| **Back-end (conectores)**         | Lucas Paulo Farias, Marina Monalisa      | Conectores CNES e ANVISA, busca aproximada, filtros de UBS, mapa interativo                                                                                                                                                     |
| **Banco de dados**                | Sarah, Yaslly, Yasmin Espigolani, Áquila | Schema PostgreSQL, rotas de inserção e backup de dados de doenças                                                                                                                                                               |
| **Integração, QA e documentação** | Nícolas Oliveira de Freitas              | Integração front ↔ back, desempenho, notícias, catálogo de doenças oficiais, indicadores regionais (IBGE + DEMAS), busca global e "Você quis dizer?", testes automatizados, CI do back-end, revisão de PRs e documentação de IA |
| **Ponto focal com a empresa**     | Yasmin Espigolani                        | Alinhamento com os representantes da BRchain                                                                                                                                                                                    |

---

## Engenharia de IA: prompts, falhas e custos

- **Prompts versionados (item 1.4):** [`docs/prompts/`](docs/prompts/README.md)
- **Prompts que falharam (item 1.5):** [`docs/prompts/PROMPTS_FALHOS.md`](docs/prompts/PROMPTS_FALHOS.md)
- **Consumo de tokens e custo (item 2.2):** [`docs/CUSTOS_IA.md`](docs/CUSTOS_IA.md)

Ferramentas usadas no desenvolvimento: Claude Code, Gemini e ChatGPT. Todo código gerado com IA passou por revisão em Pull Request e por testes automatizados.

---

## Limitações conhecidas

- **Painel regional ("O retrato da saúde no Brasil"):** mostra rede SUS, população e leitos reais do município. Ainda não tem gráfico de variação, porque nenhuma dessas fontes publica série mensal comparável, e as bases de vigilância epidemiológica (casos de doenças) dependem da issue #55.
- **Leitos do DEMAS:** a API não informa o mês de cada registro, então o portal usa a competência mais recente publicada, sem data exata.
- **Movimento da UBS em tempo real, tempo de espera e modelo preditivo:** dependem da integração com o e-SUS APS (issues #48 e #49), que não tem API pública. Por isso aparecem como "Não informado".
- **Produção da UBS (SIA/SUS):** é publicada por mês, com alguns meses de atraso, e a API pública devolve um único procedimento por consulta. O número da ficha da UBS é parcial e vem marcado como "Dados parciais".
- **Fontes externas:** quando o DATASUS ou o gov.br estão fora do ar, o portal usa a última cópia em cache quando existe; senão, avisa que a informação está indisponível.
