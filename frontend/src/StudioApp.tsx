import { useEffect, useRef, useState } from 'react';
import type { StudioData } from './types';
import { DEFAULT_FILTERS, caseMatchesFilters } from './lib/cases';
import type { CaseFilters } from './lib/cases';
import { buildCaseHash, useHashRoute } from './lib/routing';
import { CaseExplorer } from './components/CaseExplorer';
import { CostVsUseful } from './components/CostVsUseful';
import { EvidenceExport } from './components/EvidenceExport';
import { PolicyComparison } from './components/PolicyComparison';
import { SiteFooter, SiteHeader } from './components/SiteChrome';
import { TraceInspector } from './components/TraceInspector';
import { VerdictHero } from './components/VerdictHero';

function prefersReducedMotion(): boolean {
  return (
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

function scrollToCaseFile() {
  const target = document.getElementById('case-file');
  if (!target) return;

  target.scrollIntoView?.({
    behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    block: 'start',
  });
}

export function StudioApp({ data }: { data: StudioData }) {
  const route = useHashRoute();

  const [selectedCaseId, setSelectedCaseId] = useState(() => {
    if (
      route.name === 'case' &&
      data.cases.some((caseReview) => caseReview.case_id === route.caseId)
    ) {
      return route.caseId;
    }

    return (
      data.cases.find((caseReview) => caseReview.case_id === data.initial_case)?.case_id ??
      data.cases[0].case_id
    );
  });
  const [filters, setFilters] = useState<CaseFilters>({ ...DEFAULT_FILTERS });
  const [routeNotice, setRouteNotice] = useState<string | null>(null);
  const skipNextRouteScrollRef = useRef(false);

  function openCase(caseId: string, options?: { scroll?: boolean }) {
    const target = data.cases.find((caseReview) => caseReview.case_id === caseId);
    if (!target) return;

    const shouldScroll = options?.scroll !== false;
    const nextHash = buildCaseHash(target.case_id);

    setRouteNotice(null);
    setSelectedCaseId(target.case_id);
    setFilters((current) =>
      caseMatchesFilters(target, current) ? current : { ...DEFAULT_FILTERS },
    );

    if (window.location.hash !== nextHash) {
      if (!shouldScroll) skipNextRouteScrollRef.current = true;
      window.location.hash = nextHash;
      // A hashchange handler applies the route and scrolls when appropriate.
    } else if (shouldScroll) {
      scrollToCaseFile();
    }
  }

  // Apply #/case/:id deep links, including back/forward navigation.
  useEffect(() => {
    if (route.name !== 'case') return;

    const target = data.cases.find((caseReview) => caseReview.case_id === route.caseId);
    if (!target) {
      const fallback =
        data.cases.find((caseReview) => caseReview.case_id === data.initial_case) ??
        data.cases[0];
      setRouteNotice(
        `Case “${route.caseId}” was not found in this bundle. Showing ${fallback.case_id} instead.`,
      );
      setSelectedCaseId(fallback.case_id);
      setFilters({ ...DEFAULT_FILTERS });
      return;
    }

    setRouteNotice(null);
    setSelectedCaseId(target.case_id);
    setFilters((current) =>
      caseMatchesFilters(target, current) ? current : { ...DEFAULT_FILTERS },
    );

    if (skipNextRouteScrollRef.current) {
      skipNextRouteScrollRef.current = false;
      return;
    }

    const frame = window.requestAnimationFrame?.(() => scrollToCaseFile());
    return () => {
      if (frame !== undefined) window.cancelAnimationFrame?.(frame);
    };
  }, [route, data.cases, data.initial_case]);

  // A failed deep link becomes irrelevant once the reviewer navigates elsewhere.
  useEffect(() => {
    if (route.name === 'other') setRouteNotice(null);
  }, [route]);

  // On a static host the HTML anchors are not present until the bundle loads, so
  // restore a plain section hash (for example #trace or #main-content) once.
  useEffect(() => {
    const hash = window.location.hash;
    if (!hash || hash.startsWith('#/')) return;

    const target = document.getElementById(hash.slice(1));
    if (!target) return;

    const frame = window.requestAnimationFrame?.(() =>
      target.scrollIntoView?.({
        behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        block: 'start',
      }),
    );
    return () => {
      if (frame !== undefined) window.cancelAnimationFrame?.(frame);
    };
  }, []);

  useEffect(() => {
    document.title = `${data.report.verdict} · ${data.report.candidate_policy} · FallbackVerdict`;
  }, [data.report.verdict, data.report.candidate_policy]);

  return (
    <div className="app" id="top">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <SiteHeader data={data} />

      <main id="main-content" tabIndex={-1}>
        <VerdictHero
          data={data}
          onOpenCase={(caseId) => openCase(caseId)}
        />
        <CostVsUseful report={data.report} />
        <CaseExplorer
          data={data}
          selectedCaseId={selectedCaseId}
          filters={filters}
          onFiltersChange={setFilters}
          onOpenCase={(caseId) => openCase(caseId)}
          routeNotice={routeNotice}
        />
        <TraceInspector
          data={data}
          selectedCaseId={selectedCaseId}
          onSelectCase={(caseId) => openCase(caseId, { scroll: false })}
        />
        <PolicyComparison
          data={data}
          onOpenCase={(caseId) => openCase(caseId)}
        />
        <EvidenceExport data={data} selectedCaseId={selectedCaseId} />
      </main>

      <SiteFooter data={data} />
    </div>
  );
}
