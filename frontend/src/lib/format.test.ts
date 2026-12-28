import { describe, expect, it } from 'vitest';
import studio from '../test/loadStudio';
import {
  formatAcceptableValue,
  formatAnswer,
  formatIdList,
  formatInteger,
  formatPolicyValue,
  formatSignedPercent,
  getAnswerDetail,
  getAnswerPrimary,
  percentChange,
  prettyJson,
  titleCase,
} from './format';

function caseById(caseId: string) {
  const found = studio.cases.find((caseReview) => caseReview.case_id === caseId);
  if (!found) throw new Error(`Missing fixture case ${caseId}`);
  return found;
}

describe('formatting helpers', () => {
  it('uses grouping and explicit signs for costs', () => {
    expect(formatInteger(1200)).toBe('1,200');
    expect(percentChange(2000, 1200)).toBeCloseTo(66.6667, 3);
    expect(formatSignedPercent(66.6667)).toBe('+66.7%');
    expect(formatSignedPercent(-12.34)).toBe('-12.3%');
    expect(formatSignedPercent(0)).toBe('0.0%');
  });

  it('formats id lists for prose', () => {
    expect(formatIdList([])).toBe('none');
    expect(formatIdList(['C014'])).toBe('C014');
    expect(formatIdList(['C014', 'C021'])).toBe('C014 and C021');
    expect(formatIdList(['C014', 'C021', 'I017'])).toBe('C014, C021, and I017');
  });

  it('renders answers and policy values without losing the evidence citation', () => {
    const c014 = caseById('C014');
    const fallbackCapture = c014.policies.R1.captured.F;

    expect(formatAnswer(fallbackCapture.answer)).toBe('days: 60 · evidence L2');
    expect(formatPolicyValue(false)).toBe('false');
    expect(formatPolicyValue(true)).toBe('true');
    expect(prettyJson('{"days":60,"evidence_id":"L2"}')).toContain('\n  "days": 60');
    expect(titleCase('authored_fixture')).toBe('Authored Fixture');
  });

  it('keeps the I017 reconciled amount visible with its field and currency', () => {
    const answer = studio.report.R1.cases.I017.answer;

    expect(getAnswerPrimary(answer)).toBe('9900');
    expect(getAnswerDetail(answer)).toBe('amount_minor · EUR · evidence L3');
    expect(formatAnswer(answer)).toBe(
      'amount_minor: 9,900 · currency: EUR · evidence L3',
    );
  });

  it('formats the independent label target in the field unit', () => {
    expect(formatAcceptableValue(caseById('C014').label)).toBe('30 days');
    expect(formatAcceptableValue(caseById('I017').label)).toBe('9,900 minor units · EUR');
  });
});
