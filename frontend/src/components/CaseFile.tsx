import type { CaseReview, CapturedAnswer } from '../types';
import {
  buildSourceLineViews,
  caseChangeKind,
  severityLabel,
  taskLabel,
} from '../lib/cases';
import {
  formatAcceptableValue,
  formatAnswer,
  formatInteger,
  prettyJson,
} from '../lib/format';
import {
  CaseChangeBadge,
  GoldBadge,
  LaneChip,
  OutcomeBadge,
  RuntimeBadge,
} from './Badges';
import { RuntimeGoldKey } from './RuntimeGoldKey';
import { SourceLines } from './SourceLines';

interface CaseFileProps {
  caseReview: CaseReview;
  outsideFilters: boolean;
  onResetFilters: () => void;
}

interface CaptureCardProps {
  lane: 'P' | 'F';
  captured: CapturedAnswer;
  policyId: string;
}

function CaptureCard({ lane, captured, policyId }: CaptureCardProps) {
  const laneName = lane === 'P' ? 'Primary lane' : 'Fallback lane';

  return (
    <article className={`capture-card capture-card--${lane}`} aria-label={`Lane ${lane}, ${laneName}`}>
      <header className="capture-card__head">
        <LaneChip lane={lane} />
        <div className="capture-card__title">
          <h5>{laneName}</h5>
          <p>{captured.dispatched ? `Called on ${policyId}` : `Not called on ${policyId}`}</p>
        </div>
      </header>

      <dl className="capture-card__checks">
        <div>
          <dt>Runtime check</dt>
          <dd>
            <RuntimeBadge check={captured.check} showPrefix={false} />
          </dd>
        </div>
        <div>
          <dt>Independent label</dt>
          <dd>
            <GoldBadge outcome={captured.outcome} showPrefix={false} />
          </dd>
        </div>
      </dl>

      {captured.check_detail ? <p className="check-detail">{captured.check_detail}</p> : null}
      {captured.check_codes.length > 0 ? (
        <p className="check-codes">
          Check codes: <code>{captured.check_codes.join(', ')}</code>
        </p>
      ) : null}

      <div className="capture-card__answer">
        <span className="mini-label">Captured answer</span>
        <code>{formatAnswer(captured.answer)}</code>
      </div>

      <details className="raw-output">
        <summary>Raw model output</summary>
        <pre>
          <code>{prettyJson(captured.raw_output)}</code>
        </pre>
      </details>
    </article>
  );
}

export function CaseFile({ caseReview, outsideFilters, onResetFilters }: CaseFileProps) {
  const kind = caseChangeKind(caseReview);
  const policyOrder = caseReview.policy_order;
  const candidatePolicyId = policyOrder.includes('R1')
    ? 'R1'
    : (policyOrder[policyOrder.length - 1] ?? 'R1');
  const baselinePolicyId = policyOrder.includes('R0') ? 'R0' : (policyOrder[0] ?? candidatePolicyId);
  const candidatePolicy = caseReview.policies[candidatePolicyId];
  const baselinePolicy = caseReview.policies[baselinePolicyId];
  const sourceViews = buildSourceLineViews(caseReview);

  return (
    <article
      id="case-file"
      className={`case-file case-file--${kind}`}
      aria-labelledby="case-file-title"
    >
      {outsideFilters ? (
        <div className="case-file__notice" role="status">
          <span>{caseReview.case_id} is outside the current answer filters.</span>
          <button type="button" className="text-button" onClick={onResetFilters}>
            Reset filters
          </button>
        </div>
      ) : null}

      <header className="case-file__header">
        <div className="case-file__topline">
          <p className="case-file__eyebrow">
            Case file <span aria-hidden="true">/</span> {caseReview.case_id}
          </p>
          <CaseChangeBadge caseReview={caseReview} />
        </div>

        <h3 id="case-file-title">{caseReview.title}</h3>

        <dl className="case-file__meta">
          <div>
            <dt>Task</dt>
            <dd>
              <span>{taskLabel(caseReview.task)}</span> <code>{caseReview.task}</code>
            </dd>
          </div>
          <div>
            <dt>Severity</dt>
            <dd>{severityLabel(caseReview.label.severity)}</dd>
          </div>
        </dl>

        <div className="case-outcomes" role="group" aria-label="Outcome change from baseline to candidate">
          <div className="case-outcome">
            <span className="mini-label">{baselinePolicyId} baseline</span>
            <OutcomeBadge outcome={caseReview.case_diff.base_outcome} />
            {baselinePolicy ? (
              <span className="case-outcome__detail">
                {baselinePolicy.served_by ? `lane ${baselinePolicy.served_by}` : 'no lane'} ·{' '}
                {formatInteger(baselinePolicy.cost_microusd)} microdollars
              </span>
            ) : null}
          </div>
          <span className="case-outcome__arrow" aria-hidden="true">
            →
          </span>
          <span className="sr-only">changes to</span>
          <div className="case-outcome case-outcome--candidate">
            <span className="mini-label">{candidatePolicyId} candidate</span>
            <OutcomeBadge outcome={caseReview.case_diff.candidate_outcome} />
            {candidatePolicy ? (
              <span className="case-outcome__detail">
                {candidatePolicy.served_by ? `lane ${candidatePolicy.served_by}` : 'no lane'} ·{' '}
                {formatInteger(candidatePolicy.cost_microusd)} microdollars
              </span>
            ) : null}
          </div>
        </div>
      </header>

      <section className="case-section" aria-labelledby="source-heading">
        <div className="case-section__head">
          <div className="case-section__title">
            <span className="case-section__index" aria-hidden="true">
              01
            </span>
            <h4 id="source-heading">Source lines</h4>
          </div>
          <p>The asked obligation is highlighted against a runtime-valid distractor.</p>
        </div>

        <SourceLines lines={sourceViews} />

        <p className="source-legend">
          <span className="line-flag line-flag--label">Independent label</span>
          marks the obligation the question asks about.
          <span className="line-flag line-flag--distractor">Runtime-valid distractor</span>
          is a real value on a real line that answers something else.
        </p>
      </section>

      <section className="case-section" aria-labelledby="captured-heading">
        <div className="case-section__head">
          <div className="case-section__title">
            <span className="case-section__index" aria-hidden="true">
              02
            </span>
            <h4 id="captured-heading">Captured answers</h4>
          </div>
          <p>
            Both lanes' fixed outputs. Dispatch and outcomes are shown for {candidatePolicyId}; the
            runtime check and the independent label are different instruments.
          </p>
        </div>

        <RuntimeGoldKey />

        {candidatePolicy ? (
          <div className="capture-grid">
            <CaptureCard
              lane="P"
              captured={candidatePolicy.captured.P}
              policyId={candidatePolicyId}
            />
            <CaptureCard
              lane="F"
              captured={candidatePolicy.captured.F}
              policyId={candidatePolicyId}
            />
          </div>
        ) : (
          <p className="empty-note">No captured lanes were published for this case.</p>
        )}
      </section>

      <section className="case-section" aria-labelledby="gold-label-heading">
        <div className="case-section__head">
          <div className="case-section__title">
            <span className="case-section__index" aria-hidden="true">
              03
            </span>
            <h4 id="gold-label-heading">Independent gold label</h4>
          </div>
          <p>The answer key applied after the policy runs. It is never an input to the policy.</p>
        </div>

        <div className="gold-card">
          <dl className="gold-card__fields">
            <div>
              <dt>Intended field</dt>
              <dd>
                <code>{caseReview.label.intended_field}</code>
              </dd>
            </div>
            <div>
              <dt>Acceptable value</dt>
              <dd>{formatAcceptableValue(caseReview.label)}</dd>
            </div>
            <div>
              <dt>Expected action</dt>
              <dd>{caseReview.label.expected_action}</dd>
            </div>
            <div>
              <dt>Severity</dt>
              <dd>{severityLabel(caseReview.label.severity)}</dd>
            </div>
          </dl>

          <ul className="gold-lines" aria-label="Gold label line pairs">
            {caseReview.label.line_pairs.map((pair) => (
              <li key={`${pair.evidence_id}-${pair.role}`}>
                <span className="gold-lines__id">{pair.evidence_id}</span>
                <span className="gold-lines__role">{pair.role}</span>
                <span className="gold-lines__value">“{pair.value}”</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="case-section why-section" aria-labelledby="why-heading">
        <div className="case-section__head">
          <div className="case-section__title">
            <span className="case-section__index" aria-hidden="true">
              04
            </span>
            <h4 id="why-heading">Why it matters</h4>
          </div>
        </div>

        <blockquote className="why-rationale">
          <p>{caseReview.label.rationale}</p>
        </blockquote>

        <ul className="why-list">
          {caseReview.why.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>

        <a className="text-link" href="#trace">
          Inspect this case in the trace <span aria-hidden="true">↓</span>
        </a>
      </section>
    </article>
  );
}
