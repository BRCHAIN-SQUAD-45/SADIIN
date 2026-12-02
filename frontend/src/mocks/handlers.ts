import { http } from 'msw';
import { api, errorResponse, okJson, withScenario } from './http';
import {
  buildAttendanceHistoryFixture,
  buildMockMeta,
  buildRegionalDashboardFixture,
  buildUnitMetricsFixture,
  buildUnitStaffFixture,
  citiesByStateFixture,
  conditionCategoriesFixture,
  conditionsFixture,
  evaluateMockSearchFallback,
  medicationCategoriesFixture,
  medicationsFixture,
  metaFixture,
  newsFixture,
  sourcesFixture,
  statesFixture,
  toUnitSummary,
  unitsFixture,
  unitServicesFixture,
} from './fixtures/meta';
import {
  cidadeMaisProxima,
  cidadePorCep,
  cidadePorIbge,
  cidadePorTexto,
  norm,
  termoParecido,
  unidadesDaCidade,
} from './demo';

/** Munic\u00edpio das UBS de demonstra\u00e7\u00e3o: c\u00f3digo IBGE, sen\u00e3o o GPS, sen\u00e3o S\u00e3o Paulo (padr\u00e3o). */
function cidadeDaConsulta(url: URL) {
  const ibge = url.searchParams.get('city_ibge');
  if (ibge) return cidadePorIbge(ibge);
  const lat = Number(url.searchParams.get('lat'));
  const lng = Number(url.searchParams.get('lng'));
  if (url.searchParams.has('lat') && Number.isFinite(lat) && Number.isFinite(lng)) {
    return cidadeMaisProxima(lat, lng);
  }
  return cidadePorIbge('3550308');
}

/**
 * Um handler por endpoint do contrato (seção 6.2), respondendo exatamente no formato dos schemas.
 */
export const handlers = [
  http.get(
    api('/meta'),
    withScenario(() => okJson(metaFixture)),
  ),

  http.get(api('/health'), () => okJson({ status: 'ok' })),

  http.get(
    api('/search'),
    withScenario(({ request }, { scenarios }) => {
      const url = new URL(request.url);
      const q = (url.searchParams.get('q') ?? '').trim();
      const type = url.searchParams.get('type') ?? 'all';
      const meta = buildMockMeta({
        isEstimate: scenarios.has('estimate'),
        isStale: scenarios.has('stale'),
      });

      if (scenarios.has('empty') || !q) {
        return okJson({
          query: q,
          intent: 'unknown' as const,
          confidence: 0,
          fallback: null,
          results: { medications: [], conditions: [], units: [] },
          meta,
        });
      }

      const avaliacao = evaluateMockSearchFallback(q, type, scenarios.has('fallback'));
      const { fallback, confidence } = avaliacao;
      // Como o back-end real (#64/#99): sem trecho exato, tenta o nome mais parecido.
      const nomes = [
        ...(type === 'all' || type === 'medications' ? medicationsFixture.map((m) => m.name) : []),
        ...(type === 'all' || type === 'conditions'
          ? conditionsFixture.map((c) => c.popular_name)
          : []),
      ];
      const matchedTerm =
        avaliacao.matchedTerm ??
        (nomes.some((n) => norm(n).includes(norm(q))) ? undefined : termoParecido(q, nomes));

      if (fallback) {
        return okJson({
          query: q,
          matched_term: matchedTerm,
          intent: type === 'medications' ? ('medication' as const) : ('condition' as const),
          confidence,
          fallback,
          suggested_categories:
            fallback.code === 'SYMPTOM_ON_MEDICATION_SEARCH'
              ? medicationCategoriesFixture.slice(0, 2)
              : undefined,
          results: { medications: [], conditions: [], units: [] },
          meta,
        });
      }

      const needle = norm(matchedTerm ?? q);
      const medications =
        type === 'all' || type === 'medications'
          ? medicationsFixture.filter(
              (m) => norm(m.name).includes(needle) || norm(m.subtitle).includes(needle),
            )
          : [];
      const conditions =
        type === 'all' || type === 'conditions'
          ? conditionsFixture.filter(
              (c) =>
                norm(c.popular_name).includes(needle) ||
                norm(c.subtitle).includes(needle) ||
                c.main_symptoms.some((s) => norm(s).includes(needle)),
            )
          : [];
      const units =
        type === 'all' || type === 'units'
          ? unitsFixture
              .filter(
                (u) =>
                  norm(u.name).includes(needle) ||
                  norm(u.address).includes(needle) ||
                  needle.includes('ubs') ||
                  needle.includes('vacina'),
              )
              .map(toUnitSummary)
          : [];

      const totalFound = medications.length + conditions.length + units.length;
      if (totalFound === 0 && q.split(/\s+/).length >= 3) {
        return okJson({
          query: q,
          matched_term: matchedTerm,
          intent: 'condition' as const,
          confidence: 0.55,
          fallback: {
            code: 'LOW_CONFIDENCE' as const,
            message: 'Sintomas complexos. Procure uma unidade de saúde.',
          },
          results: { medications: [], conditions: [], units: [] },
          meta,
        });
      }

      const intent =
        medications.length > 0
          ? ('medication' as const)
          : conditions.length > 0
            ? ('condition' as const)
            : units.length > 0
              ? ('unit' as const)
              : ('unknown' as const);

      return okJson({
        query: q,
        matched_term: matchedTerm,
        intent,
        confidence,
        fallback: null,
        results: { medications, conditions, units },
        meta,
      });
    }),
  ),

  http.get(
    api('/medications/categories'),
    withScenario(() => okJson(medicationCategoriesFixture)),
  ),

  http.get(
    api('/medications'),
    withScenario(({ request }, { scenarios }) => {
      const url = new URL(request.url);
      const q = norm(url.searchParams.get('q') ?? '');
      const category = url.searchParams.get('category') ?? '';
      const page = Math.max(1, Number(url.searchParams.get('page') ?? 1));
      const pageSize = Math.max(1, Number(url.searchParams.get('page_size') ?? 20));

      const filtrar = (texto: string) =>
        medicationsFixture.filter((m) => {
          const byCat = !category || category === 'todos' || m.category_id === category;
          const byText = !texto || norm(m.name).includes(texto) || norm(m.subtitle).includes(texto);
          return byCat && byText;
        });
      let filtered = scenarios.has('empty') ? [] : filtrar(q);
      if (!scenarios.has('empty') && q && filtered.length === 0) {
        // Erro de digitação ("diprona"): usa o nome mais parecido, como o back-end real (#99).
        const parecido = termoParecido(
          q,
          medicationsFixture.map((m) => m.name),
        );
        if (parecido) filtered = filtrar(norm(parecido));
      }

      return okJson({
        items: filtered.slice((page - 1) * pageSize, page * pageSize),
        page,
        page_size: pageSize,
        total: filtered.length,
        meta: buildMockMeta({
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      });
    }),
  ),

  http.get(
    api('/medications/:id'),
    withScenario(({ params }) => {
      const item = medicationsFixture.find((m) => m.id === params.id);
      if (!item) return errorResponse(404, 'NOT_FOUND', 'Medicamento não encontrado.');
      return okJson({ ...item, meta: buildMockMeta() });
    }),
  ),

  http.get(
    api('/conditions/categories'),
    withScenario(() => okJson(conditionCategoriesFixture)),
  ),

  http.get(
    api('/conditions'),
    withScenario(({ request }, { scenarios }) => {
      const url = new URL(request.url);
      const q = norm(url.searchParams.get('q') ?? '');
      const category = url.searchParams.get('category') ?? '';
      const page = Math.max(1, Number(url.searchParams.get('page') ?? 1));
      const pageSize = Math.max(1, Number(url.searchParams.get('page_size') ?? 20));

      const filtered = scenarios.has('empty')
        ? []
        : conditionsFixture.filter((c) => {
            const byCat = !category || category === 'todos' || c.category_id === category;
            const byText =
              !q ||
              norm(c.popular_name).includes(q) ||
              norm(c.subtitle).includes(q) ||
              (c.cid10_code && norm(c.cid10_code).includes(q));
            return byCat && byText;
          });

      return okJson({
        items: filtered.slice((page - 1) * pageSize, page * pageSize),
        page,
        page_size: pageSize,
        total: filtered.length,
        meta: buildMockMeta({
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      });
    }),
  ),

  http.get(
    api('/conditions/:id'),
    withScenario(({ params }) => {
      const item = conditionsFixture.find((c) => c.id === params.id);
      if (!item) return errorResponse(404, 'NOT_FOUND', 'Condição de saúde não encontrada.');
      return okJson({ ...item, meta: buildMockMeta() });
    }),
  ),

  http.get(
    api('/ubs/nearby'),
    withScenario(({ request }, { scenarios }) => {
      if (scenarios.has('empty')) return okJson([]);
      // Só há UBS de demonstração em São Paulo: outra cidade recebe lista vazia, não UBS de SP (#100).
      const cidade = cidadeDaConsulta(new URL(request.url));
      return okJson(unidadesDaCidade(unitsFixture, cidade).map(toUnitSummary));
    }),
  ),

  http.get(
    api('/ubs'),
    withScenario(({ request }, { scenarios }) => {
      const url = new URL(request.url);
      const q = norm(url.searchParams.get('q') ?? '');
      const items = scenarios.has('empty')
        ? []
        : unidadesDaCidade(unitsFixture, cidadeDaConsulta(url))
            .filter((u) => !q || norm(u.name).includes(q) || norm(u.address).includes(q))
            .map(toUnitSummary);
      return okJson({
        items,
        page: 1,
        page_size: 20,
        total: items.length,
        meta: buildMockMeta({
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      });
    }),
  ),

  http.get(
    api('/ubs/:cnes'),
    withScenario(({ params }) => {
      const unit = unitsFixture.find((u) => u.cnes_code === params.cnes) ?? unitsFixture[0];
      if (!unit) return errorResponse(404, 'NOT_FOUND', 'Unidade de saúde não encontrada.');
      return okJson(unit);
    }),
  ),

  http.get(
    api('/ubs/:cnes/metrics'),
    withScenario(({ params }, { scenarios }) =>
      okJson(
        buildUnitMetricsFixture(String(params.cnes), {
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      ),
    ),
  ),

  http.get(
    api('/ubs/:cnes/attendance-history'),
    withScenario((_info, { scenarios }) =>
      okJson(
        buildAttendanceHistoryFixture({
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      ),
    ),
  ),

  http.get(
    api('/ubs/:cnes/services'),
    withScenario(({ request }, { scenarios }) => {
      if (scenarios.has('empty')) return okJson([]);
      const category = new URL(request.url).searchParams.get('category');
      const items =
        !category || category === 'Todos'
          ? unitServicesFixture
          : unitServicesFixture.filter((s) => s.category === category);
      return okJson(items);
    }),
  ),

  http.get(
    api('/ubs/:cnes/staff'),
    withScenario((_info, { scenarios }) =>
      okJson(
        buildUnitStaffFixture({
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      ),
    ),
  ),

  http.get(
    api('/locations/states'),
    withScenario(() => okJson(statesFixture)),
  ),

  http.get(
    api('/locations/geocode'),
    withScenario(({ request }) => {
      const q = new URL(request.url).searchParams.get('q') ?? '';
      const cidade = cidadePorCep(q) ?? cidadePorTexto(q);
      if (!cidade || cidade.lat === undefined || cidade.lng === undefined) {
        return errorResponse(
          404,
          'NOT_FOUND',
          'Nos dados de demonstração só há CEPs de SP, RJ, DF, MG e BA.',
        );
      }
      return okJson({
        ibgeCode: cidade.ibge_code,
        uf: cidade.uf,
        cityName: cidade.name,
        lat: cidade.lat,
        lng: cidade.lng,
        label: `${cidade.name} - ${cidade.uf}`,
      });
    }),
  ),

  http.get(
    api('/locations/resolve'),
    withScenario(({ request }) => {
      const url = new URL(request.url);
      const cidade = cidadeMaisProxima(
        Number(url.searchParams.get('lat')),
        Number(url.searchParams.get('lng')),
      );
      return okJson({ ibgeCode: cidade.ibge_code, uf: cidade.uf, cityName: cidade.name });
    }),
  ),

  http.get(
    api('/locations/states/:uf/cities'),
    withScenario(({ params }) => {
      const uf = String(params.uf ?? 'SP').toUpperCase();
      return okJson(citiesByStateFixture[uf] ?? citiesByStateFixture.SP!);
    }),
  ),

  http.get(
    api('/dashboard/regional'),
    withScenario(({ request }, { scenarios }) => {
      const url = new URL(request.url);
      return okJson(
        buildRegionalDashboardFixture({
          uf: url.searchParams.get('uf') ?? undefined,
          cityIbge: url.searchParams.get('city_ibge') ?? undefined,
          isEstimate: scenarios.has('estimate'),
          isStale: scenarios.has('stale'),
        }),
      );
    }),
  ),

  http.get(
    api('/news'),
    withScenario((_info, { scenarios }) => {
      if (scenarios.has('empty')) return okJson({ featured: null, items: [] });
      return okJson(newsFixture);
    }),
  ),

  http.get(
    api('/sources'),
    withScenario((_info, { scenarios }) =>
      scenarios.has('empty') ? okJson([]) : okJson(sourcesFixture),
    ),
  ),
];
