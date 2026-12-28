import type { ExportItem } from '../types';

/** Resolve an export href emitted by the CLI against the Vite base path. */
export function resolveAssetUrl(href: string, base: string): string {
  const normalizedBase = base.endsWith('/') ? base : `${base}/`;
  return `${normalizedBase}${href.replace(/^\/+/, '')}`;
}

export function findExportById(exports: ExportItem[], id: string): ExportItem | undefined {
  return exports.find((item) => item.id === id);
}

export function findCaseExport(exports: ExportItem[], caseId: string): ExportItem | undefined {
  return exports.find((item) => item.id === `case-${caseId}`);
}

/**
 * Keep downloads unambiguous: the regression fixture href is literally
 * "case.json", so give the browser a versioned, case-named filename instead.
 */
export function suggestedDownloadName(item: ExportItem): string {
  if (item.id.startsWith('regression-fixture-')) {
    const caseId = item.id.replace('regression-fixture-', '');
    return `${caseId}-regression-fixture-v${item.version}.json`;
  }

  const hrefName = item.href.split('/').filter(Boolean).pop();
  return hrefName ? decodeURIComponent(hrefName) : item.id;
}
