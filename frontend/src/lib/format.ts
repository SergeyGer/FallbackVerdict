import type { AnswerValue, GoldLabel } from '../types';

const integerFormatter = new Intl.NumberFormat('en-US');

export function formatInteger(value: number): string {
  return integerFormatter.format(value);
}

export function formatDecimal(value: number, digits = 1): string {
  return new Intl.NumberFormat('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

export function formatSignedInteger(value: number): string {
  if (value > 0) return `+${formatInteger(value)}`;
  return formatInteger(value);
}

/** `value` is already a percentage (for example 66.666 becomes "+66.7%"). */
export function formatSignedPercent(value: number): string {
  const rendered = formatDecimal(Math.abs(value), 1);
  if (value > 0) return `+${rendered}%`;
  if (value < 0) return `-${rendered}%`;
  return '0.0%';
}

export function percentChange(nextValue: number, oldValue: number): number | null {
  if (oldValue === 0) return null;
  return ((nextValue - oldValue) / oldValue) * 100;
}

export function formatMilliseconds(value: number): string {
  return `${formatInteger(value)} ms`;
}

export function formatMicrodollars(value: number): string {
  return `${formatInteger(value)} microdollars`;
}

/** "C014", "I017 and C021", or "C014, C021, and I044". */
export function formatIdList(ids: string[]): string {
  if (ids.length === 0) return 'none';
  if (ids.length === 1) return ids[0];
  if (ids.length === 2) return `${ids[0]} and ${ids[1]}`;
  return `${ids.slice(0, -1).join(', ')}, and ${ids[ids.length - 1]}`;
}

/** Render the independent label's expected answer in the unit its field implies. */
export function formatAcceptableValue(label: GoldLabel): string {
  if (label.acceptable_value === null) return 'No acceptable value';

  if (label.currency) {
    return `${formatInteger(label.acceptable_value)} minor units · ${label.currency}`;
  }
  if (label.intended_field.includes('days')) {
    return `${formatInteger(label.acceptable_value)} days`;
  }
  return formatInteger(label.acceptable_value);
}

function formatScalar(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return formatInteger(value);
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (value === null || value === undefined) return '—';
  return JSON.stringify(value);
}

/**
 * A compact, human-readable rendering of a captured answer.
 * Example: "amount_minor: 9900 · currency: EUR · evidence L3".
 */
export function formatAnswer(answer: AnswerValue): string {
  if (!answer) return 'No answer served (abstain)';

  const parts = Object.entries(answer)
    .filter(([key]) => key !== 'evidence_id')
    .map(([key, value]) => `${key}: ${formatScalar(value)}`);

  if (typeof answer.evidence_id === 'string') {
    parts.push(`evidence ${answer.evidence_id}`);
  }

  return parts.length > 0 ? parts.join(' · ') : 'Empty answer object';
}

/** A large display value for the reconciled / served answer. */
export function getAnswerPrimary(answer: AnswerValue): string {
  if (!answer) return 'No answer';

  if (typeof answer.amount_minor === 'number') {
    // Show the raw minor-unit value exactly as captured (9900, not 9,900).
    return String(answer.amount_minor);
  }
  if (typeof answer.days === 'number') {
    return `${formatInteger(answer.days)} days`;
  }

  const scalar = Object.entries(answer).find(
    ([key, value]) => key !== 'evidence_id' && ['string', 'number', 'boolean'].includes(typeof value),
  );
  if (scalar) return `${scalar[0]}: ${formatScalar(scalar[1])}`;

  return 'Answer captured';
}

/** A secondary display line naming the field, currency and evidence citation. */
export function getAnswerDetail(answer: AnswerValue): string {
  if (!answer) return '';

  const parts: string[] = [];
  if (typeof answer.amount_minor === 'number') parts.push('amount_minor');
  if (typeof answer.days === 'number') parts.push('days');

  if (typeof answer.currency === 'string') parts.push(answer.currency);

  // Include other scalar fields so the value is never shown without its context.
  for (const [key, value] of Object.entries(answer)) {
    if (['amount_minor', 'days', 'currency', 'evidence_id'].includes(key)) continue;
    if (['string', 'number', 'boolean'].includes(typeof value)) {
      parts.push(`${key}: ${formatScalar(value)}`);
    }
  }

  if (typeof answer.evidence_id === 'string') parts.push(`evidence ${answer.evidence_id}`);
  return parts.join(' · ');
}

/** Policy values are JSON-like; keep booleans and numbers bare and quote strings. */
export function formatPolicyValue(value: unknown): string {
  if (typeof value === 'string') return JSON.stringify(value);
  if (value === null) return 'null';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

/** Pretty-print a raw model response when it is JSON; otherwise return it untouched. */
export function prettyJson(raw: string): string {
  try {
    const parsed: unknown = JSON.parse(raw);
    return JSON.stringify(parsed, null, 2);
  } catch {
    return raw;
  }
}

export function titleCase(value: string): string {
  return value
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (character) => character.toUpperCase());
}
