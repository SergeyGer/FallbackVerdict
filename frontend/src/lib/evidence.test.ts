import { describe, expect, it } from 'vitest';
import studio from '../test/loadStudio';
import {
  findCaseExport,
  findExportById,
  resolveAssetUrl,
  suggestedDownloadName,
} from './evidence';

describe('versioned evidence exports', () => {
  it('resolves every CLI href under the Vite base path', () => {
    expect(resolveAssetUrl('data/exports/v1.0.0/report.json', '/FallbackVerdict/')).toBe(
      '/FallbackVerdict/data/exports/v1.0.0/report.json',
    );
    expect(resolveAssetUrl('/data/exports/v1.0.0/report.json', '/FallbackVerdict')).toBe(
      '/FallbackVerdict/data/exports/v1.0.0/report.json',
    );

    for (const item of studio.exports) {
      expect(resolveAssetUrl(item.href, '/FallbackVerdict/')).toMatch(
        /^\/FallbackVerdict\/data\/exports\/v1\.0\.0\//,
      );
      expect(item.href).toContain('/v1.0.0/');
      expect(item.version).toBe(studio.export_version);
    }
  });

  it('finds the full report, the current case, and the C014 regression pair', () => {
    expect(findExportById(studio.exports, 'full-report')?.label).toBe('Full report');
    expect(studio.exports.filter((item) => item.id.startsWith('case-'))).toHaveLength(4);

    for (const caseId of ['C014', 'C021', 'I017', 'I044']) {
      expect(findCaseExport(studio.exports, caseId)?.href).toContain(`${caseId}-case`);
    }

    expect(findExportById(studio.exports, 'regression-fixture-C014')?.href).toContain(
      'C014-regression-v1.0.0/case.json',
    );
    expect(findExportById(studio.exports, 'regression-test-C014')?.href).toContain(
      'test_C014.py',
    );
  });

  it('suggests unambiguous download names while keeping the versioned href', () => {
    const fixture = findExportById(studio.exports, 'regression-fixture-C014');
    const report = findExportById(studio.exports, 'full-report');
    const test = findExportById(studio.exports, 'regression-test-C014');

    expect(fixture && suggestedDownloadName(fixture)).toBe(
      'C014-regression-fixture-v1.0.0.json',
    );
    expect(report && suggestedDownloadName(report)).toBe('four-cases-report-v1.0.0.json');
    expect(test && suggestedDownloadName(test)).toBe('test_C014.py');
  });
});
