import type { UnitSummary } from '../../api/types';

export function nearestBasicUnit(units: UnitSummary[], origin?: { lat: number; lng: number }) {
  const distance = (u: UnitSummary) => {
    if (!origin) return u.distance_m ?? Infinity;
    const rad = Math.PI / 180;
    const a =
      Math.sin(((u.lat - origin.lat) * rad) / 2) ** 2 +
      Math.cos(origin.lat * rad) *
        Math.cos(u.lat * rad) *
        Math.sin(((u.lng - origin.lng) * rad) / 2) ** 2;
    return 6371000 * 2 * Math.asin(Math.sqrt(Math.min(1, a)));
  };
  return units
    .filter(
      (u) =>
        u.kind === 'ubs' &&
        Number.isFinite(u.lat) &&
        Number.isFinite(u.lng) &&
        u.lat >= -34 &&
        u.lat <= 6 &&
        u.lng >= -74 &&
        u.lng <= -28,
    )
    .sort((a, b) => distance(a) - distance(b) || a.name.localeCompare(b.name))[0];
}

export function directionsUrl(
  unit: Pick<UnitSummary, 'lat' | 'lng'>,
  mode: 'walking' | 'driving' | 'transit',
  origin?: { lat: number; lng: number },
) {
  const params = new URLSearchParams({
    api: '1',
    destination: `${unit.lat},${unit.lng}`,
    travelmode: mode,
  });
  if (origin) params.set('origin', `${origin.lat},${origin.lng}`);
  return `https://www.google.com/maps/dir/?${params}`;
}

export function UnitRoutes({
  unit,
  origin,
}: {
  unit: Pick<UnitSummary, 'lat' | 'lng'>;
  origin?: { lat: number; lng: number };
}) {
  return (
    <div className="ubs-routes">
      <strong>Como chegar</strong>
      <div className="ubs-route-options">
        {(
          [
            ['walking', 'A pé'],
            ['driving', 'Carro'],
            ['transit', 'Ônibus / transporte público'],
          ] as const
        ).map(([mode, label]) => (
          <a
            key={mode}
            href={directionsUrl(unit, mode, origin)}
            target="_blank"
            rel="noopener noreferrer"
          >
            {label} ↗
          </a>
        ))}
      </div>
      <small>
        Abre o Google Maps com trajetos, duração e distância conforme disponibilidade.{' '}
        {origin ? 'Origem: sua localização.' : 'Informe a origem no Google Maps.'}
      </small>
    </div>
  );
}
