import type { AffectedCase, Scenario, ScenarioSummary } from '../types';
import { formatIdList, formatInteger } from './format';

export interface ScenarioSide {
  verdict: string;
  reasons: string[];
  incompleteReasons: string[];
  useful: number;
  total: number;
  wrong: number;
  abstain: number;
  cost: number;
  costPerUseful: number;
  fallbackCalls: number;
}

export interface ScenarioComparison {
  scenarioId: string;
  oldLabel: string;
  newLabel: string;
  description: string;
  isBaseline: boolean;
  oldSide: ScenarioSide;
  newSide: ScenarioSide;
  affected: AffectedCase[];
  affectedIds: string[];
  gained: string[];
  lost: string[];
  costDelta: number;
  usefulDelta: number;
  costPerUsefulDelta: number;
  takeaway: string;
  liveSummary: string;
}

function sideFromSummary(summary: ScenarioSummary): ScenarioSide {
  return {
    verdict: summary.verdict,
    reasons: summary.reasons,
    incompleteReasons: summary.incomplete_reasons,
    useful: summary.candidate_useful,
    total: summary.candidate_total,
    wrong: summary.candidate_wrong,
    abstain: summary.candidate_abstain,
    cost: summary.candidate_cost_microusd,
    costPerUseful: summary.candidate_cost_per_useful_microusd,
    fallbackCalls: summary.candidate_fallback_calls,
  };
}

function buildTakeaway(
  scenario: Scenario,
  oldSide: ScenarioSide,
  newSide: ScenarioSide,
  gained: string[],
  lost: string[],
): string {
  if (scenario.id === 'as_proposed') {
    return 'No deviation from R1 as proposed. This is the promotion decision shown above.';
  }

  const verdictTail =
    newSide.verdict === 'INCONCLUSIVE'
      ? 'The result is INCONCLUSIVE, not a pass.'
      : newSide.verdict === 'PASS'
        ? 'The result is PASS.'
        : `The result remains ${newSide.verdict}.`;

  if (scenario.id === 'trigger_off') {
    return `Disabling the soft trigger restores ${formatIdList(gained)} and loses ${formatIdList(lost)}. The critical wrong disappears, but useful answers stay at ${newSide.useful}/${newSide.total}. ${verdictTail}`;
  }

  if (scenario.id === 'attempt_limit_1') {
    return `Limiting the candidate to one attempt restores ${formatIdList(gained)} but loses ${formatIdList(lost)}. Useful answers fall from ${oldSide.useful}/${oldSide.total} to ${newSide.useful}/${newSide.total}. ${verdictTail}`;
  }

  if (scenario.id === 'deadline_1100') {
    const deadline = typeof scenario.value === 'number' ? `${formatInteger(scenario.value)} ms` : 'the short';
    return `A ${deadline} deadline restores ${formatIdList(gained)}, but lane F can no longer start for ${formatIdList(lost)}. Useful answers fall from ${oldSide.useful}/${oldSide.total} to ${newSide.useful}/${newSide.total}. ${verdictTail}`;
  }

  return `${scenario.label} gains ${formatIdList(gained)} and loses ${formatIdList(lost)} relative to R1 as proposed. ${verdictTail}`;
}

/**
 * Build the reviewer-facing comparison using only the precomputed scenario
 * summaries. This function deliberately does not recompute policy outcomes from
 * attempts or infer what an unlisted setting combination would do.
 */
export function buildScenarioComparison(scenario: Scenario, baseline: Scenario): ScenarioComparison {
  const oldSide = sideFromSummary(baseline.summary);
  const newSide = sideFromSummary(scenario.summary);
  const gained = [...scenario.summary.candidate_gains];
  const lost = [...scenario.summary.candidate_losses];

  return {
    scenarioId: scenario.id,
    oldLabel: baseline.label,
    newLabel: scenario.label,
    description: scenario.description,
    isBaseline: scenario.id === baseline.id,
    oldSide,
    newSide,
    affected: scenario.summary.affected_cases,
    affectedIds: [...scenario.summary.affected_case_ids],
    gained,
    lost,
    costDelta: scenario.summary.cost_delta_microusd,
    usefulDelta: scenario.summary.useful_delta,
    costPerUsefulDelta: newSide.costPerUseful - oldSide.costPerUseful,
    takeaway: buildTakeaway(scenario, oldSide, newSide, gained, lost),
    liveSummary: `Scenario ${scenario.label}. New verdict ${newSide.verdict}. Gained relative to R1 as proposed: ${formatIdList(gained)}. Lost relative to R1 as proposed: ${formatIdList(lost)}.`,
  };
}
