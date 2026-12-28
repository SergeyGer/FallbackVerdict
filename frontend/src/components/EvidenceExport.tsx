import type { ExportItem, StudioData } from '../types';
import {
  findCaseExport,
  findExportById,
  resolveAssetUrl,
  suggestedDownloadName,
} from '../lib/evidence';
import { titleCase } from '../lib/format';
import { buildProfileRows } from '../lib/report';
import { CopyButton } from './CopyButton';

interface EvidenceExportProps {
  data: StudioData;
  selectedCaseId: string;
}

interface PrimaryExportEntry {
  item: ExportItem;
  marker?: string;
}

interface CommandRow {
  label: string;
  command: string;
}

function mediaTypeLabel(item: ExportItem): string {
  if (item.media_type.includes('json')) return 'JSON';
  if (item.media_type.includes('python')) return 'Python test';
  return item.media_type;
}

function downloadLabel(item: ExportItem): string {
  if (item.media_type.includes('json')) return 'JSON';
  if (item.media_type.includes('python')) return 'test (.py)';
  return 'file';
}

export function EvidenceExport({ data, selectedCaseId }: EvidenceExportProps) {
  const selectedCase = data.cases.find((caseReview) => caseReview.case_id === selectedCaseId);
  const blockerId = data.report.critical_wrong[0] ?? data.report.losses[0] ?? 'C014';

  const fullReport = findExportById(data.exports, 'full-report');
  const caseExport = findCaseExport(data.exports, selectedCaseId);
  const regressionFixture =
    findExportById(data.exports, `regression-fixture-${blockerId}`) ??
    findExportById(data.exports, 'regression-fixture-C014');
  const regressionTest =
    findExportById(data.exports, `regression-test-${blockerId}`) ??
    findExportById(data.exports, 'regression-test-C014');

  const primaryExports: PrimaryExportEntry[] = [];
  if (fullReport) primaryExports.push({ item: fullReport, marker: 'Complete evidence set' });
  if (caseExport) primaryExports.push({ item: caseExport, marker: `Current selection · ${selectedCaseId}` });
  if (regressionFixture) primaryExports.push({ item: regressionFixture });
  if (regressionTest) primaryExports.push({ item: regressionTest });

  const commands: CommandRow[] = [
    selectedCase
      ? { label: 'Explain the selected case', command: selectedCase.commands.explain }
      : null,
    selectedCase
      ? { label: 'Export the selected case test', command: selectedCase.commands.export }
      : null,
    { label: 'Replay the policy comparison', command: data.commands.replay },
    { label: 'Verify the bundle', command: data.commands.verify },
    { label: 'Serve locally', command: data.commands.serve },
  ].filter((row): row is CommandRow => Boolean(row?.command));

  const profileRows = buildProfileRows(data.profile_status);

  return (
    <section id="evidence" className="section evidence-section" aria-labelledby="evidence-title">
      <div className="wrap">
        <header className="section-head">
          <p className="kicker">
            <span className="kicker__no">05</span>
            Evidence export
          </p>
          <h2 id="evidence-title">Take the evidence with you.</h2>
          <p className="section-dek">
            The full report and the compact case for the current selection follow your review;{' '}
            {blockerId} adds a regression fixture and a generated test. Every link below is a
            versioned static file emitted by the CLI. There is no API, login, or tracking request.
          </p>
        </header>

        <div className="export-grid">
          {primaryExports.map(({ item, marker }) => {
            const href = resolveAssetUrl(item.href, import.meta.env.BASE_URL);
            const media = mediaTypeLabel(item);
            return (
              <article
                className={`export-card${item.id === 'full-report' ? ' export-card--lead' : ''}`}
                key={item.id}
                aria-labelledby={`export-title-${item.id}`}
              >
                <div className="export-card__top">
                  <span className="file-pill">{media}</span>
                  <span className="version-pill">v{item.version}</span>
                </div>
                {marker ? <p className="export-card__marker">{marker}</p> : null}
                <h3 id={`export-title-${item.id}`}>{item.label}</h3>
                <p className="export-card__description">{item.description}</p>
                <p className="export-card__href">
                  <code>{item.href}</code>
                </p>
                <details className="hash-details">
                  <summary>SHA-256 checksum</summary>
                  <code>{item.sha256}</code>
                </details>
                <a
                  className="button button--download"
                  href={href}
                  download={suggestedDownloadName(item)}
                  aria-label={`Download ${item.label}, version ${item.version}, ${media}`}
                >
                  Download {downloadLabel(item)}
                  <span className="download-mark" aria-hidden="true">
                    ↓
                  </span>
                </a>
              </article>
            );
          })}
        </div>

        {caseExport ? null : (
          <p className="notice notice--warn">
            No compact export was published for {selectedCaseId} in this bundle.
          </p>
        )}

        <details className="all-exports">
          <summary>
            All {data.exports.length} versioned export files
            <span className="all-exports__version">v{data.export_version}</span>
          </summary>
          <ul className="export-index">
            {data.exports.map((item) => (
              <li key={item.id}>
                <a
                  href={resolveAssetUrl(item.href, import.meta.env.BASE_URL)}
                  download={suggestedDownloadName(item)}
                >
                  {item.label}
                </a>
                <code>{item.href}</code>
                <span>v{item.version}</span>
              </li>
            ))}
          </ul>
        </details>

        <div className="evidence-columns">
          <div className="cli-panel">
            <div className="cli-panel__head">
              <h3>Matching CLI commands</h3>
              <p>The explain and export commands follow the selected case. Copying is local to your clipboard.</p>
            </div>
            <ol className="command-list">
              {commands.map((row) => (
                <li className="command-row" key={row.label}>
                  <span className="command-row__label">{row.label}</span>
                  <code className="command-row__code">{row.command}</code>
                  <CopyButton text={row.command} />
                </li>
              ))}
            </ol>
            <ul className="command-notes">
              {data.command_notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          </div>

          <aside className="limits-panel" aria-labelledby="limits-title">
            <div className="limits-panel__head">
              <span className="evidence-stamp evidence-stamp--amber">
                {titleCase(data.evidence_type)}
              </span>
              <h3 id="limits-title">What this preview is — and is not</h3>
            </div>
            <p className="limits-panel__status">{data.review_status}</p>
            <p className="limits-panel__provenance">{data.provenance}</p>
            <dl className="profile-list">
              {profileRows.map((row) => (
                <div key={row.key}>
                  <dt>{row.label}</dt>
                  <dd>
                    <span className={`status-pill status-pill--${row.tone}`}>{row.status}</span>
                  </dd>
                </div>
              ))}
            </dl>
            <ul className="limitations-list">
              {data.limitations.map((limitation) => (
                <li key={limitation}>{limitation}</li>
              ))}
            </ul>
          </aside>
        </div>
      </div>
    </section>
  );
}
