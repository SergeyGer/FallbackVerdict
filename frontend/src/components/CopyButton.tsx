import { useEffect, useRef, useState } from 'react';

type CopyState = 'idle' | 'copied' | 'failed';

async function copyToClipboard(text: string): Promise<void> {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    await navigator.clipboard.writeText(text);
    return;
  }

  const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.top = '0';
  textarea.style.left = '0';
  textarea.style.opacity = '0';
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();

  try {
    const copied = document.execCommand('copy');
    if (!copied) throw new Error('The browser rejected the copy command.');
  } finally {
    document.body.removeChild(textarea);
    previouslyFocused?.focus();
  }
}

export function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<CopyState>('idle');
  const timeoutRef = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
    },
    [],
  );

  async function handleClick() {
    try {
      await copyToClipboard(text);
      setState('copied');
    } catch {
      setState('failed');
    }

    if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
    timeoutRef.current = window.setTimeout(() => setState('idle'), 2400);
  }

  const visibleLabel = state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed' : 'Copy';
  const ariaLabel =
    state === 'copied'
      ? 'Command copied to clipboard'
      : state === 'failed'
        ? 'Copy failed; try again'
        : 'Copy command to clipboard';

  return (
    <span className="copy-control">
      <button
        type="button"
        className={`copy-button copy-button--${state}`}
        onClick={() => void handleClick()}
        aria-label={ariaLabel}
      >
        <svg
          className="copy-button__icon"
          viewBox="0 0 16 16"
          aria-hidden="true"
          focusable="false"
        >
          <rect x="5" y="5" width="8" height="8" rx="1" fill="none" stroke="currentColor" strokeWidth="1.4" />
          <path d="M3 11V3h8" fill="none" stroke="currentColor" strokeWidth="1.4" />
        </svg>
        {visibleLabel}
      </button>
      <span role="status" className="sr-only">
        {state === 'copied'
          ? 'Copied to clipboard.'
          : state === 'failed'
            ? 'Could not copy the command.'
            : ''}
      </span>
    </span>
  );
}
