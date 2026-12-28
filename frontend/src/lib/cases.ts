import type { CapturedAnswer, CaseReview, SourceLine } from '../types';
import { titleCase } from './format';

export type ChangeFilter = 'all' | 'gain' | 'loss' | 'unchanged';
export type ChangeKind = 'gain' | 'loss' | 'unchanged';

export interface CaseFilters {
  change: ChangeFilter;
  task: string;
  severity: string;
}

export const DEFAULT_FILTERS: CaseFilters = {
  change: 'all',
  task: 'all',
  severity: 'all',
};

export const TASK_LABELS: Record<string, string> = {
  payment_days_v1: 'Payment window',
  invoice_due_v1: 'Amount due',
};

export function taskLabel(task: string): string {
  return TASK_LABELS[task] ?? titleCase(task);
}

export function severityLabel(severity: string): string {
  return titleCase(severity);
}

export function changeLabel(kind: ChangeKind): string {
  if (kind === 'gain') return 'Gain';
  if (kind === 'loss') return 'Loss';
  return 'Unchanged';
}

/**
 * The authored fixture marks gains and losses explicitly. The outcome fallback
 * below only protects against a future bundle that omits those flags.
 */
export function caseChangeKind(caseReview: CaseReview): ChangeKind {
  if (caseReview.case_diff.is_loss) return 'loss';
  if (caseReview.case_diff.is_gain) return 'gain';

  const base = caseReview.case_diff.base_outcome;
  const candidate = caseReview.case_diff.candidate_outcome;
  if (base !== 'useful' && candidate === 'useful') return 'gain';
  if (base === 'useful' && candidate !== 'useful') return 'loss';
  return 'unchanged';
}

export function caseMatchesFilters(caseReview: CaseReview, filters: CaseFilters): boolean {
  if (filters.change !== 'all' && caseChangeKind(caseReview) !== filters.change) return false;
  if (filters.task !== 'all' && caseReview.task !== filters.task) return false;
  if (filters.severity !== 'all' && caseReview.label.severity !== filters.severity) return false;
  return true;
}

export function filterCases(cases: CaseReview[], filters: CaseFilters): CaseReview[] {
  return cases.filter((caseReview) => caseMatchesFilters(caseReview, filters));
}

/** Review order: losses (critical first), then gains, then unchanged cases. */
export function orderCasesForReview(cases: CaseReview[]): CaseReview[] {
  const rank: Record<ChangeKind, number> = { loss: 0, gain: 1, unchanged: 2 };

  return [...cases].sort((left, right) => {
    const byKind = rank[caseChangeKind(left)] - rank[caseChangeKind(right)];
    if (byKind !== 0) return byKind;

    const byCritical = Number(right.label.critical) - Number(left.label.critical);
    if (byCritical !== 0) return byCritical;

    return left.case_id.localeCompare(right.case_id);
  });
}

export function getTaskOptions(cases: CaseReview[]): string[] {
  return Array.from(new Set(cases.map((caseReview) => caseReview.task))).sort((left, right) =>
    taskLabel(left).localeCompare(taskLabel(right)),
  );
}

export function getSeverityOptions(cases: CaseReview[]): string[] {
  return Array.from(new Set(cases.map((caseReview) => caseReview.label.severity))).sort((left, right) => {
    if (left === 'critical' && right !== 'critical') return -1;
    if (right === 'critical' && left !== 'critical') return 1;
    return left.localeCompare(right);
  });
}

export function caseChangeSummary(caseReview: CaseReview): string {
  const { base_outcome: base, candidate_outcome: candidate } = caseReview.case_diff;
  return `${titleCase(base)} on R0 → ${titleCase(candidate)} on R1`;
}

export interface CaseLedger {
  losses: string[];
  gains: string[];
  unchanged: string[];
}

export function buildCaseLedger(cases: CaseReview[]): CaseLedger {
  const ledger: CaseLedger = { losses: [], gains: [], unchanged: [] };

  for (const caseReview of orderCasesForReview(cases)) {
    const kind = caseChangeKind(caseReview);
    if (kind === 'loss') ledger.losses.push(caseReview.case_id);
    else if (kind === 'gain') ledger.gains.push(caseReview.case_id);
    else ledger.unchanged.push(caseReview.case_id);
  }

  return ledger;
}

export type SourceLineKind = 'label' | 'distractor' | 'neutral';

export interface SourceCitation {
  policy: string;
  lane: string;
  outcome: string;
}

export interface SourceLineView extends SourceLine {
  kind: SourceLineKind;
  labelRole?: string;
  note?: string;
  citations: SourceCitation[];
}

/**
 * Editorial reading notes for the authored four-case fixture. The stored label,
 * runtime checks and outcomes still come from studio.json; these notes only
 * explain what the two source obligations mean to a reviewer.
 */
export const SOURCE_READING_NOTES: Record<string, Record<string, string>> = {
  C014: {
    L1: 'Payment window — the obligation the question asks about',
    L2: 'Termination notice — a different obligation',
  },
  C021: {
    L1: 'Payment window — the obligation the question asks about',
    L2: 'Notice period — a different obligation',
  },
  I017: {
    L1: 'Invoice total — not the amount due',
    L2: 'Amount already paid — not the amount due',
    L3: 'Explicit amount due — the gold citation',
  },
  I044: {
    L1: 'Invoice total — not the amount due',
    L2: 'Amount already paid — not the amount due',
    L3: 'Explicit amount due — the gold citation',
  },
};

function evidenceIdFromCaptured(captured: CapturedAnswer): string | null {
  if (captured.answer && typeof captured.answer.evidence_id === 'string') {
    return captured.answer.evidence_id;
  }

  // A rejected attempt has no accepted answer, but its raw output still cites
  // a line. Keep that citation so the distractor obligation is visible.
  try {
    const parsed: unknown = JSON.parse(captured.raw_output);
    if (parsed && typeof parsed === 'object' && 'evidence_id' in parsed) {
      const evidenceId = (parsed as Record<string, unknown>).evidence_id;
      if (typeof evidenceId === 'string') return evidenceId;
    }
  } catch {
    return null;
  }

  return null;
}

/**
 * Highlight source lines that carry the independent label, and lines that look
 * valid to the runtime check but answer a different obligation.
 */
export function buildSourceLineViews(caseReview: CaseReview): SourceLineView[] {
  const labelPairs = new Map(caseReview.label.line_pairs.map((pair) => [pair.evidence_id, pair]));
  const citationsByLine = new Map<string, SourceCitation[]>();

  for (const policyId of caseReview.policy_order) {
    const policy = caseReview.policies[policyId];
    if (!policy) continue;

    for (const lane of ['P', 'F'] as const) {
      const captured = policy.captured[lane];
      if (!captured || !captured.dispatched) continue;

      const evidenceId = evidenceIdFromCaptured(captured);
      if (!evidenceId) continue;

      const citations = citationsByLine.get(evidenceId) ?? [];
      citations.push({ policy: policyId, lane, outcome: captured.outcome });
      citationsByLine.set(evidenceId, citations);
    }
  }

  return caseReview.source.lines.map((line) => {
    const labelPair = labelPairs.get(line.id);
    const citations = citationsByLine.get(line.id) ?? [];
    const hasNonUsefulCitation = citations.some((citation) => citation.outcome !== 'useful');

    let kind: SourceLineKind = 'neutral';
    if (labelPair) kind = 'label';
    else if (hasNonUsefulCitation) kind = 'distractor';

    return {
      ...line,
      kind,
      labelRole: labelPair?.role,
      note: SOURCE_READING_NOTES[caseReview.case_id]?.[line.id],
      citations,
    };
  });
}
