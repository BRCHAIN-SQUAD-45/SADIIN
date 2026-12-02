# Prompt FE10 — Mapa interativo e correção dos filtros de UBS (#17 e #65)

- **Responsável:** Marina Monalisa
- **Versão:** v1.0
- **Data:** 01/12/2026
- **Issues relacionadas:** #17 e #65
- **Branch:** fix/ubs-mapa-filtros-final

## Prompt utilizado (versão final)

> Corrija o mapa interativo de UBS e os filtros por estado, município e rede, utilizando dados reais e mantendo as funcionalidades já implementadas pela equipe.
>
> - Exibir a localização do usuário e identificar a UBS mais próxima.
> - Permitir o ajuste manual da localização no mapa, recalculando as unidades próximas após a confirmação.
> - Disponibilizar rotas a pé, de carro e de transporte público pelo Google Maps, utilizando a localização selecionada como origem.
> - Permitir a aproximação e o afastamento do mapa com a rodinha do mouse.
> - Corrigir os filtros por estado, município e rede, mantendo a consistência entre a localização selecionada e as unidades apresentadas.
> - Preservar as informações das unidades de saúde e as alterações realizadas pelos demais integrantes.
> - Executar os testes automatizados e verificar o funcionamento das alterações diretamente no navegador.

## Histórico de evolução

Durante o desenvolvimento, foram encontrados problemas relacionados à localização, à exibição das unidades no mapa, à abertura das rotas e ao posicionamento dos elementos na tela. Os prompts foram refinados conforme os resultados dos testes, buscando corrigir cada problema sem comprometer as demais funcionalidades do portal.

Na etapa final, as correções foram integradas à versão atualizada do repositório, preservando as contribuições dos outros integrantes.

## Resultados da validação

- Localização real e ajuste manual funcionando.
- Identificação e recálculo das UBS próximas funcionando.
- Rotas a pé, de carro e de transporte público funcionando.
- Filtros por estado, município e rede funcionando.
- Layout do mapa corrigido.
- Build do frontend concluído com sucesso.
- 72 testes do frontend aprovados.
- 120 testes do backend aprovados.

Ao todo, foram aprovados 192 testes automatizados, sem falhas. Os avisos de dependências e tamanho dos arquivos gerados pelo build não impediram a execução do projeto, mas permanecem como pontos de atenção para a equipe.