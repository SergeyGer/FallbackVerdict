import { useCallback, useEffect, useState } from 'react';
import type { StudioData } from '../types';

export type StudioDataState =
  | { status: 'loading' }
  | { status: 'ready'; data: StudioData }
  | { status: 'error'; message: string };

function isStudioData(value: unknown): value is StudioData {
  if (!value || typeof value !== 'object') return false;

  const record = value as Record<string, unknown>;
  const report = record.report as { R0?: unknown; R1?: unknown } | undefined;

  return Boolean(
    report?.R0 &&
      report?.R1 &&
      Array.isArray(record.cases) &&
      record.cases.length > 0 &&
      Array.isArray(record.scenarios) &&
      Array.isArray(record.exports) &&
      typeof record.initial_case === 'string' &&
      typeof record.evidence_label === 'string' &&
      typeof record.evidence_type === 'string',
  );
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return 'An unknown error occurred while loading the evidence.';
}

/**
 * Load the generated studio bundle from the site base path. This is the only
 * network request the application makes at runtime.
 */
export function useStudioData(): StudioDataState & { retry: () => void } {
  const [state, setState] = useState<StudioDataState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: 'loading' });

    async function load() {
      try {
        const response = await fetch(`${import.meta.env.BASE_URL}data/studio.json`, {
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(
            `The evidence bundle could not be loaded (HTTP ${response.status}). Check that data/studio.json was published with the site.`,
          );
        }

        const payload: unknown = await response.json();
        if (!isStudioData(payload)) {
          throw new Error(
            'data/studio.json did not contain the expected report, cases, scenarios, and versioned exports.',
          );
        }

        if (!controller.signal.aborted) {
          setState({ status: 'ready', data: payload });
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === 'AbortError') return;
        setState({ status: 'error', message: errorMessage(error) });
      }
    }

    void load();
    return () => controller.abort();
  }, [attempt]);

  const retry = useCallback(() => setAttempt((current) => current + 1), []);

  return { ...state, retry };
}
