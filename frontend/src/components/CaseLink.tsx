import type { MouseEvent, ReactNode } from 'react';
import { buildCaseHash } from '../lib/routing';

interface CaseLinkProps {
  caseId: string;
  onOpenCase: (caseId: string) => void;
  className?: string;
  children: ReactNode;
  ariaLabel?: string;
}

/**
 * A real anchor (so copy-link and open-in-new-tab still work) with an
 * in-page click handler that avoids reloading and scrolls to the case file.
 */
export function CaseLink({ caseId, onOpenCase, className, children, ariaLabel }: CaseLinkProps) {
  function handleClick(event: MouseEvent<HTMLAnchorElement>) {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    ) {
      return;
    }

    event.preventDefault();
    onOpenCase(caseId);
  }

  return (
    <a
      href={buildCaseHash(caseId)}
      className={className}
      onClick={handleClick}
      aria-label={ariaLabel}
    >
      {children}
    </a>
  );
}
