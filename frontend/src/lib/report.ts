import type { Report, ReportPolicy } from '../types';
import { formatInteger, formatSignedPercent, percentChange } from './format';

export type Tone = 'block' | 'inconclusive' | 'pass' | 'neutral';
export type OutcomeTone = 'useful' | 'wrong' | 'abstain' | 'neutral';
export type StatusTone = 'good' | 'warn' | 'bad' | 'neutral';

export function getPolicyReport(report: Report, policyId: string): ReportPolicy | undefined {
  if (policyId === 'R0' || policyId === 'R1') return report[policyId];
  return undefined;
}

export function verdictTone(verdict: string): Tone {
  if (verdict === 'BLOCK') return 'block';
  if (verdict === 'INCONCLUSIVE') return 'inconclusive';
  if (verdict === 'PASS') return 'pass';
  return 'neutral';
}

export function outcomeTone(outcome: string): OutcomeTone {
  if (outcome === 'useful') return 'useful';
  if (outcome === 'wrong') return 'wrong';
  if (outcome === 'abstain') return 'abstain';
  return 'neutral';
}

export function statusTone(status: string): StatusTone {
  const normalized = status.toUpperCase();
  if (['REPRODUCED', 'PASS', 'MEASURED', 'RUN', 'YES'].includes(normalized)) return 'good';
  if (['NOT RUN', 'BLOCK', 'FAIL', 'NO', 'UNSUPPORTED'].includes(normalized)) return 'bad';
  if (['PREVIEW', 'UNTESTED', 'INCONCLUSIVE', 'INCOMPLETE'].includes(normalized)) return 'warn';
  return 'neutral';
}

export interface ReasonView {
  code: string;
  description: string;
  caseId?: string;
}

export function buildReasonViews(report: Report): ReasonView[] {
  return report.reasons.map((code) => {
    const [kind, caseId] = code.split('/');

    if (kind === 'CRITICAL_WRONG' && caseId) {
      const baseCase = report.R0.cases[caseId];
      const candidateCase = report.R1.cases[caseId];
      const description =
        baseCase && candidateCase
          ? `${caseId} flipped from ${baseCase.outcome} on R0 to ${candidateCase.outcome} on R1 and is marked critical.`
          : `${caseId} is marked as a critical wrong answer.`;
      return { code, description, caseId };
    }

    if (code === 'COST_INCREASE_OVER_10_PERCENT') {
      const change = percentChange(report.R1.cost_microusd, report.R0.cost_microusd);
      const changeLabel = change === null ? 'above threshold' : formatSignedPercent(change);
      return {
        code,
        description: `Simulated cost rose from ${formatInteger(report.R0.cost_microusd)} to ${formatInteger(report.R1.cost_microusd)} microdollars (${changeLabel}) while useful answers stayed at ${report.R1.useful}/${report.R1.total}.`,
      };
    }

    return { code, description: 'Blocking reason reported by the evaluator.' };
  });
}

export interface ProfileRow {
  key: string;
  label: string;
  status: string;
  tone: StatusTone;
}

const PROFILE_ORDER = [
  'software_status',
  'fixture_replay',
  'real_model_study',
  'cloud_profile',
  'usability_target',
];

const PROFILE_LABELS: Record<string, string> = {
  software_status: 'Software',
  fixture_replay: 'Fixture replay',
  real_model_study: 'Real 120-case CPU study',
  cloud_profile: 'Cloud profile',
  usability_target: 'Usability target',
};

export function buildProfileRows(profileStatus: Record<string, string>): ProfileRow[] {
  return PROFILE_ORDER.filter((key) => key in profileStatus).map((key) => {
    const status = profileStatus[key];
    return {
      key,
      label: PROFILE_LABELS[key] ?? key,
      status,
      tone: statusTone(status),
    };
  });
}
