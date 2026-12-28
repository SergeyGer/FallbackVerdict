import { describe, expect, it } from 'vitest';
import studio from '../test/loadStudio';
import {
  buildProfileRows,
  buildReasonViews,
  getPolicyReport,
  statusTone,
  verdictTone,
} from './report';

describe('report helpers', () => {
  it('renders both expected blocking reasons with their numbers', () => {
    const reasons = buildReasonViews(studio.report);

    expect(reasons.map((reason) => reason.code)).toEqual([
      'CRITICAL_WRONG/C014',
      'COST_INCREASE_OVER_10_PERCENT',
    ]);
    expect(reasons[0].description).toContain('C014 flipped from useful on R0 to wrong on R1');
    expect(reasons[0].caseId).toBe('C014');
    expect(reasons[1].description).toContain('1,200');
    expect(reasons[1].description).toContain('2,000');
    expect(reasons[1].description).toContain('+66.7%');
  });

  it('builds the profile status rows, including the NOT RUN study', () => {
    const rows = buildProfileRows(studio.profile_status);
    const study = rows.find((row) => row.key === 'real_model_study');

    expect(study?.label).toBe('Real 120-case CPU study');
    expect(study?.status).toBe('NOT RUN');
    expect(study?.tone).toBe('bad');
    expect(rows.find((row) => row.key === 'fixture_replay')?.tone).toBe('good');
    expect(rows.find((row) => row.key === 'software_status')?.status).toBe('PREVIEW');
  });

  it('maps verdict, status, and policy tones consistently', () => {
    expect(verdictTone('BLOCK')).toBe('block');
    expect(verdictTone('INCONCLUSIVE')).toBe('inconclusive');
    expect(statusTone('REPRODUCED')).toBe('good');
    expect(statusTone('UNTESTED')).toBe('warn');
    expect(statusTone('PASS')).toBe('good');
    expect(getPolicyReport(studio.report, 'R1')?.useful).toBe(2);
    expect(getPolicyReport(studio.report, 'missing')).toBeUndefined();
  });
});
