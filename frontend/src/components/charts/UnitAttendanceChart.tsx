import { Bar, BarChart, Cell, Tooltip, XAxis } from 'recharts';
import { mapAttendanceHistoryToChartView } from '../../api/mappers';
import type { AttendanceHistory } from '../../api/types';
import { ProvenanceTags } from '../ui/States';

interface UnitAttendanceChartProps {
  history: AttendanceHistory;
  hoveredDay: string | null;
  onHoverDay: (day: string | null) => void;
}

/**
 * Gráfico de barras de procedimentos registrados pela UBS por mês (Issues #20 e #21 — US-04.4).
 * Cada barra é uma competência mensal do SIA/SUS: a fonte oficial não publica dados diários,
 * então nada aqui fala em "dia" ou "semana". Usa Recharts e mantém a camada de acessibilidade
 * por teclado/leitor de tela.
 */
export function UnitAttendanceChart({ history, hoveredDay, onHoverDay }: UnitAttendanceChartProps) {
  const chart = mapAttendanceHistoryToChartView(history);

  return (
    <>
      <div
        className="recharts-flow-wrapper"
        aria-label="Gráfico de procedimentos registrados por mês"
      >
        <BarChart
          width={440}
          height={118}
          data={chart.bars}
          margin={{ top: 8, right: 8, left: 8, bottom: 0 }}
        >
          <XAxis
            dataKey="periodLabel"
            axisLine={false}
            tickLine={false}
            tick={{ fill: '#6c8480', fontSize: 11, fontWeight: 700 }}
          />
          <Tooltip
            cursor={{ fill: '#eef5f3' }}
            formatter={(value: number) => [`${value} procedimentos`, 'Total no mês']}
            contentStyle={{
              borderRadius: 7,
              border: '1px solid #dce8e5',
              fontSize: 12,
              fontWeight: 600,
            }}
          />
          <Bar dataKey="attendances" radius={[6, 6, 3, 3]} maxBarSize={36}>
            {chart.bars.map((entry) => (
              <Cell key={entry.date} fill={hoveredDay === entry.date ? '#087e70' : '#2aa691'} />
            ))}
          </Bar>
        </BarChart>
      </div>

      <div
        className="flow-chart"
        role="list"
        aria-label="Procedimentos registrados nos últimos meses"
      >
        {chart.bars.map((d) => {
          const isHovered = hoveredDay === d.date;
          return (
            <div
              key={d.date}
              role="listitem"
              tabIndex={0}
              className="flow-bar"
              title={`${d.periodLabel}: ${d.attendances} procedimentos`}
              aria-label={d.ariaLabel}
              onMouseEnter={() => onHoverDay(d.date)}
              onMouseLeave={() => onHoverDay(null)}
              onFocus={() => onHoverDay(d.date)}
              onBlur={() => onHoverDay(null)}
            >
              <span>{isHovered ? `${d.attendances} proc.` : d.attendances}</span>
              <div>
                <i style={{ height: `${d.heightPct}%` }} />
              </div>
              <small>{d.periodLabel}</small>
            </div>
          );
        })}
      </div>

      <div className="chart-summary">
        <span>
          <i /> {chart.totalFormatted} procedimentos no período{' '}
          <ProvenanceTags meta={history.meta} />
        </span>
        <strong>
          {chart.monthlyAverageFormatted} <small>média por mês</small>
        </strong>
      </div>
    </>
  );
}
