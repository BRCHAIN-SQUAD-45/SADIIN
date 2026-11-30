# Prompt FE07 — Localização GPS, Busca por CEP/Bairro, Consistência Home ↔ UBS e Mapa (#76)

- **Responsável:** Lia (`@LiaCost`)
- **Versão:** `v1.1`
- **Data:** 30/11/2026
- **Issue Relacionada:** [#76](https://github.com/BRCHAIN-SQUAD-45/SADIIN/issues/76) (branch `fix/gps-location-bugs`)

---

## Prompt Utilizado (Versão Final `v1.1`)

> Corrija os bugs de localização, seleção de UBS próximas e mapa interativo na branch `fix/gps-location-bugs`:
>
> 1. **Geolocalização GPS (`useGeolocation.ts`, `Header.tsx`, `HomePage.tsx`, `locations.py`):**
>    - Usar `{ enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }` e expor `accuracy` em `GeoCoords`.
>    - Resolver coordenadas GPS via `GET /api/v1/locations/resolve` atualizando `ibgeCode`, `uf`, `cityName` e exibindo `${resolved.cityName}, ${resolved.uf}` no rótulo (e redirecionando `/unidades/:cnes` para `/unidades` ao trocar de cidade).
>    - Sincronizar `placeInput` na Home com `location.label` via `useEffect` e exibir aviso não-bloqueante quando `accuracy > 10 km` (geolocalização aproximada por IP em desktop), sugerindo informar o CEP.
>
> 2. **Busca por CEP ou Bairro/Endereço (`geocoding.py`, `locations.py`, `schemas.ts`, `endpoints.ts`, `Header.tsx`, `HomePage.tsx`):**
>    - Criar `GET /api/v1/locations/geocode?q=...` aceitando CEP brasileiro ou bairro/endereço.
>    - Para CEP, consultar **ViaCEP** (para `ibge`, logradouro, bairro, cidade e UF) e priorizar **Nominatim** com logradouro/bairro para coordenadas precisas (usando BrasilAPI apenas como fallback, pois retorna o centroide do município no DF).
>    - Ativar o campo de localização na seção "Perto de você" da Home e adicionar campo de CEP/bairro no seletor do `Header`.
>
> 3. **Consistência entre Home e aba de UBS (`ubs.py`, `endpoints.ts`, `UnitDetailPage.tsx`):**
>    - Alinhar `GET /ubs` com `GET /ubs/nearby`, usando a mesma base em cache do município (`buscar_todas_unidades_municipais`) e o mesmo critério de ordenação (UBS primeiro; por distância quando `lat`/`lng` são enviados; alfabético sem coordenadas).
>    - Passar `lat` e `lng` em `UnitDetailPage` quando presentes na localização selecionada.
>
> 4. **Mapa interativo sem pinos duplicados (`NearbyUnitsMap.tsx`):**
>    - Remover a camada antiga de 3 pinos estáticos (`pin-main`, `pin-second`, `pin-third`) sobrepostos ao mapa Leaflet, mantendo apenas os `<Marker>` reais com `title` e `alt` acessíveis.

---

## Histórico de Evolução

- **`v1.0`:** Correção do `/locations/resolve`, melhoria de precisão do GPS (`enableHighAccuracy: true`), alinhamento de `GET /ubs` com `GET /ubs/nearby` e primeira versão da busca por CEP usando BrasilAPI CEP v2 como prioridade.
- **`v1.1`:** Inversão da prioridade de geocodificação de CEP para Nominatim com logradouro/bairro do ViaCEP (`FE-F11`), evitando o centroide de Brasília (Cruzeiro Velho) retornado pela BrasilAPI, e remoção dos 3 pinos estáticos duplicados em `NearbyUnitsMap.tsx` (`FE-F12`). Cobertura com 4 novos testes em `backend/tests/test_geocoding.py` (76 testes `pytest` e 69 testes `vitest` passando).
