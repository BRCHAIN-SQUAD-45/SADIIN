import type { UnitSummary } from '../../api/types';
import { directionsUrl } from './unitRouteUtils';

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
