import type { Report } from '../types';
import {
  formatInteger,
  formatSignedInteger,
  formatSignedPercent,
  percentChange,
} from '../lib/format';

interface CostVsUsefulProps {
  report: Report;
}

const CHART_WIDTH = 560;
const CHART_HEIGHT = 330;
const PLOT_LEFT = 64;
const PLOT_RIGHT = 26;
const PLOT_TOP = 34;
const PLOT_BOTTOM = 64;

function signedOrNone(value: number): string {
  if (value === 0) return 'no change';
  return formatSignedInteger(value);
}

export function CostVsUseful({ report }: CostVsUsefulProps) {
  const baseline = report.R0;
  const candidate = report.R1;

  const usefulSame = baseline.useful === candidate.useful;
  const costDelta = candidate.cost_microusd - baseline.cost_microusd;
  const costPercent = percentChange(candidate.cost_microusd, baseline.cost_microusd);
  const costPerUsefulDelta =
    candidate.cost_per_useful_microusd - baseline.cost_per_useful_microusd;
  const costPerUsefulPercent = percentChange(
    candidate.cost_per_useful_microusd,
    baseline.cost_per_useful_microusd,
  );

  const heading = usefulSame && costDelta > 0 ? 'Same usefulness, higher bill.' : 'Cost against usefulness.';

  let dek = '';
  if (usefulSame) {
    dek += `Both policies land ${candidate.useful} of ${candidate.total} useful answers. `;
  } else {
    dek += `${report.base_policy} lands ${baseline.useful} of ${baseline.total} useful answers; ${report.candidate_policy} lands ${candidate.useful} of ${candidate.total}. `;
  }
  if (costDelta > 0) {
    dek += `${report.candidate_policy} spends ${formatInteger(candidate.cost_microusd)} simulated microdollars against ${formatInteger(baseline.cost_microusd)} for ${report.base_policy} (${formatSignedInteger(costDelta)} microdollars${costPercent !== null ? `, ${formatSignedPercent(costPercent)}` : ''}). `;
  } else if (costDelta < 0) {
    dek += `${report.candidate_policy} spends ${formatInteger(candidate.cost_microusd)} simulated microdollars against ${formatInteger(baseline.cost_microusd)} for ${report.base_policy} (${formatSignedInteger(costDelta)} microdollars${costPercent !== null ? `, ${formatSignedPercent(costPercent)}` : ''}). `;
  } else {
    dek += `Both policies spend ${formatInteger(candidate.cost_microusd)} simulated microdollars. `;
  }
  dek += `Cost per useful answer moves from ${formatInteger(baseline.cost_per_useful_microusd)} to ${formatInteger(candidate.cost_per_useful_microusd)} microdollars${costPerUsefulPercent !== null ? ` (${formatSignedPercent(costPerUsefulPercent)})` : ''}.`;

  const plotWidth = CHART_WIDTH - PLOT_LEFT - PLOT_RIGHT;
  const plotHeight = CHART_HEIGHT - PLOT_TOP - PLOT_BOTTOM;
  const plotBottom = PLOT_TOP + plotHeight;
  const xMax = Math.max(2000, Math.ceil(Math.max(baseline.cost_microusd, candidate.cost_microusd) / 500) * 500);
  const yMax = Math.max(4, baseline.total, candidate.total);
  const xPosition = (cost: number) => PLOT_LEFT + (cost / xMax) * plotWidth;
  const yPosition = (useful: number) => PLOT_TOP + plotHeight - (useful / yMax) * plotHeight;

  const xTicks = Array.from({ length: 5 }, (_, index) => (xMax / 4) * index);
  const yTicks = Array.from({ length: yMax + 1 }, (_, index) => index);

  const baselineX = xPosition(baseline.cost_microusd);
  const baselineY = yPosition(baseline.useful);
  const candidateX = xPosition(candidate.cost_microusd);
  const candidateY = yPosition(candidate.useful);

  const chartDescription = `${report.base_policy} costs ${formatInteger(baseline.cost_microusd)} simulated microdollars for ${baseline.useful} of ${baseline.total} useful answers. ${report.candidate_policy} costs ${formatInteger(candidate.cost_microusd)} simulated microdollars for ${candidate.useful} of ${candidate.total} useful answers.`;
  const pointMidX = (baselineX + candidateX) / 2;
  const deltaUsefulLabel = usefulSame
    ? `same ${baseline.useful}/${baseline.total} useful`
    : `useful ${baseline.useful} → ${candidate.useful}`;

  return (
    <section id="scoreboard" className="section scoreboard-section" aria-labelledby="scoreboard-title">
      <div className="wrap">
        <header className="section-head">
          <p className="kicker">
            <span className="kicker__no">01</span>
            The scoreboard
          </p>
          <h2 id="scoreboard-title">{heading}</h2>
          <p className="section-dek">{dek}</p>
        </header>

        <div className="cost-grid">
          <figure className="chart-card">
            <figcaption className="chart-card__head">
              <span className="mini-label">Figure 1</span>
              <span className="chart-card__title">Simulated cost vs useful answers</span>
              <span className="tag tag--sim">Simulated</span>
            </figcaption>

            <svg
              className="cost-chart"
              viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
              role="img"
              aria-labelledby="cost-chart-title cost-chart-desc"
            >
              <title id="cost-chart-title">Simulated cost versus useful answers for R0 and R1</title>
              <desc id="cost-chart-desc">{chartDescription}</desc>

              <g className="cost-chart__grid" aria-hidden="true">
                {yTicks.map((tick) => (
                  <line
                    key={`y-grid-${tick}`}
                    x1={PLOT_LEFT}
                    x2={PLOT_LEFT + plotWidth}
                    y1={yPosition(tick)}
                    y2={yPosition(tick)}
                  />
                ))}
                {xTicks.map((tick) => (
                  <line
                    key={`x-grid-${tick}`}
                    x1={xPosition(tick)}
                    x2={xPosition(tick)}
                    y1={PLOT_TOP}
                    y2={plotBottom}
                  />
                ))}
              </g>

              <g className="cost-chart__axes" aria-hidden="true">
                <line x1={PLOT_LEFT} x2={PLOT_LEFT} y1={PLOT_TOP} y2={plotBottom} />
                <line x1={PLOT_LEFT} x2={PLOT_LEFT + plotWidth} y1={plotBottom} y2={plotBottom} />
                {yTicks.map((tick) => (
                  <text key={`y-tick-${tick}`} x={PLOT_LEFT - 12} y={yPosition(tick) + 5} textAnchor="end">
                    {tick}
                  </text>
                ))}
                {xTicks.map((tick) => (
                  <text
                    key={`x-tick-${tick}`}
                    x={xPosition(tick)}
                    y={plotBottom + 24}
                    textAnchor="middle"
                  >
                    {formatInteger(tick)}
                  </text>
                ))}
                <text
                  className="cost-chart__axis-title"
                  x={PLOT_LEFT + plotWidth / 2}
                  y={CHART_HEIGHT - 16}
                  textAnchor="middle"
                >
                  Simulated cost (microdollars)
                </text>
                <text
                  className="cost-chart__axis-title"
                  x={18}
                  y={PLOT_TOP + plotHeight / 2}
                  textAnchor="middle"
                  transform={`rotate(-90 18 ${PLOT_TOP + plotHeight / 2})`}
                >
                  Useful answers (of {yMax})
                </text>
              </g>

              <line
                className="cost-chart__connector"
                x1={baselineX}
                y1={baselineY}
                x2={candidateX}
                y2={candidateY}
              />

              <g className="cost-chart__point cost-chart__point--baseline">
                <circle className="cost-chart__halo" cx={baselineX} cy={baselineY} r={14} />
                <circle className="cost-chart__dot" cx={baselineX} cy={baselineY} r={7} />
                <text
                  className="cost-chart__point-label"
                  x={baselineX - 12}
                  y={baselineY - 32}
                  textAnchor="end"
                >
                  {report.base_policy} · {formatInteger(baseline.cost_microusd)}
                </text>
                <text
                  className="cost-chart__point-value"
                  x={baselineX - 12}
                  y={baselineY - 14}
                  textAnchor="end"
                >
                  {baseline.useful}/{baseline.total} useful
                </text>
              </g>

              <g className="cost-chart__point cost-chart__point--candidate">
                <circle className="cost-chart__halo" cx={candidateX} cy={candidateY} r={14} />
                <circle className="cost-chart__dot" cx={candidateX} cy={candidateY} r={7} />
                <text
                  className="cost-chart__point-label"
                  x={candidateX - 12}
                  y={candidateY - 32}
                  textAnchor="end"
                >
                  {report.candidate_policy} · {formatInteger(candidate.cost_microusd)}
                </text>
                <text
                  className="cost-chart__point-value"
                  x={candidateX - 12}
                  y={candidateY - 14}
                  textAnchor="end"
                >
                  {candidate.useful}/{candidate.total} useful
                </text>
              </g>

              <g className="cost-chart__annotation" aria-hidden="true">
                <text x={pointMidX} y={Math.max(baselineY, candidateY) + 36} textAnchor="middle">
                  {costDelta === 0 ? 'same cost' : `${formatSignedInteger(costDelta)} microdollars`}
                </text>
                <text
                  className="cost-chart__annotation-small"
                  x={pointMidX}
                  y={Math.max(baselineY, candidateY) + 54}
                  textAnchor="middle"
                >
                  {deltaUsefulLabel}
                </text>
              </g>
            </svg>

            <p className="chart-note">
              Costs are simulated microdollars from price card{' '}
              <code>{report.price_card.revision}</code>. Timing is modeled with{' '}
              <code>{report.timing.clock_model}</code> fixture values, not measured latency.
            </p>
          </figure>

          <div className="table-card">
            <div className="table-card__head">
              <h3>Same data, as a table</h3>
              <span className="tag">Table alternative</span>
            </div>
            <div
              className="table-scroll"
              role="region"
              aria-label="Cost and usefulness data table, scroll horizontally if needed"
              tabIndex={0}
            >
              <table className="data-table">
                <caption>Cost and usefulness by policy</caption>
                <thead>
                  <tr>
                    <th scope="col">Policy</th>
                    <th scope="col">Useful</th>
                    <th scope="col">Simulated cost</th>
                    <th scope="col">Cost per useful</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <th scope="row">
                      {report.base_policy} baseline
                    </th>
                    <td>
                      {baseline.useful}/{baseline.total}
                    </td>
                    <td>{formatInteger(baseline.cost_microusd)}</td>
                    <td>{formatInteger(baseline.cost_per_useful_microusd)}</td>
                  </tr>
                  <tr className="data-table__candidate">
                    <th scope="row">
                      {report.candidate_policy} candidate
                    </th>
                    <td>
                      {candidate.useful}/{candidate.total}
                    </td>
                    <td>{formatInteger(candidate.cost_microusd)}</td>
                    <td>{formatInteger(candidate.cost_per_useful_microusd)}</td>
                  </tr>
                </tbody>
                <tfoot>
                  <tr>
                    <th scope="row">Change</th>
                    <td>{signedOrNone(candidate.useful - baseline.useful)}</td>
                    <td>{formatSignedInteger(costDelta)}</td>
                    <td>{formatSignedInteger(costPerUsefulDelta)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
            <p className="table-note">
              Costs and cost per useful answer are in simulated microdollars. Useful answers are
              counted after the independent label is applied.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
