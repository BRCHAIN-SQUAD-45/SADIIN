# DB01 — Backup persistente do conteúdo de doenças (Issue #44)

- **Data de registro:** 30/11/2026
- **Responsável:** contribuição da issue #44 — SADIIN / BRchain Portal
- **Status:** especificação registrada; execução e validação devem ser confirmadas no ambiente do projeto.
- **Escopo:** somente persistência e recuperação do conteúdo das páginas de doenças. Não alterar a interface da #42 nem o endpoint de pesquisa da #43.

## Prompt da demanda (texto original)

> Banco de Dados: Realize o backup de atualizações para quando as APIs estiverem indisponíveis.

## Prompt consolidado para implementação

> Implemente a sub-issue #44 do SADIIN para manter um backup persistente do conteúdo das páginas de doenças consultadas no gov.br. Trabalhe somente no backend relacionado ao conteúdo de doenças; não altere a interface da issue #42 nem o endpoint de pesquisa da issue #43. Armazene no PostgreSQL o conteúdo obtido com sucesso, incluindo identificador da doença, conteúdo estruturado e data/hora da captura. Integre a gravação após o download bem-sucedido em `_baixar_pagina` e, quando a fonte gov.br falhar em `conteudo_da_pagina`, recupere a última cópia válida por `obter_conteudo`. Como o driver psycopg é síncrono e as rotas são assíncronas, execute as operações de banco com `asyncio.to_thread` para não bloquear o event loop. Se o banco estiver indisponível, a consulta principal não deve ser derrubada: registre/trate a falha e mantenha o comportamento atual. Organize os arquivos dentro de `backend/app/database/`, `backend/app/database/migrations/`, `backend/app/integrations/` e `backend/tests/`; não crie cópias de `schema.sql` ou `connection.py` na raiz. Inclua testes com `conectar_banco` simulado para persistência, recuperação e indisponibilidade do banco. Não afirme que os testes passaram sem executá-los e registrar o resultado real.

## Critérios de aceite

- [ ] Conteúdo é salvo no PostgreSQL depois de uma leitura bem-sucedida da página oficial.
- [ ] Se a fonte oficial falhar, o sistema tenta recuperar a última versão salva.
- [ ] Falha no banco não derruba a consulta de doenças.
- [ ] Chamadas síncronas do psycopg são executadas fora do event loop com `asyncio.to_thread`.
- [ ] Migração e módulo ficam nos diretórios do backend já existentes.
- [ ] Testes cobrem gravação, recuperação e banco indisponível.
- [ ] Nenhum arquivo/contrato das issues #42 e #43 é alterado.

## Registro de resultado

O retorno de revisão recebido em 30/11/2026 identificou quatro lacunas na primeira entrega: arquivos enviados na raiz, ausência de chamada efetiva das funções de backup, arquivos de banco duplicados na raiz e ausência dos testes descritos. Também apontou que o acesso síncrono ao psycopg não deveria bloquear as rotas assíncronas. Esses pontos foram convertidos nos critérios de aceite acima. A implementação só deve ser considerada concluída após revisão do diff e execução dos testes no ambiente do repositório.
