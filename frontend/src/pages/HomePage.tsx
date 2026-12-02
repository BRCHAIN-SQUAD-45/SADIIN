import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { z } from 'zod';
import type { SearchType } from '../api/types';
import { apiGet } from '../api/client';
import { geocodeLocation } from '../api/endpoints';
import { UnitRoutes } from '../components/map/UnitRoutes';
import { nearestBasicUnit } from '../components/map/unitRouteUtils';
import { NearbyUnitsMap } from '../components/map/NearbyUnitsMap';
import { DidYouMean } from '../components/search/DidYouMean';
import { foiCorrigido } from '../utils/busca';
import { Icon, isIconName } from '../components/ui/Icon';
import { EmptyState, ErrorState, ProvenanceTags, Skeleton } from '../components/ui/States';
import { useRegionalDashboard } from '../features/dashboard/useRegionalDashboard';
import { DEFAULT_LOCATION, useLocationSelection } from '../features/location/useLocation';
import { useMeta } from '../features/meta/useMeta';
import { useNews } from '../features/news/useNews';
import { useGlobalSearch } from '../features/search/useGlobalSearch';
import { useSources } from '../features/sources/useSources';
import { useNearbyUnits } from '../features/units/useNearbyUnits';
import { useDebounce } from '../hooks/useDebounce';
import { useGeolocation } from '../hooks/useGeolocation';
import {
  formatClosesAt,
  formatDistanceLabel,
  formatEstablishmentsShort,
  formatNewsDayMonth,
  formatOpenStatus,
  formatPct,
  formatSignedPct,
} from '../utils/format';

/** Página oficial com todas as notícias do Ministério da Saúde (mesma fonte do carrossel). */
const NOTICIAS_MINISTERIO_URL = 'https://www.gov.br/saude/pt-br/assuntos/noticias';

const SEARCH_TABS: { id: string; label: string; apiType: SearchType }[] = [
  { id: 'Tudo', label: 'Tudo', apiType: 'all' },
  { id: 'Medicamentos', label: 'Medicamentos', apiType: 'medications' },
  { id: 'Doenças e sintomas', label: 'Doenças e sintomas', apiType: 'conditions' },
  { id: 'Unidades de saúde', label: 'Unidades de saúde', apiType: 'units' },
];

const POPULAR_SEARCHES = ['Dengue', 'Dipirona', 'Vacina da gripe', 'Dor de cabeça'] as const;

/** Schema para resposta de /locations/resolve */
const ResolveLocationSchema = z.object({
  ibgeCode: z.string(),
  uf: z.string(),
  cityName: z.string(),
});

/** Título da notícia com link para a página oficial (abre em nova aba). Sem URL, só texto. */
function NewsLink({ url, children }: { url?: string; children: ReactNode }) {
  if (!url) return <>{children}</>;
  return (
    <a className="news-link" href={url} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

export function HomePage() {
  const [selectedTab, setSelectedTab] = useState(SEARCH_TABS[0]!);
  const [queryText, setQueryText] = useState('');
  const [submittedQuery, setSubmittedQuery] = useState('');
  const [feedbackBanner, setFeedbackBanner] = useState('');

  const { location, selectLocation } = useLocationSelection();
  const [placeInput, setPlaceInput] = useState(location.label);
  const [placeLoading, setPlaceLoading] = useState(false);
  const [placeError, setPlaceError] = useState('');
  const [gpsAccuracyNotice, setGpsAccuracyNotice] = useState('');
  const geo = useGeolocation();
  const [draftPosition, setDraftPosition] = useState<{ lat: number; lng: number } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const confirmPosition = async () => {
    if (!draftPosition) return;
    setConfirming(true);
    try {
      const resolved = await apiGet(
        'GET /locations/resolve',
        '/locations/resolve',
        ResolveLocationSchema,
        { params: draftPosition },
      );
      selectLocation({
        ...draftPosition,
        ...resolved,
        label: `${resolved.cityName}, ${resolved.uf}`,
      });
      setDraftPosition(null);
      setPlaceError('');
    } catch {
      setPlaceError(
        'Não foi possível confirmar o município. Tente novamente ou selecione a cidade no menu.',
      );
    } finally {
      setConfirming(false);
    }
  };

  useEffect(() => {
    setPlaceInput(location.label);
    setPlaceError('');
  }, [location.label]);

  const debouncedText = useDebounce(queryText, 300);
  const effectiveSearchTerm = submittedQuery || debouncedText;

  const metaQuery = useMeta();
  const searchQuery = useGlobalSearch({
    q: effectiveSearchTerm,
    type: selectedTab.apiType,
    uf: location.uf,
    cityIbge: location.ibgeCode,
    enabled: effectiveSearchTerm.trim().length >= 2,
  });
  const nearbyQuery = useNearbyUnits(location.lat, location.lng, 10, location.ibgeCode);
  const newsQuery = useNews(location.uf, location.ibgeCode);

  // Carrossel: o card grande percorre destaque + demais notícias; a lista ao lado mostra as outras.
  const [newsIndex, setNewsIndex] = useState(0);
  const newsSlides = newsQuery.data
    ? [...(newsQuery.data.featured ? [newsQuery.data.featured] : []), ...newsQuery.data.items]
    : [];
  const safeNewsIndex = newsSlides.length
    ? ((newsIndex % newsSlides.length) + newsSlides.length) % newsSlides.length
    : 0;
  const currentNews = newsSlides[safeNewsIndex];
  const newsListItems = newsSlides.filter((_, i) => i !== safeNewsIndex).slice(0, 4);
  const goToNews = (next: number) => setNewsIndex(next);
  const dashboardQuery = useRegionalDashboard(location.uf, location.ibgeCode);
  const sourcesQuery = useSources();

  const submitSearch = (value = queryText) => {
    const trimmed = value.trim();
    if (!trimmed) return;
    setQueryText(trimmed);
    setSubmittedQuery(trimmed);
    setFeedbackBanner(`Resultados para “${trimmed}” em ${selectedTab.label.toLowerCase()}`);
  };

  const clearSearch = () => {
    setFeedbackBanner('');
    setSubmittedQuery('');
    setQueryText('');
  };

  const handlePlaceSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const query = placeInput.trim();
    if (query.length < 2) return;
    setPlaceLoading(true);
    setPlaceError('');
    setGpsAccuracyNotice('');
    try {
      const resolved = await geocodeLocation(query);
      setPlaceInput(resolved.label);
      selectLocation({
        uf: resolved.uf,
        cityName: resolved.cityName,
        ibgeCode: resolved.ibgeCode,
        lat: resolved.lat,
        lng: resolved.lng,
        label: resolved.label,
      });
    } catch {
      setPlaceError(
        'CEP ou endereço não encontrado. Tente informar um CEP válido (ex.: 72600-000).',
      );
    } finally {
      setPlaceLoading(false);
    }
  };

  const handleUseMyLocation = () => {
    setPlaceError('');
    setGpsAccuracyNotice('');
    geo.request(
      (coords) => {
        if (coords.accuracy && coords.accuracy > 10_000) {
          const approxKm = Math.round(coords.accuracy / 1000);
          setGpsAccuracyNotice(
            `O navegador retornou uma localização aproximada (~${approxKm} km, via IP). Para maior precisão, digite seu CEP acima.`,
          );
        }
        setPlaceInput('Localização atual');

        // Issue #76: Resolver GPS → município (ibgeCode, uf, cityName)
        // Faz a requisição SEM async/await para não quebrar o callback do GPS
        apiGet('GET /locations/resolve', '/locations/resolve', ResolveLocationSchema, {
          params: { lat: coords.lat, lng: coords.lng },
        })
          .then((resolved) => {
            const resolvedLabel = `${resolved.cityName}, ${resolved.uf}`;
            setPlaceInput(resolvedLabel);
            selectLocation({
              lat: coords.lat,
              lng: coords.lng,
              ibgeCode: resolved.ibgeCode,
              uf: resolved.uf,
              cityName: resolved.cityName,
              label: resolvedLabel,
            });
          })
          .catch((error) => {
            console.warn('[GPS HomePage] Falha ao resolver localização:', error);
            setPlaceError(
              'Não foi possível identificar o município. Selecione a cidade manualmente.',
            );
          });
      },
      () => {
        // Permissão recusada: não quebra o mapa nem os painéis (caso de borda 1.1).
      },
    );
  };

  // Sem dado (carregando, erro ou `null` vindo da fonte) mostramos "—", nunca um número inventado.
  const establishmentsCount = metaQuery.data?.establishments_count;
  const establishmentsLabel =
    establishmentsCount != null ? formatEstablishmentsShort(establishmentsCount) : '—';
  const sourcesCountLabel = metaQuery.data ? `${metaQuery.data.sources_count} fontes` : '—';

  const nearestUnit = nearestBasicUnit(nearbyQuery.data ?? []) ?? nearbyQuery.data?.[0];
  const mapUnits = nearbyQuery.data ?? [];
  // Sem coordenadas da cidade (IBGE não publica), centraliza na primeira UBS retornada.
  const mapCenter =
    location.lat !== null && location.lng !== null
      ? { lat: location.lat, lng: location.lng, isUser: true }
      : nearestUnit
        ? { lat: nearestUnit.lat, lng: nearestUnit.lng, isUser: false }
        : {
            lat: DEFAULT_LOCATION.lat ?? -23.5489,
            lng: DEFAULT_LOCATION.lng ?? -46.6388,
            isUser: false,
          };

  const showSearchPanel =
    Boolean(feedbackBanner) || (debouncedText.trim().length >= 2 && searchQuery.data !== undefined);

  return (
    <main>
      {/* 1. HERO */}
      <section className="hero" id="inicio">
        <div className="hero-orbit orbit-one" />
        <div className="hero-orbit orbit-two" />

        <div className="hero-content">
          <span className="trust-label">
            <Icon name="shield" size={15} /> Informação oficial, simples e confiável
          </span>
          <h1>Saúde pública ao seu alcance</h1>
          <p>
            Encontre informações sobre medicamentos, doenças, sintomas e serviços do SUS reunidas em
            um único lugar.
          </p>

          {feedbackBanner && (
            <div className="search-feedback" role="status">
              <Icon name="check" size={17} />
              {feedbackBanner}
              <button type="button" aria-label="Limpar busca" onClick={clearSearch}>
                <Icon name="close" size={15} />
              </button>
            </div>
          )}

          <div className="search-box">
            <div className="search-tabs" role="tablist" aria-label="Filtrar tipo de busca">
              {SEARCH_TABS.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={selectedTab.id === tab.id}
                  className={selectedTab.id === tab.id ? 'selected' : ''}
                  onClick={() => setSelectedTab(tab)}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                submitSearch();
              }}
            >
              <Icon name="search" size={23} />
              <input
                value={queryText}
                onChange={(e) => {
                  setQueryText(e.target.value);
                  setFeedbackBanner('');
                  if (!e.target.value.trim()) setSubmittedQuery('');
                }}
                placeholder="O que você procura? Ex.: dengue, dipirona, UBS..."
                aria-label="Pesquisar no portal"
              />
              <button type="submit">Pesquisar</button>
            </form>
          </div>

          <div className="popular-searches">
            <span>Buscas populares:</span>
            {POPULAR_SEARCHES.map((term) => (
              <button key={term} type="button" onClick={() => submitSearch(term)}>
                {term}
              </button>
            ))}
          </div>

          {showSearchPanel && searchQuery.data && (
            <div className="search-results-panel" role="region" aria-label="Resultados da pesquisa">
              <div className="search-results-head">
                <span>
                  {foiCorrigido(searchQuery.data.query, searchQuery.data.matched_term) ? (
                    <>
                      Resultados para <strong>“{searchQuery.data.matched_term}”</strong>
                    </>
                  ) : searchQuery.data.matched_term ? (
                    <>
                      Termo reconhecido: <strong>{searchQuery.data.matched_term}</strong>
                    </>
                  ) : (
                    <>
                      Resultados para <strong>“{searchQuery.data.query}”</strong>
                    </>
                  )}
                </span>
                <ProvenanceTags meta={searchQuery.data.meta} />
                <button type="button" aria-label="Fechar resultados" onClick={clearSearch}>
                  <Icon name="close" size={14} />
                </button>
              </div>

              <DidYouMean
                query={searchQuery.data.query}
                matchedTerm={searchQuery.data.matched_term}
                suggestions={searchQuery.data.suggestions}
                onPick={(termo) => submitSearch(termo)}
              />

              {searchQuery.data.fallback ? (
                <div className="search-fallback" role="alert">
                  <Icon name="info" size={18} />
                  <div>
                    <strong>{searchQuery.data.fallback.message}</strong>
                    {searchQuery.data.suggested_categories &&
                      searchQuery.data.suggested_categories.length > 0 && (
                        <p style={{ marginTop: 4 }}>
                          Categorias relacionadas:{' '}
                          {searchQuery.data.suggested_categories.map((c) => c.name).join(', ')}.
                        </p>
                      )}
                  </div>
                </div>
              ) : (
                <>
                  {searchQuery.data.results.medications.length > 0 && (
                    <div className="search-group">
                      <small>MEDICAMENTOS</small>
                      <ul>
                        {searchQuery.data.results.medications.map((m) => (
                          <li key={m.id}>
                            <Link to={`/medicamentos?q=${encodeURIComponent(m.name)}`}>
                              <div>
                                <strong>{m.name}</strong>
                                <small>{m.subtitle}</small>
                              </div>
                              <span>{m.tag}</span>
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {searchQuery.data.results.conditions.length > 0 && (
                    <div className="search-group">
                      <small>DOENÇAS E SINTOMAS</small>
                      <ul>
                        {searchQuery.data.results.conditions.map((c) => (
                          <li key={c.id}>
                            <Link to={`/doencas?q=${encodeURIComponent(c.popular_name)}`}>
                              <div>
                                <strong>{c.popular_name}</strong>
                                <small>{c.subtitle}</small>
                              </div>
                              <span>{c.cid10_code ?? c.tag}</span>
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {searchQuery.data.results.units.length > 0 && (
                    <div className="search-group">
                      <small>UNIDADES DE SAÚDE</small>
                      <ul>
                        {searchQuery.data.results.units.map((u) => (
                          <li key={u.cnes_code}>
                            <Link to={`/unidades/${u.cnes_code}`}>
                              <div>
                                <strong>{u.name}</strong>
                                <small>{u.address}</small>
                              </div>
                              <span>{formatOpenStatus(u.is_open).label}</span>
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {searchQuery.data.results.medications.length === 0 &&
                    searchQuery.data.results.conditions.length === 0 &&
                    searchQuery.data.results.units.length === 0 && (
                      <p style={{ fontSize: 'var(--fs-9)', color: '#718783' }}>
                        Nenhum resultado encontrado na base indexada para “{searchQuery.data.query}
                        ”.
                      </p>
                    )}
                </>
              )}
            </div>
          )}
        </div>

        <div className="data-card data-card-one">
          <span>
            <Icon name="hospital" />
          </span>
          <div>
            <strong>{establishmentsLabel}</strong>
            <small>estabelecimentos mapeados</small>
          </div>
        </div>

        <div className="data-card data-card-two">
          <span>
            <Icon name="database" />
          </span>
          <div>
            <strong>{sourcesCountLabel}</strong>
            <small>de dados integradas</small>
          </div>
        </div>
      </section>

      {/* 2. ACESSO RÁPIDO */}
      <section className="quick-section section-width" id="servicos">
        <div className="section-title">
          <div>
            <span>ACESSO RÁPIDO</span>
            <h2>Como podemos ajudar?</h2>
            <p>Acesse os serviços e informações mais procurados pela população.</p>
          </div>
        </div>

        <div className="quick-grid">
          <article className="quick-card medicine">
            <span className="quick-icon">
              <Icon name="pill" size={25} />
            </span>
            <h3>Medicamentos</h3>
            <p>Consulte indicações, efeitos colaterais, contraindicações e disponibilidade.</p>
            <Link to="/medicamentos">
              Consultar medicamentos <Icon name="arrow" size={17} />
            </Link>
          </article>

          <article className="quick-card symptoms">
            <span className="quick-icon">
              <Icon name="heart" size={25} />
            </span>
            <h3>Doenças e sintomas</h3>
            <p>Entenda sintomas, formas de prevenção e quando procurar atendimento.</p>
            <Link to="/doencas">
              Pesquisar sintomas <Icon name="arrow" size={17} />
            </Link>
          </article>

          <article className="quick-card units">
            <span className="quick-icon">
              <Icon name="hospital" size={25} />
            </span>
            <h3>Unidades de saúde</h3>
            <p>Encontre UBS, hospitais e serviços especializados próximos a você.</p>
            <Link to="/unidades">
              Encontrar unidade <Icon name="arrow" size={17} />
            </Link>
          </article>
        </div>
      </section>

      {/* 3. PERTO DE VOCÊ */}
      <section className="nearby-wrap">
        <div className="nearby section-width">
          <div className="nearby-copy">
            <span className="section-kicker">
              <Icon name="pin" size={16} /> PERTO DE VOCÊ
            </span>
            <h2>Encontre atendimento no SUS</h2>
            <p>
              Localize a unidade de saúde mais próxima, consulte horários, serviços disponíveis e
              trace sua rota.
            </p>

            <form className="place-field" onSubmit={(e) => void handlePlaceSearch(e)}>
              <Icon name="pin" size={19} />
              <input
                value={placeInput}
                onChange={(e) => {
                  setPlaceInput(e.target.value);
                  if (placeError) setPlaceError('');
                }}
                placeholder="Digite seu CEP ou bairro..."
                aria-label="Sua localização"
              />
              <button type="submit" disabled={placeLoading || placeInput.trim().length < 2}>
                {placeLoading ? 'Buscando…' : 'Buscar'}
              </button>
              <button type="button" onClick={handleUseMyLocation}>
                Usar minha localização
              </button>
            </form>

            {placeError && (
              <p role="alert" style={{ fontSize: 'var(--fs-8)', color: '#8b4a4e', marginTop: 8 }}>
                {placeError}
              </p>
            )}

            {gpsAccuracyNotice && (
              <p role="status" style={{ fontSize: 'var(--fs-8)', color: '#7c4d12', marginTop: 8 }}>
                {gpsAccuracyNotice}
              </p>
            )}

            {(geo.status === 'denied' || geo.status === 'unavailable') && (
              <p role="status" style={{ fontSize: 'var(--fs-8)', color: '#7c4d12', marginTop: 8 }}>
                Permissão de localização negada. Selecione manualmente sua cidade e estado no menu
                superior.
              </p>
            )}

            {nearbyQuery.isPending && <Skeleton style={{ height: 92, marginTop: 13 }} />}

            {nearbyQuery.isError && (
              <ErrorState
                error={nearbyQuery.error}
                onRetry={() => void nearbyQuery.refetch()}
                fallbackTitle="Não foi possível localizar unidades próximas"
              />
            )}

            {nearbyQuery.data && nearbyQuery.data.length === 0 && (
              <EmptyState
                title="Nenhuma unidade encontrada neste raio"
                description="Selecione outra cidade ou estado no menu superior."
              />
            )}

            {nearestUnit && (
              <div className="facility">
                <div className="facility-top">
                  <span className="facility-icon">
                    <Icon name="hospital" />
                  </span>
                  <div>
                    <small>
                      {/* Sem distância (cidade escolhida sem GPS) não dá para afirmar "mais próxima". */}
                      {nearestUnit.distance_m !== undefined
                        ? `MAIS PRÓXIMA • ${formatDistanceLabel(nearestUnit.distance_m)}`
                        : `UNIDADE EM ${location.cityName.toUpperCase()}`}
                    </small>
                    <strong>{nearestUnit.name}</strong>
                    <p>{nearestUnit.address}</p>
                  </div>
                  <span className={formatOpenStatus(nearestUnit.is_open).badgeClass}>
                    <i /> {formatOpenStatus(nearestUnit.is_open).label}
                  </span>
                </div>

                <div className="facility-meta">
                  {nearestUnit.closes_at && (
                    <span>
                      <Icon name="clock" size={16} /> {formatClosesAt(nearestUnit.closes_at)}
                    </span>
                  )}
                  {nearestUnit.phone && (
                    <span>
                      <Icon name="phone" size={16} /> {nearestUnit.phone}
                    </span>
                  )}
                  <UnitRoutes
                    unit={nearestUnit}
                    origin={
                      mapCenter.isUser ? { lat: mapCenter.lat, lng: mapCenter.lng } : undefined
                    }
                  />
                </div>
              </div>
            )}

            <Link
              className="all-units"
              to={nearestUnit ? `/unidades/${nearestUnit.cnes_code}` : '/unidades'}
            >
              Ver todas as unidades próximas <Icon name="arrow" size={17} />
            </Link>
            <div className="location-adjustment">
              {draftPosition ? (
                <>
                  <button
                    type="button"
                    disabled={confirming}
                    onClick={() => void confirmPosition()}
                  >
                    Confirmar posição
                  </button>
                  <button
                    type="button"
                    disabled={confirming}
                    onClick={() => setDraftPosition(null)}
                  >
                    Cancelar
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  onClick={() => setDraftPosition({ lat: mapCenter.lat, lng: mapCenter.lng })}
                >
                  Ajustar localização no mapa
                </button>
              )}
              {draftPosition && <p>Arraste o ponto azul até sua posição e confirme.</p>}
              {draftPosition && placeError && <p role="alert">{placeError}</p>}
            </div>
          </div>

          <NearbyUnitsMap
            units={mapUnits}
            centerLat={draftPosition?.lat ?? mapCenter.lat}
            centerLng={draftPosition?.lng ?? mapCenter.lng}
            showUserMarker={Boolean(draftPosition) || mapCenter.isUser}
            editing={Boolean(draftPosition) && !confirming}
            onPositionChange={(lat, lng) => setDraftPosition({ lat, lng })}
            accuracy={draftPosition ? undefined : geo.coords?.accuracy}
          />
        </div>
      </section>

      {/* 4. NOTÍCIAS DO MINISTÉRIO DA SAÚDE */}
      <section className="local-news section-width">
        <div className="section-title split">
          <div>
            <span>MINISTÉRIO DA SAÚDE</span>
            <h2>Últimas notícias</h2>
            <p>Informações e avisos oficiais do Ministério da Saúde.</p>
          </div>
          <a href={NOTICIAS_MINISTERIO_URL} target="_blank" rel="noopener noreferrer">
            Ver todas as notícias <Icon name="arrow" size={17} />
          </a>
        </div>

        {newsQuery.isPending && (
          <div className="news-grid">
            <Skeleton style={{ minHeight: 330 }} />
            <div className="news-list">
              <Skeleton style={{ height: 96 }} />
              <Skeleton style={{ height: 96 }} />
              <Skeleton style={{ height: 96 }} />
            </div>
          </div>
        )}

        {newsQuery.isError && (
          <ErrorState
            error={newsQuery.error}
            onRetry={() => void newsQuery.refetch()}
            fallbackTitle="Não foi possível carregar as notícias"
          />
        )}

        {newsQuery.data && newsSlides.length === 0 && (
          <EmptyState title="Nenhuma notícia disponível no momento" />
        )}

        {newsQuery.data && currentNews && (
          <div className="news-grid">
            <article
              className="news-featured"
              aria-roledescription="carrossel"
              aria-label="Notícias em destaque"
            >
              {currentNews.image_url && (
                <img key={currentNews.id} src={currentNews.image_url} alt="" />
              )}
              <div aria-live="polite">
                <span>{currentNews.category}</span>
                <h3>
                  <NewsLink url={currentNews.url}>{currentNews.title}</NewsLink>
                </h3>
                {currentNews.summary && <p>{currentNews.summary}</p>}
                <small>{currentNews.source_label}</small>
              </div>
              {newsSlides.length > 1 && (
                <nav
                  className="news-carousel-controls"
                  aria-label="Navegar pelas notícias em destaque"
                >
                  <button
                    type="button"
                    aria-label="Notícia anterior"
                    onClick={() => goToNews(newsIndex - 1)}
                  >
                    <Icon name="chevron" size={18} />
                  </button>
                  <em>
                    {safeNewsIndex + 1} / {newsSlides.length}
                  </em>
                  <button
                    type="button"
                    aria-label="Próxima notícia"
                    onClick={() => goToNews(newsIndex + 1)}
                  >
                    <Icon name="chevron" size={18} />
                  </button>
                </nav>
              )}
            </article>

            <div className="news-list">
              {newsListItems.map((item) => {
                const { day, month } = formatNewsDayMonth(item.published_at);
                return (
                  <article key={item.id}>
                    <span className="news-date">
                      {day} <small>{month}</small>
                    </span>
                    <div>
                      <small>{item.category}</small>
                      <h3>
                        <NewsLink url={item.url}>{item.title}</NewsLink>
                      </h3>
                      {item.summary && <p>{item.summary}</p>}
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* 5. SAÚDE EM DADOS */}
      <section className="insights section-width" id="indicadores">
        <div className="section-title">
          <div>
            <span>SAÚDE EM DADOS</span>
            <h2>O retrato da saúde no Brasil</h2>
            <p>
              Indicadores públicos atualizados para {location.cityName} ({location.uf}).
            </p>
          </div>
        </div>

        {dashboardQuery.isPending && (
          <div className="insights-grid">
            <Skeleton style={{ minHeight: 280 }} />
            <div className="stats-column">
              <Skeleton style={{ height: 84 }} />
              <Skeleton style={{ height: 84 }} />
              <Skeleton style={{ height: 84 }} />
            </div>
          </div>
        )}

        {dashboardQuery.isError && (
          <ErrorState
            error={dashboardQuery.error}
            onRetry={() => void dashboardQuery.refetch()}
            fallbackTitle="Não foi possível carregar os indicadores regionais"
          />
        )}

        {dashboardQuery.data && (
          <div className="insights-grid">
            <article className="highlight-stat">
              <div className="stat-head">
                <span>
                  <Icon name="activity" />
                </span>
                <small>{dashboardQuery.data.headline.kicker}</small>
                <ProvenanceTags meta={dashboardQuery.data.meta} />
              </div>
              <h3>{dashboardQuery.data.headline.title}</h3>
              {dashboardQuery.data.headline.value_label ? (
                <div className="big-number">{dashboardQuery.data.headline.value_label}</div>
              ) : dashboardQuery.data.headline.delta_pct != null ? (
                <div className="big-number">
                  {formatSignedPct(dashboardQuery.data.headline.delta_pct)}
                </div>
              ) : null}
              {dashboardQuery.data.headline.comparison_label && (
                <p>{dashboardQuery.data.headline.comparison_label}</p>
              )}
              {dashboardQuery.data.headline.series.length > 0 && (
                <div className="mini-chart">
                  {dashboardQuery.data.headline.series.map((v, idx) => (
                    <i key={idx} style={{ height: `${v}%` }} />
                  ))}
                </div>
              )}
              <small>
                Fonte: {dashboardQuery.data.headline.source_label}
                {dashboardQuery.data.headline.reference_period
                  ? ` • ${dashboardQuery.data.headline.reference_period}`
                  : ''}
                {dashboardQuery.data.headline.updated_label
                  ? ` • ${dashboardQuery.data.headline.updated_label}`
                  : ''}
              </small>
            </article>

            <div className="stats-column">
              {dashboardQuery.data.stats.map((stat) => {
                const iconName =
                  stat.tone === 'blue' ? 'people' : stat.tone === 'green' ? 'hospital' : 'clock';
                return (
                  <article key={stat.key} className="stat-card">
                    <span className={`stat-icon ${stat.tone}`}>
                      <Icon name={isIconName(iconName) ? iconName : 'activity'} />
                    </span>
                    <div>
                      <small>{stat.label}</small>
                      <strong>{stat.value ?? 'Não informado'}</strong>
                      <p>
                        {stat.trend_pct != null && (
                          <>
                            <b>
                              <Icon name="trend" size={14} /> {formatPct(stat.trend_pct)}
                            </b>{' '}
                          </>
                        )}
                        {stat.caption}
                        {stat.source_label ? ` · ${stat.source_label}` : ''}
                      </p>
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        )}

        <div className="info-note">
          <Icon name="info" size={18} />
          <p>
            <strong>Como esses dados são usados?</strong> No futuro, modelos de análise ajudarão a
            identificar regiões com queda na qualidade do atendimento. Toda análise será baseada em
            dados públicos oficiais, com transparência e sem substituir avaliações de profissionais
            de saúde.
          </p>
        </div>
      </section>

      {/* 6. FONTES OFICIAIS */}
      <section className="sources" id="fontes">
        <div className="section-width">
          <div className="sources-copy">
            <span>
              <Icon name="shield" size={17} /> DADOS CONFIÁVEIS
            </span>
            <h2>Informação que vem de fontes oficiais</h2>
            <p>
              Os dados são consultados diretamente das bases públicas do Ministério da Saúde e
              apresentados de forma acessível.
            </p>
          </div>

          {sourcesQuery.isError ? (
            <ErrorState
              error={sourcesQuery.error}
              onRetry={() => void sourcesQuery.refetch()}
              fallbackTitle="Não foi possível carregar as fontes oficiais"
            />
          ) : (
            <div className="source-logos">
              {(sourcesQuery.data ?? []).map((src) => (
                <div key={src.id}>
                  <strong>{src.name}</strong>
                  <small>{src.subtitle}</small>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
