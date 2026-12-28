import type { CaseReview } from '../types';
import {
  DEFAULT_FILTERS,
  filterCases,
  getSeverityOptions,
  getTaskOptions,
  severityLabel,
  taskLabel,
} from '../lib/cases';
import type { CaseFilters as CaseFiltersValue, ChangeFilter } from '../lib/cases';

interface CaseFiltersProps {
  cases: CaseReview[];
  filters: CaseFiltersValue;
  onChange: (filters: CaseFiltersValue) => void;
  visibleCount: number;
}

const CHANGE_OPTIONS: { value: ChangeFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'gain', label: 'Gains' },
  { value: 'loss', label: 'Losses' },
  { value: 'unchanged', label: 'Unchanged' },
];

export function CaseFilters({ cases, filters, onChange, visibleCount }: CaseFiltersProps) {
  const taskOptions = getTaskOptions(cases);
  const severityOptions = getSeverityOptions(cases);
  const filtersActive =
    filters.change !== 'all' || filters.task !== 'all' || filters.severity !== 'all';

  function countFor(change: ChangeFilter): number {
    return filterCases(cases, { ...filters, change }).length;
  }

  return (
    <div className="case-filters">
      <div className="case-filters__group" role="group" aria-labelledby="change-filter-label">
        <span className="filter-label" id="change-filter-label">
          Change
        </span>
        <div className="filter-buttons">
          {CHANGE_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              className="filter-button"
              aria-pressed={filters.change === option.value}
              onClick={() => onChange({ ...filters, change: option.value })}
            >
              <span>{option.label}</span>
              <span className="filter-button__count" aria-hidden="true">
                {countFor(option.value)}
              </span>
            </button>
          ))}
        </div>
      </div>

      <div className="case-filters__selects">
        <div className="filter-field">
          <label className="filter-label" htmlFor="case-filter-task">
            Task
          </label>
          <select
            id="case-filter-task"
            value={filters.task}
            onChange={(event) => onChange({ ...filters, task: event.target.value })}
          >
            <option value="all">All tasks</option>
            {taskOptions.map((task) => (
              <option key={task} value={task}>
                {taskLabel(task)} ({task})
              </option>
            ))}
          </select>
        </div>

        <div className="filter-field">
          <label className="filter-label" htmlFor="case-filter-severity">
            Severity
          </label>
          <select
            id="case-filter-severity"
            value={filters.severity}
            onChange={(event) => onChange({ ...filters, severity: event.target.value })}
          >
            <option value="all">All severities</option>
            {severityOptions.map((severity) => (
              <option key={severity} value={severity}>
                {severityLabel(severity)}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          className="text-button filter-reset"
          onClick={() => onChange({ ...DEFAULT_FILTERS })}
          disabled={!filtersActive}
        >
          Reset filters
        </button>
      </div>

      <p className="case-filters__count" aria-live="polite">
        Showing {visibleCount} of {cases.length} cases.
      </p>
    </div>
  );
}
