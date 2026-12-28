import { describe, expect, it } from 'vitest';
import { buildCaseHash, parseHashRoute } from './routing';

describe('hash route parsing', () => {
  it('turns #/case/C014 into a case route', () => {
    expect(parseHashRoute('#/case/C014')).toEqual({ name: 'case', caseId: 'C014' });
    expect(parseHashRoute('#/case/C021/')).toEqual({ name: 'case', caseId: 'C021' });
  });

  it('supports percent-encoded case ids and ignores query strings', () => {
    expect(parseHashRoute('#/case/C%30%31%34')).toEqual({ name: 'case', caseId: 'C014' });
    expect(parseHashRoute('#/case/I017?policy=R0')).toEqual({ name: 'case', caseId: 'I017' });
  });

  it('leaves section anchors and non-case routes to native scrolling', () => {
    expect(parseHashRoute('')).toEqual({ name: 'other' });
    expect(parseHashRoute('#compare')).toEqual({ name: 'other' });
    expect(parseHashRoute('#changed-answers')).toEqual({ name: 'other' });
    expect(parseHashRoute('#/case')).toEqual({ name: 'other' });
    expect(parseHashRoute('#/case/C014/extra')).toEqual({ name: 'other' });
    expect(parseHashRoute('#/case/%E0%A4%A')).toEqual({ name: 'other' });
  });

  it('builds canonical case hashes', () => {
    expect(buildCaseHash('C014')).toBe('#/case/C014');
    expect(buildCaseHash('C 014')).toBe('#/case/C%20014');
  });
});
