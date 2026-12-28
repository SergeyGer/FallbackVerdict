import type { CaseReview, StudioData } from '../types';
import {
  DEFAULT_FILTERS,
  buildCaseLedger,
  caseChangeKind,
  caseChangeSummary,
  caseMatchesFilters,
  filterCases,
  orderCasesForReview,
  severityLabel,
  taskLabel,
} from '../lib/cases';
import type { CaseFilters as CaseFiltersValue } from '../lib/cases';
import { formatIdList } from '../lib/format';
import { ChangeBadge } from './Badges';
import { CaseFile } from './CaseFile';
import { CaseFilters } from './CaseFilters';
import { CaseLink } from './CaseLink';

interface CaseExplorerProps {
  data: StudioData;
  selectedCaseId: string;
  filters: CaseFiltersValue;
  onFiltersChange: (filters: CaseFiltersValue) => void;
  onOpenCase: (caseId: string) => void;
  routeNotice: string | null;
}

function caseSubtitle(caseReview: CaseReview): string {
  const prefix = `${caseReview.case_id} — `;
  return caseReview.title.startsWith(prefix) ? caseReview.title.slice(prefix.length) : caseReview.title;
}

export function CaseExplorer({
  data,
  selectedCaseId,
  filters,
  onFiltersChange,
  onOpenCase,
  routeNotice,
}: CaseExplorerProps) {
  const cases = data.cases;
  const visibleCases = orderCasesForReview(filterCases(cases, filters));
  const ledger = buildCaseLedger(cases);
  const selectedCase =
    cases.find((caseReview) => caseReview.case_id === selectedCaseId) ??
    cases.find((caseReview) => caseReview.case_id === data.initial_case) ??
    cases[0];

  const unchangedVerb = ledger.unchanged.length === 1 ? 'stays' : 'stay';
  const deck = `R1 loses ${formatIdList(ledger.losses)} and gains ${formatIdList(ledger.gains)}; ${formatIdList(ledger.unchanged)} ${unchangedVerb} unchanged. Use the change, task, and severity filters, then read the obligations, both captures, and the gold label behind each case.`;

  return (
    <section id="changed-answers" className="section cases-section" aria-labelledby="changed-answers-title">
      <div className="wrap">
        <header className="section-head">
          <p className="kicker">
            <span className="kicker__no">02</span>
            Changed answers
          </p>
          <h2 id="changed-answers-title">One answer got better. A more important one got worse.</h2>
          <p className="section-dek">{deck}</p>
        </header>

        {routeNotice ? (
          <p className="notice notice--warn" role="status">
            {routeNotice}
          </p>
        ) : null}

        <div className="case-ledger" role="group" aria-label="Change ledger">
          <span className="case-ledger__title">Change ledger</span>

          <div className="case-ledger__group case-ledger__group--loss">
            <span className="ledger-label">
              <span aria-hidden="true">↓</span> Losses
            </span>
            <span className="ledger-values">
              {ledger.losses.length > 0 ? (
                ledger.losses.map((caseId, index) => (
                  <span key={caseId}>
                    {index > 0 ? (
                      <span className="ledger-sep" aria-hidden="true">
                        {' '}
                        ·{' '}
                      </span>
                    ) : null}
                    <CaseLink
                      caseId={caseId}
                      onOpenCase={onOpenCase}
                      className="case-id-link"
                    >
                      {caseId}
                    </CaseLink>
                  </span>
                ))
              ) : (
                <span className="ledger-none">None</span>
              )}
            </span>
          </div>

          <div className="case-ledger__group case-ledger__group--gain">
            <span className="ledger-label">
              <span aria-hidden="true">↑</span> Gains
            </span>
            <span className="ledger-values">
              {ledger.gains.length > 0 ? (
                ledger.gains.map((caseId, index) => (
                  <span key={caseId}>
                    {index > 0 ? (
                      <span className="ledger-sep" aria-hidden="true">
                        {' '}
                        ·{' '}
                      </span>
                    ) : null}
                    <CaseLink
                      caseId={caseId}
                      onOpenCase={onOpenCase}
                      className="case-id-link"
                    >
                      {caseId}
                    </CaseLink>
                  </span>
                ))
              ) : (
                <span className="ledger-none">None</span>
              )}
            </span>
          </div>

          <div className="case-ledger__group case-ledger__group--unchanged">
            <span className="ledger-label">Unchanged</span>
            <span className="ledger-values">
              {ledger.unchanged.length > 0 ? (
                ledger.unchanged.map((caseId, index) => (
                  <span key={caseId}>
                    {index > 0 ? (
                      <span className="ledger-sep" aria-hidden="true">
                        {' '}
                        ·{' '}
                      </span>
                    ) : null}
                    <CaseLink
                      caseId={caseId}
                      onOpenCase={onOpenCase}
                      className="case-id-link case-id-link--muted"
                    >
                      {caseId}
                    </CaseLink>
                  </span>
                ))
              ) : (
                <span className="ledger-none">None</span>
              )}
            </span>
          </div>
        </div>

        <CaseFilters
          cases={cases}
          filters={filters}
          onChange={onFiltersChange}
          visibleCount={visibleCases.length}
        />

        <div className="case-layout">
          <div className="case-list-column">
            {visibleCases.length > 0 ? (
              <ul className="case-list" aria-label="Cases in view">
                {visibleCases.map((caseReview) => {
                  const kind = caseChangeKind(caseReview);
                  const selected = caseReview.case_id === selectedCaseId;

                  return (
                    <li key={caseReview.case_id}>
                      <button
                        type="button"
                        className={`case-row case-row--${kind}${selected ? ' is-selected' : ''}`}
                        aria-pressed={selected}
                        aria-controls="case-file"
                        onClick={() => onOpenCase(caseReview.case_id)}
                      >
                        <span className="case-row__top">
                          <span className="case-row__id">{caseReview.case_id}</span>
                          <span className="case-row__badges">
                            {selected ? <span className="case-row__viewing">Viewing</span> : null}
                            <ChangeBadge
                              kind={kind}
                              critical={caseReview.label.critical}
                            />
                          </span>
                        </span>
                        <span className="case-row__title">{caseSubtitle(caseReview)}</span>
                        <span className="case-row__meta">
                          <span>{caseChangeSummary(caseReview)}</span>
                          <span>
                            {taskLabel(caseReview.task)} ·{' '}
                            {severityLabel(caseReview.label.severity)}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <div className="case-empty" role="status">
                <p className="case-empty__title">No cases match these filters.</p>
                <p>Broaden the change, task, or severity filter to bring a case back.</p>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => onFiltersChange({ ...DEFAULT_FILTERS })}
                >
                  Reset filters
                </button>
              </div>
            )}
          </div>

          <div className="case-detail-column">
            {selectedCase ? (
              <CaseFile
                caseReview={selectedCase}
                outsideFilters={!caseMatchesFilters(selectedCase, filters)}
                onResetFilters={() => onFiltersChange({ ...DEFAULT_FILTERS })}
              />
            ) : null}
          </div>
        </div>
      </div>
    </section>
  );
}
