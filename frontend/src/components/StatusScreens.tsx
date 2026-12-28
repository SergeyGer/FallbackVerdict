import { PROJECT_LINKS } from '../lib/links';
import { Brand } from './Logo';

function StatusFooter() {
  return (
    <footer className="status-footer">
      <nav aria-label="Project links">
        <a href={PROJECT_LINKS.repository} target="_blank" rel="noopener noreferrer">
          GitHub <span aria-hidden="true">↗</span>
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
        <a href={PROJECT_LINKS.wiki} target="_blank" rel="noopener noreferrer">
          Wiki <span aria-hidden="true">↗</span>
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      </nav>
      <p>Preview · authored fixture · real 120-case CPU study NOT RUN</p>
    </footer>
  );
}

export function LoadingScreen() {
  return (
    <div className="status-screen" id="top">
      <a className="skip-link" href="#status-main">
        Skip to content
      </a>
      <header className="status-header">
        <Brand href="#top" />
        <span className="evidence-stamp evidence-stamp--amber">Preview</span>
      </header>
      <main className="status-main" id="status-main" tabIndex={-1} role="status" aria-live="polite">
        <p className="kicker">Loading evidence bundle</p>
        <h1>
          Reading <span className="mono">studio.json</span>…
        </h1>
        <div className="loading-rule" aria-hidden="true">
          <span />
        </div>
        <p className="status-copy">
          Fetching the verdict, case files, and precomputed scenarios from this site. No external
          request is made.
        </p>
      </main>
      <StatusFooter />
    </div>
  );
}

export function ErrorScreen({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="status-screen" id="top">
      <a className="skip-link" href="#status-main">
        Skip to content
      </a>
      <header className="status-header">
        <Brand href="#top" />
        <span className="evidence-stamp evidence-stamp--amber">Evidence unavailable</span>
      </header>
      <main className="status-main" id="status-main" tabIndex={-1}>
        <div className="error-card" role="alert">
          <p className="kicker">Could not open the review</p>
          <h1>The verdict could not be loaded.</h1>
          <p className="status-copy">{message}</p>
          <p className="status-hint">
            If you are running locally, run <code>npm run dev</code> from <code>frontend/</code>. On
            a static host, confirm <code>data/studio.json</code> was published under the
            <code> /FallbackVerdict/</code> base path.
          </p>
          <button type="button" className="button button--primary" onClick={onRetry}>
            Try loading again
          </button>
        </div>
      </main>
      <StatusFooter />
    </div>
  );
}
