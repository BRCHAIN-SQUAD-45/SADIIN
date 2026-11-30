import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { z } from 'zod';
import { useCities, useLocationSelection, useStates } from '../../features/location/useLocation';
import { useGeolocation } from '../../hooks/useGeolocation';
import { apiGet } from '../../api/client';
import { geocodeLocation } from '../../api/endpoints';
import { Icon } from '../ui/Icon';

/** Schema para resposta de /locations/resolve */
const ResolveLocationSchema = z.object({
  ibgeCode: z.string(),
  uf: z.string(),
  cityName: z.string(),
});

export function Header() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const { location, selectLocation } = useLocationSelection();
  const [draftUf, setDraftUf] = useState(location.uf);
  const [cepInput, setCepInput] = useState('');
  const [cepLoading, setCepLoading] = useState(false);
  const [cepError, setCepError] = useState('');
  const statesQuery = useStates();
  const citiesQuery = useCities(draftUf);
  const geo = useGeolocation();
  const pickerRef = useRef<HTMLDivElement>(null);
  const routeLocation = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    setDraftUf(location.uf);
  }, [location.uf]);

  useEffect(() => {
    setMenuOpen(false);
    setPickerOpen(false);
  }, [routeLocation.pathname]);

  useEffect(() => {
    if (!pickerOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (pickerRef.current && !pickerRef.current.contains(e.target as Node)) {
        setPickerOpen(false);
      }
    };
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPickerOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    document.addEventListener('keydown', onEsc);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      document.removeEventListener('keydown', onEsc);
    };
  }, [pickerOpen]);

  const applyCity = (ibgeCode: string) => {
    const city = citiesQuery.data?.find((c) => c.ibge_code === ibgeCode);
    if (!city) return;
    const changedCity = city.ibge_code !== location.ibgeCode;
    selectLocation({
      uf: city.uf,
      cityName: city.name,
      ibgeCode: city.ibge_code,
      lat: city.lat ?? null,
      lng: city.lng ?? null,
      label: `${city.name}, ${city.uf}`,
    });
    setPickerOpen(false);
    if (changedCity && routeLocation.pathname.startsWith('/unidades/')) {
      navigate('/unidades', { replace: true });
    }
  };

  const handleCitySelect = (ibgeCode: string) => {
    applyCity(ibgeCode);
  };

  // "Fechar" só fecha o painel: trocar de estado sem escolher a cidade não altera a localização.
  const handleClosePicker = () => {
    setDraftUf(location.uf);
    setCepError('');
    setPickerOpen(false);
  };

  const handleCepSearch = async () => {
    const query = cepInput.trim();
    if (query.length < 2) return;
    setCepLoading(true);
    setCepError('');
    try {
      const resolved = await geocodeLocation(query);
      selectLocation({
        uf: resolved.uf,
        cityName: resolved.cityName,
        ibgeCode: resolved.ibgeCode,
        lat: resolved.lat,
        lng: resolved.lng,
        label: resolved.label,
      });
      setCepInput('');
      setPickerOpen(false);
      if (routeLocation.pathname.startsWith('/unidades/')) {
        navigate('/unidades', { replace: true });
      }
    } catch {
      setCepError('CEP ou endereço não encontrado. Verifique e tente novamente.');
    } finally {
      setCepLoading(false);
    }
  };

  const handleUseCurrentLocation = () => {
    geo.request(
      (coords) => {
        console.log('[GPS Header] Coordenadas recebidas do navegador:', coords);

        // Issue #76: Resolver GPS → município (ibgeCode, uf, cityName)
        // Faz a requisição SEM async/await para não quebrar o callback do GPS
        apiGet('GET /locations/resolve', '/locations/resolve', ResolveLocationSchema, {
          params: { lat: coords.lat, lng: coords.lng },
        })
          .then((resolved) => {
            console.log('[GPS Header] Localização resolvida:', resolved);
            const changedCity = resolved.ibgeCode !== location.ibgeCode;
            selectLocation({
              lat: coords.lat,
              lng: coords.lng,
              ibgeCode: resolved.ibgeCode,
              uf: resolved.uf,
              cityName: resolved.cityName,
              label: `${resolved.cityName}, ${resolved.uf}`,
            });
            setPickerOpen(false);
            if (changedCity && routeLocation.pathname.startsWith('/unidades/')) {
              navigate('/unidades', { replace: true });
            }
          })
          .catch((error) => {
            console.warn('[GPS Header] Falha ao resolver localização:', error);
            selectLocation({
              ...location,
              lat: coords.lat,
              lng: coords.lng,
              label: 'Localização atual',
            });
            setPickerOpen(false);
          });
      },
      () => {
        // Permissão negada: mantém o popover aberto para seleção manual (caso de borda 1.1).
      },
    );
  };

  const scrollToFooter = (e: React.MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
    setMenuOpen(false);
    const el = document.getElementById('sobre');
    if (el) {
      el.scrollIntoView({ behavior: 'smooth' });
    } else {
      navigate('/#sobre');
    }
  };

  return (
    <header className="site-header">
      <Link
        className="brand"
        to="/"
        aria-label="BRchain Saúde — página inicial"
        onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
      >
        <span className="brand-symbol">
          <i />
          <i />
          <i />
          <i />
        </span>
        <strong>
          BR<span>chain</span>
        </strong>
        <em>SAÚDE</em>
      </Link>

      <nav className={menuOpen ? 'open' : ''} aria-label="Navegação principal">
        <NavLink to="/" end className={({ isActive }) => (isActive ? 'active' : '')}>
          Início
        </NavLink>
        <NavLink to="/medicamentos" className={({ isActive }) => (isActive ? 'active' : '')}>
          Medicamentos
        </NavLink>
        <NavLink to="/doencas" className={({ isActive }) => (isActive ? 'active' : '')}>
          Doenças e sintomas
        </NavLink>
        <NavLink to="/unidades" className={({ isActive }) => (isActive ? 'active' : '')}>
          Unidades de saúde
        </NavLink>
        <a href="#sobre" onClick={scrollToFooter}>
          Sobre o portal
        </a>
      </nav>

      <div className="header-actions" ref={pickerRef}>
        <button
          type="button"
          className="location-button"
          aria-expanded={pickerOpen}
          aria-haspopup="dialog"
          aria-label={`Selecionar localização. Atual: ${location.label}`}
          onClick={() => setPickerOpen((v) => !v)}
        >
          <Icon name="pin" size={17} />
          <span>{location.label}</span>
          <Icon name="chevron" size={14} />
        </button>

        {pickerOpen && (
          <div className="location-popover" role="dialog" aria-label="Selecionar cidade e estado">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleCepSearch();
              }}
            >
              <label>
                CEP OU BAIRRO
                <div style={{ display: 'flex', gap: 6, marginTop: 4 }}>
                  <input
                    type="text"
                    aria-label="CEP ou bairro"
                    placeholder="Ex.: 72600-000"
                    value={cepInput}
                    onChange={(e) => {
                      setCepInput(e.target.value);
                      if (cepError) setCepError('');
                    }}
                    style={{
                      flex: 1,
                      minWidth: 0,
                      padding: '7px 10px',
                      border: '1px solid #d7e5e2',
                      borderRadius: 6,
                      fontSize: 'var(--fs-9)',
                    }}
                  />
                  <button
                    type="submit"
                    disabled={cepLoading || cepInput.trim().length < 2}
                    style={{
                      padding: '7px 10px',
                      borderRadius: 6,
                      border: '1px solid #d7e5e2',
                      background: '#f6faf9',
                      color: '#0a8172',
                      fontWeight: 600,
                      fontSize: 'var(--fs-8)',
                      cursor: 'pointer',
                    }}
                  >
                    {cepLoading ? '…' : 'Buscar'}
                  </button>
                </div>
              </label>
            </form>

            {cepError && (
              <p
                role="alert"
                style={{ fontSize: 'var(--fs-8)', color: '#8b4a4e', margin: '4px 0 0' }}
              >
                {cepError}
              </p>
            )}

            <label>
              ESTADO (UF)
              <select
                aria-label="Estado"
                value={draftUf}
                onChange={(e) => setDraftUf(e.target.value)}
              >
                {(statesQuery.data ?? [{ uf: 'SP', name: 'São Paulo' }]).map((s) => (
                  <option key={s.uf} value={s.uf}>
                    {s.name} ({s.uf})
                  </option>
                ))}
              </select>
            </label>

            <label>
              CIDADE
              <select
                aria-label="Cidade"
                value={draftUf === location.uf ? location.ibgeCode : ''}
                onChange={(e) => handleCitySelect(e.target.value)}
              >
                {draftUf !== location.uf && <option value="">Selecione a cidade…</option>}
                {(citiesQuery.data ?? []).map((c) => (
                  <option key={c.ibge_code} value={c.ibge_code}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>

            {geo.status === 'denied' && (
              <p style={{ fontSize: 'var(--fs-8)', color: '#8b4a4e', margin: '4px 0 0' }}>
                Permissão de localização negada. Selecione sua cidade e estado acima.
              </p>
            )}

            <div className="location-popover-actions">
              <button type="button" onClick={handleUseCurrentLocation}>
                Usar GPS
              </button>
              <button type="button" className="primary" onClick={handleClosePicker}>
                Fechar
              </button>
            </div>
          </div>
        )}

        <button
          type="button"
          className="menu-button"
          aria-label={menuOpen ? 'Fechar menu' : 'Abrir menu'}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((v) => !v)}
        >
          <Icon name={menuOpen ? 'close' : 'menu'} />
        </button>
      </div>
    </header>
  );
}
