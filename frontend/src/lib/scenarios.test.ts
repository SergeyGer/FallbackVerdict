import { describe, expect, it } from 'vitest';
import studio from '../test/loadStudio';
import { buildScenarioComparison } from './scenarios';
import type { Scenario } from '../types';

function scenario(id: string): Scenario {
  const found = studio.scenarios.find((candidate) => candidate.id === id);
  if (!found) throw new Error(`Missing scenario ${id}`);
  return found;
}

const baseline = scenario('as_proposed');

describe('precomputed scenario comparisons', () => {
  it('reads the as-proposed baseline without inventing a change', () => {
    const comparison = buildScenarioComparison(baseline, baseline);

    expect(comparison.isBaseline).toBe(true);
    expect(comparison.oldSide.verdict).toBe('BLOCK');
    expect(comparison.newSide.verdict).toBe('BLOCK');
    expect(comparison.oldSide.cost).toBe(2000);
    expect(comparison.newSide.cost).toBe(2000);
    expect(comparison.affectedIds).toEqual([]);
    expect(comparison.gained).toEqual([]);
    expect(comparison.lost).toEqual([]);
    expect(comparison.costDelta).toBe(0);
    expect(comparison.takeaway).toMatch(/No deviation from R1 as proposed/);
  });

  it('explains that disabling the soft trigger restores C014 and loses C021', () => {
    const comparison = buildScenarioComparison(scenario('trigger_off'), baseline);

    expect(comparison.oldSide.verdict).toBe('BLOCK');
    expect(comparison.newSide.verdict).toBe('INCONCLUSIVE');
    expect(comparison.affectedIds).toEqual(['C014', 'C021']);
    expect(comparison.gained).toEqual(['C014']);
    expect(comparison.lost).toEqual(['C021']);
    expect(comparison.oldSide.cost).toBe(2000);
    expect(comparison.newSide.cost).toBe(1200);
    expect(comparison.costDelta).toBe(-800);
    expect(comparison.oldSide.costPerUseful).toBe(1000);
    expect(comparison.newSide.costPerUseful).toBe(600);
    expect(comparison.costPerUsefulDelta).toBe(-400);
    expect(comparison.usefulDelta).toBe(0);

    expect(comparison.takeaway).toContain(
      'Disabling the soft trigger restores C014 and loses C021.',
    );
    expect(comparison.liveSummary).toContain('New verdict INCONCLUSIVE');

    const c014 = comparison.affected.find((item) => item.case_id === 'C014');
    expect(c014?.before.outcome).toBe('wrong');
    expect(c014?.after.outcome).toBe('useful');
    expect(c014?.after.route_reason).toBe('PRIMARY_ACCEPTED');
  });

  it('shows the one-attempt scenario losing both rescues', () => {
    const comparison = buildScenarioComparison(scenario('attempt_limit_1'), baseline);

    expect(comparison.oldSide.useful).toBe(2);
    expect(comparison.newSide.useful).toBe(1);
    expect(comparison.newSide.verdict).toBe('INCONCLUSIVE');
    expect(comparison.newSide.cost).toBe(400);
    expect(comparison.gained).toEqual(['C014']);
    expect(comparison.lost).toEqual(['I017', 'C021']);
    expect(comparison.takeaway).toContain('Limiting the candidate to one attempt');
  });

  it('shows the short deadline restoring C014 while lane F can no longer start', () => {
    const comparison = buildScenarioComparison(scenario('deadline_1100'), baseline);

    expect(comparison.newSide.useful).toBe(1);
    expect(comparison.gained).toEqual(['C014']);
    expect(comparison.lost).toEqual(['I017', 'C021']);
    expect(comparison.takeaway).toContain('1,100 ms deadline');

    const c021 = comparison.affected.find((item) => item.case_id === 'C021');
    expect(c021?.after.route_reason).toBe('INSUFFICIENT_TIME');
    expect(c021?.after.outcome).toBe('wrong');
  });

  it('uses summaries only, so comparisons match the precomputed report numbers', () => {
    for (const candidate of studio.scenarios) {
      const comparison = buildScenarioComparison(candidate, baseline);
      expect(comparison.newSide.verdict).toBe(candidate.summary.verdict);
      expect(comparison.newSide.cost).toBe(candidate.summary.candidate_cost_microusd);
      expect(comparison.newSide.useful).toBe(candidate.summary.candidate_useful);
      expect(comparison.affectedIds).toEqual(candidate.summary.affected_case_ids);
      expect(comparison.gained).toEqual(candidate.summary.candidate_gains);
      expect(comparison.lost).toEqual(candidate.summary.candidate_losses);
    }
  });
});
