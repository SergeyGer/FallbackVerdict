import { describe, expect, it } from 'vitest';
import studio from '../test/loadStudio';
import {
  DEFAULT_FILTERS,
  buildCaseLedger,
  buildSourceLineViews,
  caseChangeKind,
  caseChangeSummary,
  caseMatchesFilters,
  filterCases,
  orderCasesForReview,
} from './cases';
import type { CaseReview } from '../types';

function caseById(caseId: string): CaseReview {
  const found = studio.cases.find((caseReview) => caseReview.case_id === caseId);
  if (!found) throw new Error(`Missing fixture case ${caseId}`);
  return found;
}

function ids(cases: CaseReview[]): string[] {
  return cases.map((caseReview) => caseReview.case_id);
}

describe('case filtering and review order', () => {
  it('keeps every case, including the C021 gain, under the default filters', () => {
    const visible = filterCases(studio.cases, DEFAULT_FILTERS);

    expect(ids(visible)).toEqual(['I017', 'C014', 'C021', 'I044']);
    expect(caseChangeKind(caseById('C021'))).toBe('gain');
    expect(caseById('C021').case_diff.is_gain).toBe(true);
    expect(visible.some((caseReview) => caseReview.case_id === 'C021')).toBe(true);
  });

  it('filters by gain, loss, and unchanged', () => {
    expect(ids(filterCases(studio.cases, { ...DEFAULT_FILTERS, change: 'gain' }))).toEqual([
      'C021',
    ]);
    expect(ids(filterCases(studio.cases, { ...DEFAULT_FILTERS, change: 'loss' }))).toEqual([
      'C014',
    ]);
    expect(ids(filterCases(studio.cases, { ...DEFAULT_FILTERS, change: 'unchanged' }))).toEqual([
      'I017',
      'I044',
    ]);
  });

  it('combines task, severity, and change filters', () => {
    expect(
      ids(
        filterCases(studio.cases, {
          change: 'all',
          task: 'payment_days_v1',
          severity: 'all',
        }),
      ),
    ).toEqual(['C014', 'C021']);

    expect(
      ids(
        filterCases(studio.cases, {
          change: 'all',
          task: 'all',
          severity: 'critical',
        }),
      ),
    ).toEqual(['C014']);

    expect(
      ids(
        filterCases(studio.cases, {
          change: 'all',
          task: 'invoice_due_v1',
          severity: 'standard',
        }),
      ),
    ).toEqual(['I017', 'I044']);

    expect(
      filterCases(studio.cases, {
        change: 'gain',
        task: 'invoice_due_v1',
        severity: 'all',
      }),
    ).toEqual([]);
  });

  it('orders losses first, then gains, then unchanged cases', () => {
    expect(ids(orderCasesForReview(studio.cases))).toEqual(['C014', 'C021', 'I017', 'I044']);
    expect(caseMatchesFilters(caseById('C014'), DEFAULT_FILTERS)).toBe(true);
    expect(caseChangeSummary(caseById('C014'))).toBe('Useful on R0 → Wrong on R1');
  });

  it('builds a ledger that keeps the gain visible next to the critical loss', () => {
    expect(buildCaseLedger(studio.cases)).toEqual({
      losses: ['C014'],
      gains: ['C021'],
      unchanged: ['I017', 'I044'],
    });
  });
});

describe('decisive source-line highlights', () => {
  it('marks the C014 payment window as decisive and the termination notice as the distractor', () => {
    const views = buildSourceLineViews(caseById('C014'));
    const paymentWindow = views.find((line) => line.id === 'L1');
    const terminationNotice = views.find((line) => line.id === 'L2');

    expect(paymentWindow).toMatchObject({
      kind: 'label',
      labelRole: 'payment obligation',
    });
    expect(paymentWindow?.text).toMatch(/payable within 30 days/);
    expect(paymentWindow?.note).toMatch(/Payment window/);

    expect(terminationNotice).toMatchObject({ kind: 'distractor' });
    expect(terminationNotice?.note).toMatch(/Termination notice/);
    expect(terminationNotice?.citations).toEqual(
      expect.arrayContaining([{ policy: 'R1', lane: 'F', outcome: 'wrong' }]),
    );
  });

  it('keeps the C021 gain visible in the source highlights', () => {
    const views = buildSourceLineViews(caseById('C021'));
    const paymentWindow = views.find((line) => line.id === 'L1');
    const noticePeriod = views.find((line) => line.id === 'L2');

    expect(paymentWindow?.kind).toBe('label');
    expect(noticePeriod?.kind).toBe('distractor');
    expect(noticePeriod?.citations).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ policy: 'R0', lane: 'P', outcome: 'wrong' }),
      ]),
    );
  });

  it('catches the I017 citation mismatch from the raw capture even when the answer was rejected', () => {
    const views = buildSourceLineViews(caseById('I017'));
    const total = views.find((line) => line.id === 'L1');
    const paid = views.find((line) => line.id === 'L2');
    const amountDue = views.find((line) => line.id === 'L3');

    expect(total?.kind).toBe('distractor');
    expect(paid?.kind).toBe('neutral');
    expect(amountDue?.kind).toBe('label');
    expect(total?.citations.length).toBeGreaterThan(0);
  });
});
