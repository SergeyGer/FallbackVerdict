import { useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import type { CaseReview, FullAttempt, ReportCaseResult, StudioData } from '../types';
import {
  formatAnswer,
  formatInteger,
  formatMilliseconds,
  getAnswerDetail,
  getAnswerPrimary,
  prettyJson,
  titleCase,
} from '../lib/format';
import { getPolicyReport } from '../lib/report';
import {
  GoldBadge,
  LaneChip,
  OutcomeBadge,
  RuntimeBadge,
} from './Badges';
import { RuntimeGoldKey } from './RuntimeGoldKey';

interface TraceInspectorProps {
  data: StudioData;
  selectedCaseId: string;
  onSelectCase: (caseId: string) => void;
}

interface AttemptItemProps {
  attempt: FullAttempt;
  capturedLaneOutcome: string | undefined;
}

function AttemptItem({ attempt, capturedLaneOutcome }: AttemptItemProps) {
  const laneName = attempt.lane === 'P' ? 'primary lane' : 'fallback lane';

  return (
    <li className="timeline__item">
      <details className="attempt" open>
        <summary className="attempt__summary">
          <span className="attempt__ordinal" aria-hidden="true">
            {attempt.ordinal}
          </span>
          <span className="attempt__content">
            <span className="attempt__headline">
              <LaneChip lane={attempt.lane} />
              <span className="attempt__title">
                Attempt {attempt.ordinal} · {laneName}
              </span>
              {attempt.ordinal > 1 ? <span className="tag tag--second">Second call</span> : null}
              <span className="attempt__metrics">
                {formatInteger(attempt.cost_microusd)} microdollars ·{' '}
                {formatMilliseconds(attempt.elapsed_ms)}
              </span>
            </span>
            <span className="attempt__badges">
              <RuntimeBadge check={attempt.check} />
              {capturedLaneOutcome ? (
                <GoldBadge outcome={capturedLaneOutcome} />
              ) : null}
            </span>
          </span>
        </summary>

        <div className="attempt__body">
          <dl className="field-grid">
            <div>
              <dt>Provider / model</dt>
              <dd>
                <code>{attempt.provider}</code> / <code>{attempt.model}</code>
              </dd>
            </div>
            <div>
              <dt>HTTP status</dt>
              <dd>{attempt.http_status}</dd>
            </div>
            <div>
              <dt>Attempt outcome</dt>
              <dd>{titleCase(attempt.outcome)}</dd>
            </div>
            <div>
              <dt>Trigger reason</dt>
              <dd>
                {attempt.trigger_reason ? <code>{attempt.trigger_reason}</code> : '—'}
              </dd>
            </div>
            <div>
              <dt>Check codes</dt>
              <dd>
                {attempt.check_codes.length > 0 ? (
                  <code>{attempt.check_codes.join(', ')}</code>
                ) : (
                  '—'
                )}
              </dd>
            </div>
            <div>
              <dt>Finish reason</dt>
              <dd>{attempt.finish_reason ?? '—'}</dd>
            </div>
            <div>
              <dt>Call timeout</dt>
              <dd>{formatMilliseconds(attempt.call_timeout_ms)}</dd>
            </div>
            <div>
              <dt>Service time</dt>
              <dd>{formatMilliseconds(attempt.service_ms)}</dd>
            </div>
            <div>
              <dt>Validation time</dt>
              <dd>{formatMilliseconds(attempt.validation_ms)}</dd>
            </div>
            <div>
              <dt>Remaining budget</dt>
              <dd>{formatMilliseconds(attempt.remaining_ms)}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>{attempt.status}</dd>
            </div>
            <div>
              <dt>Dispatched</dt>
              <dd>{attempt.dispatched ? 'Yes' : 'No'}</dd>
            </div>
          </dl>

          {attempt.check_detail ? (
            <p className="check-detail">
              <strong>Runtime check detail:</strong> {attempt.check_detail}
            </p>
          ) : null}

          <div className="attempt__outputs">
            <div>
              <span className="mini-label">Accepted answer</span>
              <code>{formatAnswer(attempt.answer)}</code>
            </div>
            <div>
              <span className="mini-label">Raw output</span>
              <pre>
                <code>{prettyJson(attempt.raw_output)}</code>
              </pre>
            </div>
          </div>
        </div>
      </details>
    </li>
  );
}

interface TracePanelProps {
  caseReview: CaseReview;
  policyId: string;
  result: ReportCaseResult;
}

function TracePanel({ caseReview, policyId, result }: TracePanelProps) {
  const mismatches = (['P', 'F'] as const).flatMap((lane) => {
    const captured = result.captured[lane];
    if (!captured || !captured.dispatched) return [];
    if (captured.check.toUpperCase() === 'PASS' && captured.outcome !== 'useful') {
      return [{ lane, outcome: captured.outcome }];
    }
    return [];
  });

  return (
    <>
      <dl className="route-strip" aria-label={`Route summary for ${caseReview.case_id} under ${policyId}`}>
        <div>
          <dt>Route reason</dt>
          <dd>
            <code>{result.route_reason}</code>
          </dd>
        </div>
        <div>
          <dt>Terminal</dt>
          <dd>{result.terminal}</dd>
        </div>
        <div>
          <dt>Served by</dt>
          <dd>{result.served_by ? `Lane ${result.served_by}` : 'No lane'}</dd>
        </div>
        <div>
          <dt>Fallback</dt>
          <dd>
            {result.fallback_called ? 'Called' : 'Not called'}
            {result.fallback_reason ? (
              <>
                {' '}
                · <code>{result.fallback_reason}</code>
              </>
            ) : null}
          </dd>
        </div>
        <div>
          <dt>Cost</dt>
          <dd>{formatInteger(result.cost_microusd)} microdollars</dd>
        </div>
        <div>
          <dt>Elapsed</dt>
          <dd>{formatMilliseconds(result.elapsed_ms)}</dd>
        </div>
        <div>
          <dt>Within deadline</dt>
          <dd>{result.within_deadline ? 'Yes' : 'No'}</dd>
        </div>
        <div>
          <dt>Attempts</dt>
          <dd>{result.attempts.length}</dd>
        </div>
      </dl>

      <div className="reconciled-row">
        <div className="reconciled-answer">
          <span className="mini-label">Reconciled answer</span>
          <div className="reconciled-answer__line">
            <strong>{getAnswerPrimary(result.answer)}</strong>
            {getAnswerDetail(result.answer) ? (
              <span>{getAnswerDetail(result.answer)}</span>
            ) : null}
          </div>
          <p className="reconciled-answer__meta">
            {result.served_by ? `Served by lane ${result.served_by}` : 'No lane served'}
            {result.within_deadline ? '' : ' · outside deadline'}
          </p>
        </div>
        <div className="reconciled-outcome">
          <span className="mini-label">Policy outcome</span>
          <OutcomeBadge outcome={result.outcome} />
        </div>
      </div>

      {mismatches.length > 0 ? (
        <p className="trace-mismatch" role="note">
          <strong>Runtime-valid is not the same as useful.</strong>{' '}
          {mismatches.map((mismatch, index) => (
            <span key={mismatch.lane}>
              {index > 0 ? ' ' : ''}
              Lane {mismatch.lane} passes the runtime check but the independent label marks the
              response <strong>{titleCase(mismatch.outcome)}</strong>.
            </span>
          ))}{' '}
          The validator cannot see which obligation the question asked about.
        </p>
      ) : null}

      <div className="timeline-head">
        <h4 id={`trace-attempts-${policyId}`}>Attempt timeline</h4>
        <p>Expand or collapse an attempt to inspect its fields and raw output.</p>
      </div>

      <ol
        className="timeline"
        aria-labelledby={`trace-attempts-${policyId}`}
      >
        {result.attempts.map((attempt) => {
          const lane = attempt.lane === 'F' ? 'F' : attempt.lane === 'P' ? 'P' : null;
          const capturedLane = lane ? result.captured[lane] : undefined;
          return (
            <AttemptItem
              key={`${policyId}-${attempt.ordinal}-${attempt.lane}`}
              attempt={attempt}
              capturedLaneOutcome={capturedLane?.outcome}
            />
          );
        })}
      </ol>

      <section className="trace-captures" aria-labelledby={`trace-captures-${policyId}`}>
        <div className="timeline-head">
          <h4 id={`trace-captures-${policyId}`}>Captured answers</h4>
          <p>Fixed model outputs for both lanes. Dispatch differs by policy.</p>
        </div>
        <div className="trace-captures__grid">
          {(['P', 'F'] as const).map((lane) => {
            const captured = result.captured[lane];
            return (
              <article className="trace-capture" key={lane} aria-label={`Captured lane ${lane}`}>
                <header className="trace-capture__head">
                  <LaneChip lane={lane} />
                  <span>{captured.dispatched ? 'Dispatched' : 'Not dispatched'}</span>
                </header>
                <div className="trace-capture__badges">
                  <RuntimeBadge check={captured.check} />
                  <GoldBadge outcome={captured.outcome} />
                </div>
                {captured.check_detail ? (
                  <p className="check-detail">{captured.check_detail}</p>
                ) : null}
                <code className="trace-capture__answer">{formatAnswer(captured.answer)}</code>
                <details className="raw-output">
                  <summary>Raw output</summary>
                  <pre>
                    <code>{prettyJson(captured.raw_output)}</code>
                  </pre>
                </details>
              </article>
            );
          })}
        </div>
      </section>
    </>
  );
}

export function TraceInspector({ data, selectedCaseId, onSelectCase }: TraceInspectorProps) {
  const [activePolicy, setActivePolicy] = useState('R1');
  const cases = data.cases;
  const selectedCase =
    cases.find((caseReview) => caseReview.case_id === selectedCaseId) ??
    cases.find((caseReview) => caseReview.case_id === data.initial_case) ??
    cases[0];

  const knownPolicies = selectedCase
    ? selectedCase.policy_order.filter((policyId) => getPolicyReport(data.report, policyId))
    : [];
  const policyOrder =
    knownPolicies.length > 0
      ? knownPolicies
      : [data.report.base_policy, data.report.candidate_policy];
  const effectivePolicy = policyOrder.includes(activePolicy)
    ? activePolicy
    : (policyOrder[policyOrder.length - 1] ?? data.report.candidate_policy);

  function handleTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;

    event.preventDefault();
    let nextIndex = index;
    if (event.key === 'ArrowLeft') nextIndex = (index - 1 + policyOrder.length) % policyOrder.length;
    if (event.key === 'ArrowRight') nextIndex = (index + 1) % policyOrder.length;
    if (event.key === 'Home') nextIndex = 0;
    if (event.key === 'End') nextIndex = policyOrder.length - 1;

    const nextPolicy = policyOrder[nextIndex];
    if (!nextPolicy) return;
    setActivePolicy(nextPolicy);
    document.getElementById(`trace-tab-${nextPolicy}`)?.focus();
  }

  if (!selectedCase) return null;

  return (
    <section id="trace" className="section trace-section" aria-labelledby="trace-title">
      <div className="wrap">
        <header className="section-head">
          <p className="kicker">
            <span className="kicker__no">03</span>
            Trace inspector
          </p>
          <h2 id="trace-title">Follow the calls, not the summary.</h2>
          <p className="section-dek">
            The selected case follows you here. Switch between baseline R0 and candidate R1, then
            open each attempt to see its lane, runtime check, cost, elapsed time, trigger, route,
            and capture. The tag on each attempt is the independent label for that lane.
          </p>
        </header>

        <div className="trace-shell">
          <div className="trace-toolbar">
            <div className="filter-field trace-case-picker">
              <label className="filter-label" htmlFor="trace-case-select">
                Case
              </label>
              <select
                id="trace-case-select"
                value={selectedCase.case_id}
                onChange={(event) => onSelectCase(event.target.value)}
              >
                {cases.map((caseReview) => (
                  <option key={caseReview.case_id} value={caseReview.case_id}>
                    {caseReview.title}
                  </option>
                ))}
              </select>
            </div>

            <div className="trace-policy">
              <span className="filter-label" id="trace-policy-label">
                Policy
              </span>
              <div className="tabs" role="tablist" aria-labelledby="trace-policy-label">
                {policyOrder.map((policyId, index) => {
                  const isActive = policyId === effectivePolicy;
                  const role =
                    policyId === data.report.base_policy
                      ? 'baseline'
                      : policyId === data.report.candidate_policy
                        ? 'candidate'
                        : 'policy';
                  return (
                    <button
                      key={policyId}
                      type="button"
                      role="tab"
                      id={`trace-tab-${policyId}`}
                      className="tab"
                      aria-selected={isActive}
                      aria-controls={`trace-panel-${policyId}`}
                      tabIndex={isActive ? 0 : -1}
                      onClick={() => setActivePolicy(policyId)}
                      onKeyDown={(event) => handleTabKeyDown(event, index)}
                    >
                      {policyId}
                      <span className="tab__role">{role}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <RuntimeGoldKey />

          {policyOrder.map((policyId) => {
            const policyReport = getPolicyReport(data.report, policyId);
            const result = policyReport?.cases[selectedCase.case_id];
            const isActive = policyId === effectivePolicy;

            return (
              <div
                key={policyId}
                id={`trace-panel-${policyId}`}
                className="trace-panel"
                role="tabpanel"
                aria-labelledby={`trace-tab-${policyId}`}
                hidden={!isActive}
                tabIndex={0}
              >
                {result ? (
                  <TracePanel
                    caseReview={selectedCase}
                    policyId={policyId}
                    result={result}
                  />
                ) : (
                  <p className="empty-note">
                    No report entry was published for {selectedCase.case_id} under {policyId}.
                  </p>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
