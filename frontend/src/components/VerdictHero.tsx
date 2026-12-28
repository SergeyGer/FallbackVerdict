import type { ReactNode } from 'react';
import type { StudioData } from '../types';
import {
  formatIdList,
  formatInteger,
  formatPolicyValue,
  formatSignedInteger,
  formatSignedPercent,
  percentChange,
  titleCase,
} from '../lib/format';
import { buildProfileRows, buildReasonViews } from '../lib/report';
import { CaseLink } from './CaseLink';

interface VerdictHeroProps {
  data: StudioData;
  onOpenCase: (caseId: string) => void;
}

const DOSSIER_PROFILE_KEYS = ['fixture_replay', 'real_model_study', 'cloud_profile'];

export function VerdictHero({ data, onOpenCase }: VerdictHeroProps) {
  const report = data.report;
  const baseline = report.R0;
  const candidate = report.R1;

  const blockerId = report.critical_wrong[0] ?? report.losses[0] ?? data.initial_case;
  const blockerCase = data.cases.find((caseReview) => caseReview.case_id === blockerId);
  const reasonViews = buildReasonViews(report);
  const dossierProfileRows = buildProfileRows(data.profile_status).filter((row) =>
    DOSSIER_PROFILE_KEYS.includes(row.key),
  );

  const usefulSame = baseline.useful === candidate.useful;
  const usefulDelta = candidate.useful - baseline.useful;
  const costDelta = candidate.cost_microusd - baseline.cost_microusd;
  const costPercent = percentChange(candidate.cost_microusd, baseline.cost_microusd);
  const costPerUsefulDelta =
    candidate.cost_per_useful_microusd - baseline.cost_per_useful_microusd;
  const costPerUsefulPercent = percentChange(
    candidate.cost_per_useful_microusd,
    baseline.cost_per_useful_microusd,
  );

  const headlineParts = [
    usefulSame
      ? 'Same useful score.'
      : candidate.useful > baseline.useful
        ? 'More useful answers.'
        : 'Fewer useful answers.',
    costDelta > 0 ? 'More cost.' : costDelta < 0 ? 'Less cost.' : 'Flat cost.',
    report.critical_wrong.length === 1
      ? 'One critical answer made wrong.'
      : report.critical_wrong.length > 1
        ? `${report.critical_wrong.length} critical answers made wrong.`
        : 'No critical wrong answer.',
  ];
  const headline = headlineParts.join(' ');

  const lossTransitions = report.losses
    .map((caseId) => {
      const before = report.R0.cases[caseId];
      const after = report.R1.cases[caseId];
      return before && after ? `${caseId} from ${before.outcome} to ${after.outcome}` : caseId;
    })
    .filter(Boolean);

  const gainText =
    report.gains.length > 0 ? `rescues ${formatIdList(report.gains)}` : 'rescues no case';
  const lossText =
    lossTransitions.length > 0
      ? `but flips ${formatIdList(lossTransitions)}`
      : report.losses.length > 0
        ? `but loses ${formatIdList(report.losses)}`
        : 'and loses no case';

  const usefulSentence = usefulSame
    ? `Useful answers stay at ${candidate.useful}/${candidate.total}`
    : `Useful answers move from ${baseline.useful}/${baseline.total} to ${candidate.useful}/${candidate.total}`;

  const costSentence =
    costDelta > 0
      ? `simulated spend rises from ${formatInteger(baseline.cost_microusd)} to ${formatInteger(candidate.cost_microusd)} microdollars`
      : costDelta < 0
        ? `simulated spend falls from ${formatInteger(baseline.cost_microusd)} to ${formatInteger(candidate.cost_microusd)} microdollars`
        : `simulated spend stays at ${formatInteger(candidate.cost_microusd)} microdollars`;

  let policyChangeNode: ReactNode;
  if (report.policy_diff.length === 1) {
    const diff = report.policy_diff[0];
    policyChangeNode = (
      <>
        The only policy change is <code>{diff.field}</code>:{' '}
        <span className="policy-value">{formatPolicyValue(diff.base)}</span>
        <span aria-hidden="true"> → </span>
        <span className="sr-only"> changes to </span>
        <span className="policy-value policy-value--next">{formatPolicyValue(diff.candidate)}</span>.
      </>
    );
  } else if (report.policy_diff.length > 1) {
    policyChangeNode = (
      <>The policy diff changes {formatIdList(report.policy_diff.map((diff) => diff.field))}.</>
    );
  } else {
    policyChangeNode = <>No policy fields differ.</>;
  }

  return (
    <section id="verdict" className="hero" aria-labelledby="verdict-title">
      <div className="wrap hero-grid">
        <div className="hero-main">
          <p className="kicker">
            <span className="kicker__rule" aria-hidden="true" />
            Decision review · {data.bundle_id} · {report.base_policy} → {report.candidate_policy}
          </p>

          <div className="hero-lockup">
            <h1 id="verdict-title" className="verdict-stamp">
              <span className="sr-only">Verdict: </span>
              {report.verdict}
            </h1>
            <div className="hero-headline-block">
              <p className="hero-case-label">
                Candidate {report.candidate_policy} · promotion review
              </p>
              <p className="hero-headline">{headline}</p>
            </div>
          </div>

          {blockerCase ? (
            <p className="hero-blocker">
              <span className="hero-blocker__label">Critical blocker</span>
              <CaseLink
                caseId={blockerCase.case_id}
                onOpenCase={onOpenCase}
                className="hero-blocker__id"
              >
                {blockerCase.case_id}
              </CaseLink>
              <span className="hero-blocker__detail">
                {titleCase(blockerCase.case_diff.base_outcome)} on {report.base_policy} →{' '}
                {titleCase(blockerCase.case_diff.candidate_outcome)} on {report.candidate_policy}
              </span>
            </p>
          ) : null}

          <div
            className="hero-metrics"
            role="group"
            aria-labelledby="hero-metrics-label"
          >
            <span id="hero-metrics-label" className="sr-only">
              Scoreboard: {report.base_policy} baseline versus {report.candidate_policy} candidate
            </span>

            <div className="hero-metric">
              <span className="mini-label">Useful answers</span>
              <span className="hero-metric__values">
                <span className="hero-metric__policy">{report.base_policy}</span>
                <strong>
                  {baseline.useful}/{baseline.total}
                </strong>
                <span className="hero-metric__arrow" aria-hidden="true">
                  →
                </span>
                <span className="sr-only"> to </span>
                <span className="hero-metric__policy hero-metric__policy--candidate">
                  {report.candidate_policy}
                </span>
                <strong>
                  {candidate.useful}/{candidate.total}
                </strong>
              </span>
              <span className="hero-metric__meta">
                {usefulDelta === 0
                  ? 'No change in useful answers'
                  : `${formatSignedInteger(usefulDelta)} useful answers`}
              </span>
            </div>

            <div
              className={`hero-metric${
                costDelta > 0 ? ' hero-metric--up' : costDelta < 0 ? ' hero-metric--down' : ''
              }`}
            >
              <span className="mini-label">Simulated cost</span>
              <span className="hero-metric__values">
                <span className="hero-metric__policy">{report.base_policy}</span>
                <strong>{formatInteger(baseline.cost_microusd)}</strong>
                <span className="hero-metric__arrow" aria-hidden="true">
                  →
                </span>
                <span className="sr-only"> to </span>
                <span className="hero-metric__policy hero-metric__policy--candidate">
                  {report.candidate_policy}
                </span>
                <strong>{formatInteger(candidate.cost_microusd)}</strong>
              </span>
              <span className="hero-metric__meta">
                microdollars
                {costPercent !== null ? ` · ${formatSignedPercent(costPercent)}` : ''}
              </span>
            </div>

            <div
              className={`hero-metric${
                costPerUsefulDelta > 0
                  ? ' hero-metric--up'
                  : costPerUsefulDelta < 0
                    ? ' hero-metric--down'
                    : ''
              }`}
            >
              <span className="mini-label">Cost per useful</span>
              <span className="hero-metric__values">
                <span className="hero-metric__policy">{report.base_policy}</span>
                <strong>{formatInteger(baseline.cost_per_useful_microusd)}</strong>
                <span className="hero-metric__arrow" aria-hidden="true">
                  →
                </span>
                <span className="sr-only"> to </span>
                <span className="hero-metric__policy hero-metric__policy--candidate">
                  {report.candidate_policy}
                </span>
                <strong>{formatInteger(candidate.cost_per_useful_microusd)}</strong>
              </span>
              <span className="hero-metric__meta">
                microdollars
                {costPerUsefulPercent !== null
                  ? ` · ${formatSignedPercent(costPerUsefulPercent)}`
                  : ''}
              </span>
            </div>
          </div>

          <p className="hero-lede">
            {policyChangeNode} It {gainText} {lossText}. {usefulSentence} while {costSentence}.
          </p>

          {blockerCase ? (
            <aside className="hero-note" aria-label={`Why ${blockerCase.case_id} fails`}>
              <span className="hero-note__label">Why {blockerCase.case_id} fails</span>
              <p>{blockerCase.label.rationale}</p>
            </aside>
          ) : null}

          {reasonViews.length > 0 ? (
            <ul className="reason-list" aria-label="Blocking reasons">
              {reasonViews.map((reason) => (
                <li className="reason-list__item" key={reason.code}>
                  <code className="reason-code">{reason.code}</code>
                  <span className="reason-description">{reason.description}</span>
                </li>
              ))}
            </ul>
          ) : null}

          <div className="hero-actions">
            <CaseLink
              caseId={blockerId}
              onOpenCase={onOpenCase}
              className="button button--primary"
            >
              Open {blockerId} case file
            </CaseLink>
            <a className="button button--secondary" href="#compare">
              Test a one-setting change
            </a>
          </div>
        </div>

        <aside className="dossier" aria-labelledby="dossier-title">
          <div className="dossier__head">
            <span className="dossier__eyebrow">Review dossier</span>
            <span className="dossier__candidate">Candidate {report.candidate_policy}</span>
          </div>
          <h2 id="dossier-title" className="dossier__title">
            {report.policy_diff.length === 1 ? 'One field moves.' : 'The policy changes.'}
          </h2>

          <div className="dossier__diffs">
            {report.policy_diff.map((diff) => (
              <div className="dossier-diff" key={diff.field}>
                <code className="dossier-diff__field">{diff.field}</code>
                <p className="dossier-diff__values">
                  <span>{formatPolicyValue(diff.base)}</span>
                  <span className="dossier-diff__arrow" aria-hidden="true">
                    →
                  </span>
                  <span className="sr-only"> changes to </span>
                  <span className="dossier-diff__next">{formatPolicyValue(diff.candidate)}</span>
                </p>
              </div>
            ))}
          </div>

          <div className="dossier__evidence">
            <span className="evidence-stamp evidence-stamp--amber">
              {titleCase(data.evidence_type)}
            </span>
            <p className="dossier__evidence-label">{data.evidence_label}</p>
            <p className="dossier__review">{data.review_status}</p>
          </div>

          <dl className="dossier__status">
            {dossierProfileRows.map((row) => (
              <div key={row.key}>
                <dt>{row.label}</dt>
                <dd>
                  <span className={`status-pill status-pill--${row.tone}`}>{row.status}</span>
                </dd>
              </div>
            ))}
          </dl>

          <p className="dossier__footnote">
            Preview only. No model inference, measured spend, or measured latency is implied.
          </p>
        </aside>
      </div>

    </section>
  );
}
