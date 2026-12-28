import { caseChangeKind, changeLabel } from '../lib/cases';
import type { ChangeKind } from '../lib/cases';
import { titleCase } from '../lib/format';
import { outcomeTone, verdictTone } from '../lib/report';
import type { CaseReview } from '../types';

export function VerdictChip({ verdict }: { verdict: string }) {
  return <span className={`verdict-chip verdict-chip--${verdictTone(verdict)}`}>{verdict}</span>;
}

export function OutcomeBadge({ outcome }: { outcome: string }) {
  return (
    <span className={`outcome-badge outcome-badge--${outcomeTone(outcome)}`}>
      {titleCase(outcome)}
    </span>
  );
}

/** The deterministic validator result. Never confuse this with the gold label. */
export function RuntimeBadge({
  check,
  showPrefix = true,
}: {
  check: string;
  showPrefix?: boolean;
}) {
  const passed = check.toUpperCase() === 'PASS';
  return (
    <span className={`runtime-chip ${passed ? 'runtime-chip--pass' : 'runtime-chip--flag'}`}>
      {showPrefix ? (
        <>
          <span className="runtime-chip__prefix">Runtime check:</span>{' '}
        </>
      ) : null}
      <span className="runtime-chip__value">{check}</span>
    </span>
  );
}

/** The authored gold outcome used for evaluation. */
export function GoldBadge({
  outcome,
  showPrefix = true,
}: {
  outcome: string;
  showPrefix?: boolean;
}) {
  return (
    <span className={`gold-chip gold-chip--${outcomeTone(outcome)}`}>
      {showPrefix ? (
        <>
          <span className="gold-chip__prefix">Independent label:</span>{' '}
        </>
      ) : null}
      <span className="gold-chip__value">{titleCase(outcome)}</span>
    </span>
  );
}

export function LaneChip({ lane }: { lane: string }) {
  return (
    <span className={`lane-chip lane-chip--${lane}`}>
      <span className="sr-only">Lane </span>
      {lane}
    </span>
  );
}

export function ChangeBadge({ kind, critical = false }: { kind: ChangeKind; critical?: boolean }) {
  return (
    <span className={`change-badge change-badge--${kind}`}>
      {changeLabel(kind)}
      {critical ? ' · critical' : ''}
    </span>
  );
}

export function CaseChangeBadge({ caseReview }: { caseReview: CaseReview }) {
  return (
    <ChangeBadge
      kind={caseChangeKind(caseReview)}
      critical={caseReview.label.critical}
    />
  );
}
