import { useEffect, useState } from 'react';

export type HashRoute = { name: 'case'; caseId: string } | { name: 'other' };

const OTHER_ROUTE: HashRoute = { name: 'other' };

function safeDecode(value: string): string | null {
  try {
    return decodeURIComponent(value);
  } catch {
    return null;
  }
}

/**
 * Hash routing keeps deep links server-free:
 *   #/case/C014  -> the C014 case file
 * Anything else (including section anchors) is left to native browser scrolling.
 */
export function parseHashRoute(hash: string): HashRoute {
  const withoutHash = hash.startsWith('#') ? hash.slice(1) : hash;
  if (!withoutHash.startsWith('/')) return OTHER_ROUTE;

  const path = withoutHash.slice(1).split('?')[0];
  const segments = path.split('/').filter(Boolean);
  if (segments.length !== 2 || segments[0] !== 'case') return OTHER_ROUTE;

  const caseId = safeDecode(segments[1]);
  if (!caseId) return OTHER_ROUTE;
  return { name: 'case', caseId };
}

export function buildCaseHash(caseId: string): string {
  return `#/case/${encodeURIComponent(caseId)}`;
}

export function useHashRoute(): HashRoute {
  const [route, setRoute] = useState<HashRoute>(() => {
    if (typeof window === 'undefined') return OTHER_ROUTE;
    return parseHashRoute(window.location.hash);
  });

  useEffect(() => {
    const handleHashChange = () => setRoute(parseHashRoute(window.location.hash));
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  return route;
}
