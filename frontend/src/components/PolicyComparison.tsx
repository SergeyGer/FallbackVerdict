import { useState } from 'react';
import type { AffectedCase, StudioData } from '../types';
import {
  formatAnswer,
  formatIdList,
  formatInteger,
  formatSignedInteger,
} from '../lib/format';
import { buildScenarioComparison } from '../lib/scenarios';
import { verdictTone } from '../lib/report';
import { OutcomeBadge, VerdictChip } from './Badges';
import { CaseLink } from './CaseLink';

interface PolicyComparisonProps {
  data: StudioData;
  onOpenCase: (caseId: string) => void;
}

function moveLabel(value: number, unit?: string): string {
  if (value === 0) return 'no change';
  return `${formatSignedInteger(value)}${unit ? ` ${unit}` : ''}`;
}

function ChangeRow({
  affected,
  activeLabel,
  gained,
  lost,
  onOpenCase,
}: {
  affected: AffectedCase;
  activeLabel: string;
  gained: Set<string>;
  lost: Set<string>;
  onOpenCase: (caseId: string) => void;
}) {
  const { before, after } = affected;
  const isGain = gained.has(affected.case_id);
  const isLoss = lost.has(affected.case_id);
  const tagLabel = isGain
    ? 'Gained vs R1 as proposed'
    : isLoss
      ? 'Lost vs R1 as proposed'
      : 'Route or cost changed';

  return (
    <li className="change-item">
      <div className="change-item__head">
        <CaseLink
          caseId={affected.case_id}
          onOpenCase={onOpenCase}
          className="case-id-link"
        >
          {affected.case_id}
        </CaseLink>
        {affected.critical ? <span className="tag tag--critical">Critical</span> : null}
        <span
          className={`tag ${isGain ? 'tag--gain' : isLoss ? 'tag--loss' : 'tag--neutral'}`}
        >
          {tagLabel}
        </span>
      </div>

      <div className="change-item__states">
        <div className="change-state">
          <span className="mini-label">R1 as proposed</span>
          <OutcomeBadge outcome={before.outcome} />
          <span className="change-state__meta">
            {before.served_by ? `lane ${before.served_by}` : 'no lane'} ·{' '}
            {formatInteger(before.cost_microusd)} microdollars
          </span>
          <code className="change-state__answer">{formatAnswer(before.answer)}</code>
          <span className="change-state__route">
            <code>{before.route_reason}</code>
          </span>
        </div>

        <span className="change-item__arrow" aria-hidden="true">
          →
        </span>
        <span className="sr-only"> changes to </span>

        <div className="change-state change-state--after">
          <span className="mini-label">{activeLabel}</span>
          <OutcomeBadge outcome={after.outcome} />
          <span className="change-state__meta">
            {after.served_by ? `lane ${after.served_by}` : 'no lane'} ·{' '}
            {formatInteger(after.cost_microusd)} microdollars
          </span>
          <code className="change-state__answer">{formatAnswer(after.answer)}</code>
          <span className="change-state__route">
            <code>{after.route_reason}</code>
          </span>
        </div>
      </div>
    </li>
  );
}

export function PolicyComparison({ data, onOpenCase }: PolicyComparisonProps) {
  const [scenarioId, setScenarioId] = useState('as_proposed');
  const baseline = data.scenarios.find((scenario) => scenario.id === 'as_proposed') ?? data.scenarios[0];
  const active = data.scenarios.find((scenario) => scenario.id === scenarioId) ?? baseline;

  if (!baseline || !active) return null;

  const comparison = buildScenarioComparison(active, baseline);
  const gained = new Set(comparison.gained);
  const lost = new Set(comparison.lost);
  const fallbackDelta = comparison.newSide.fallbackCalls - comparison.oldSide.fallbackCalls;

  function selectScenario(nextId: string) {
    if (data.scenarios.some((scenario) => scenario.id === nextId)) {
      setScenarioId(nextId);
    }
  }

  return (
    <section id="compare" className="section compare-section" aria-labelledby="compare-title">
      <div className="wrap">
        <header className="section-head">
          <p className="kicker">
            <span className="kicker__no">04</span>
            Policy comparison
          </p>
          <h2 id="compare-title">Change one setting. Watch the trade move.</h2>
          <p className="section-dek">
            Every number below comes from a precomputed scenario: R1 as proposed, the soft trigger
            disabled, a one-attempt limit, or a 1,100 ms deadline. Choose one permitted deviation.
            The page never combines settings, recalculates a policy, or infers an unlisted result.
          </p>
        </header>

        <div className="comparison-layout">
          <aside className="comparison-controls" aria-labelledby="comparison-controls-title">
            <div className="comparison-controls__head">
              <span className="evidence-stamp evidence-stamp--amber">Precomputed</span>
              <h3 id="comparison-controls-title">One change at a time</h3>
              <p>
                Pick one permitted deviation from R1 as proposed. Choosing another setting replaces
                the current deviation; settings are never combined here.
              </p>
            </div>

            <div className="setting-list">
              {data.controls.map((control) => {
                const activeForControl =
                  active.field === control.field ? active.id : 'as_proposed';

                return (
                  <fieldset className="setting" key={control.field}>
                    <legend className="setting__legend">{control.label}</legend>
                    <div className="segmented">
                      {control.options.map((option) => {
                        const inputId = `scenario-${control.field}-${option.scenario}`;
                        const checked = option.scenario === activeForControl;
                        return (
                          <label className="segment" key={option.scenario} htmlFor={inputId}>
                            <input
                              id={inputId}
                              className="segment__input"
                              type="radio"
                              name={`control-${control.field}`}
                              value={option.scenario}
                              checked={checked}
                              onChange={() => selectScenario(option.scenario)}
                            />
                            <span className="segment__label">{option.label}</span>
                          </label>
                        );
                      })}
                    </div>
                  </fieldset>
                );
              })}
            </div>

            <button
              type="button"
              className="button button--ghost-light comparison-reset"
              onClick={() => setScenarioId('as_proposed')}
              disabled={comparison.isBaseline}
            >
              Reset to R1 as proposed
            </button>

            <p className="comparison-controls__note">
              Only scenarios shipped in <code>studio.json</code> are available. Results are read from
              their precomputed summaries, never inferred.
            </p>
          </aside>

          <div className="comparison-results">
            <p className="sr-only" aria-live="polite">
              {comparison.liveSummary}
            </p>

            <div className="scenario-head">
              <div>
                <p className="scenario-head__eyebrow">Counterfactual</p>
                <h3>{active.label}</h3>
                <p className="scenario-head__description">{active.description}</p>
              </div>
              <div className="scenario-head__tags">
                <span className="tag">Precomputed · not recalculated</span>
                <span className="tag tag--sim">Simulated timing</span>
              </div>
            </div>

            <div className="verdict-pair">
              <div
                className={`verdict-card verdict-card--old verdict-card--${verdictTone(comparison.oldSide.verdict)}`}
                role="group"
                aria-label={`Old verdict for ${comparison.oldLabel}: ${comparison.oldSide.verdict}`}
              >
                <span className="mini-label">Old verdict</span>
                <span className="verdict-card__scenario">{comparison.oldLabel}</span>
                <VerdictChip verdict={comparison.oldSide.verdict} />
                <div className="verdict-card__reasons">
                  {comparison.oldSide.reasons.length > 0 ? (
                    comparison.oldSide.reasons.map((code) => (
                      <code key={code} className="reason-code reason-code--small">
                        {code}
                      </code>
                    ))
                  ) : (
                    <span className="verdict-card__none">No blocking reasons</span>
                  )}
                </div>
                {comparison.oldSide.incompleteReasons.length > 0 ? (
                  <p className="verdict-card__incomplete">
                    <span className="mini-label">Still incomplete</span>{' '}
                    {comparison.oldSide.incompleteReasons.join(', ')}
                  </p>
                ) : null}
              </div>

              <span className="verdict-pair__arrow" aria-hidden="true">
                →
              </span>
              <span className="sr-only"> changes to </span>

              <div
                className={`verdict-card verdict-card--new verdict-card--${verdictTone(comparison.newSide.verdict)}`}
                role="group"
                aria-label={`New verdict for ${comparison.newLabel}: ${comparison.newSide.verdict}`}
              >
                <span className="mini-label">New verdict</span>
                <span className="verdict-card__scenario">{comparison.newLabel}</span>
                <VerdictChip verdict={comparison.newSide.verdict} />
                <div className="verdict-card__reasons">
                  {comparison.newSide.reasons.length > 0 ? (
                    comparison.newSide.reasons.map((code) => (
                      <code key={code} className="reason-code reason-code--small">
                        {code}
                      </code>
                    ))
                  ) : (
                    <span className="verdict-card__none">No blocking reasons</span>
                  )}
                </div>
                {comparison.newSide.incompleteReasons.length > 0 ? (
                  <p className="verdict-card__incomplete">
                    <span className="mini-label">Still incomplete</span>{' '}
                    {comparison.newSide.incompleteReasons.join(', ')}
                  </p>
                ) : null}
              </div>
            </div>

            <p className="scenario-takeaway">{comparison.takeaway}</p>

            <div className="scenario-metrics">
              <div className="scenario-metric">
                <span className="mini-label">Useful answers</span>
                <span className="scenario-metric__values">
                  <strong>
                    {comparison.oldSide.useful}/{comparison.oldSide.total}
                  </strong>
                  <span aria-hidden="true">→</span>
                  <span className="sr-only"> changes to </span>
                  <strong>
                    {comparison.newSide.useful}/{comparison.newSide.total}
                  </strong>
                </span>
                <span className="scenario-metric__delta">
                  {moveLabel(comparison.usefulDelta, 'useful answers')}
                </span>
              </div>

              <div className="scenario-metric">
                <span className="mini-label">Simulated cost</span>
                <span className="scenario-metric__values">
                  <strong>{formatInteger(comparison.oldSide.cost)}</strong>
                  <span aria-hidden="true">→</span>
                  <span className="sr-only"> changes to </span>
                  <strong>{formatInteger(comparison.newSide.cost)}</strong>
                </span>
                <span className="scenario-metric__delta">
                  {moveLabel(comparison.costDelta, 'microdollars')}
                </span>
              </div>

              <div className="scenario-metric">
                <span className="mini-label">Cost per useful</span>
                <span className="scenario-metric__values">
                  <strong>{formatInteger(comparison.oldSide.costPerUseful)}</strong>
                  <span aria-hidden="true">→</span>
                  <span className="sr-only"> changes to </span>
                  <strong>{formatInteger(comparison.newSide.costPerUseful)}</strong>
                </span>
                <span className="scenario-metric__delta">
                  {moveLabel(comparison.costPerUsefulDelta, 'microdollars')}
                </span>
              </div>

              <div className="scenario-metric">
                <span className="mini-label">Fallback calls</span>
                <span className="scenario-metric__values">
                  <strong>{comparison.oldSide.fallbackCalls}</strong>
                  <span aria-hidden="true">→</span>
                  <span className="sr-only"> changes to </span>
                  <strong>{comparison.newSide.fallbackCalls}</strong>
                </span>
                <span className="scenario-metric__delta">
                  {moveLabel(fallbackDelta, 'calls')}
                </span>
              </div>
            </div>

            <div className="impact-grid">
              <div className="impact-card impact-card--gain">
                <div className="impact-card__head">
                  <span className="mini-label">Candidate gains</span>
                  <span className="impact-card__caption">relative to R1 as proposed</span>
                </div>
                <p className="impact-card__values">
                  {comparison.gained.length > 0 ? (
                    comparison.gained.map((caseId, index) => (
                      <span key={caseId}>
                        {index > 0 ? <span aria-hidden="true"> · </span> : null}
                        <CaseLink
                          caseId={caseId}
                          onOpenCase={onOpenCase}
                          className="case-id-link"
                        >
                          {caseId}
                        </CaseLink>
                      </span>
                    ))
                  ) : (
                    <span className="impact-card__none">None</span>
                  )}
                </p>
              </div>

              <div className="impact-card impact-card--loss">
                <div className="impact-card__head">
                  <span className="mini-label">Candidate losses</span>
                  <span className="impact-card__caption">relative to R1 as proposed</span>
                </div>
                <p className="impact-card__values">
                  {comparison.lost.length > 0 ? (
                    comparison.lost.map((caseId, index) => (
                      <span key={caseId}>
                        {index > 0 ? <span aria-hidden="true"> · </span> : null}
                        <CaseLink
                          caseId={caseId}
                          onOpenCase={onOpenCase}
                          className="case-id-link"
                        >
                          {caseId}
                        </CaseLink>
                      </span>
                    ))
                  ) : (
                    <span className="impact-card__none">None</span>
                  )}
                </p>
              </div>
            </div>

            <div className="changed-outcomes">
              <div className="changed-outcomes__head">
                <h4>Changed outcomes</h4>
                <p>
                  Affected case IDs:{' '}
                  {comparison.affectedIds.length > 0
                    ? formatIdList(comparison.affectedIds)
                    : 'none'}
                  .
                </p>
              </div>

              {comparison.affected.length > 0 ? (
                <ul className="change-list">
                  {comparison.affected.map((affected) => (
                    <ChangeRow
                      key={affected.case_id}
                      affected={affected}
                      activeLabel={active.label}
                      gained={gained}
                      lost={lost}
                      onOpenCase={onOpenCase}
                    />
                  ))}
                </ul>
              ) : (
                <p className="empty-note">
                  No case outcomes change under this scenario: this is R1 as proposed.
                </p>
              )}
            </div>

            <div className="simulation-note" role="note">
              <div className="simulation-note__head">
                <span className="evidence-stamp evidence-stamp--amber">Simulated timing</span>
                <span className="tag">Not measured data</span>
              </div>
              <p>{data.timing.notes}</p>
              <p className="simulation-note__meta">
                Clock model <code>{data.timing.clock_model}</code> · fixed gateway overhead{' '}
                {data.timing.fixed_gateway_overhead_ms} ms · validation{' '}
                {data.timing.validation_ms_per_attempt} ms per attempt · cost unit{' '}
                <code>{data.price_card.unit}</code>. All costs are simulated microdollars; every
                scenario result is precomputed and no measured latency or spend is implied.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
