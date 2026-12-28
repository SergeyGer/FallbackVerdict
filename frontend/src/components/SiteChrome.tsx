import type { ReactNode } from 'react';
import type { StudioData } from '../types';
import { PROJECT_LINKS } from '../lib/links';
import { Brand } from './Logo';

function ExternalLink({
  href,
  children,
  className,
}: {
  href: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <a
      href={href}
      className={className}
      target="_blank"
      rel="noopener noreferrer"
    >
      {children}
      <span className="external-mark" aria-hidden="true">
        {' '}
        ↗
      </span>
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

export function SiteHeader({ data }: { data: StudioData }) {
  const softwareStatus = data.profile_status.software_status ?? 'PREVIEW';
  const realStudyStatus = data.profile_status.real_model_study ?? 'NOT RUN';

  return (
    <header className="site-header">
      <div className="utility-bar">
        <div className="wrap utility-bar__inner">
          <span
            className="evidence-stamp evidence-stamp--amber"
            title={`Evidence type: ${data.evidence_type}`}
          >
            Authored fixture
          </span>
          <span className="utility-bar__evidence">
            <span className="utility-bar__evidence-long">{data.evidence_label}</span>
            <span className="utility-bar__evidence-short">
              Authored fixture · all attempts on time · simulated microdollars
            </span>
          </span>
          <span className="utility-bar__preview">
            <span className="utility-bar__preview-long">
              {softwareStatus} · real 120-case CPU study: {realStudyStatus}
            </span>
            <span className="utility-bar__preview-short">
              {softwareStatus} · CPU study: {realStudyStatus}
            </span>
          </span>
          <nav className="utility-links" aria-label="Project links">
            <ExternalLink href={PROJECT_LINKS.repository}>GitHub</ExternalLink>
            <ExternalLink href={PROJECT_LINKS.wiki}>Wiki</ExternalLink>
          </nav>
        </div>
      </div>

      <div className="masthead">
        <div className="wrap masthead__inner">
          <Brand />
          <nav className="section-nav" aria-label="On this page">
            <a href="#scoreboard">Cost</a>
            <a href="#changed-answers">Changed answers</a>
            <a href="#trace">Trace</a>
            <a href="#compare">Compare</a>
            <a href="#evidence">Evidence</a>
          </nav>
        </div>
      </div>
    </header>
  );
}

export function SiteFooter({ data }: { data: StudioData }) {
  const softwareStatus = data.profile_status.software_status ?? 'PREVIEW';
  const realStudyStatus = data.profile_status.real_model_study ?? 'NOT RUN';

  return (
    <footer className="site-footer">
      <div className="wrap footer-grid">
        <div className="footer-brand">
          <Brand href="#top" />
          <p className="footer-lede">
            A reproducible studio for judging LLM fallback policies by their evidence, not their
            rerun claims.
          </p>
          <p className="footer-preview">
            {softwareStatus} · real 120-case CPU study {realStudyStatus} · cloud profile{' '}
            {data.profile_status.cloud_profile ?? 'NOT RUN'}.
          </p>
        </div>

        <div>
          <h2 className="footer-heading">Project</h2>
          <ul className="footer-links">
            <li>
              <ExternalLink href={PROJECT_LINKS.repository}>GitHub repository</ExternalLink>
            </li>
            <li>
              <ExternalLink href={PROJECT_LINKS.wiki}>Wiki</ExternalLink>
            </li>
          </ul>
          <p className="footer-meta">
            Spec {data.spec_version} · harness {data.harness_version} · schema {data.schema_version}
          </p>
        </div>

        <div>
          <h2 className="footer-heading">Evidence limits</h2>
          <ul className="footer-limits">
            {data.limitations.map((limitation) => (
              <li key={limitation}>{limitation}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="wrap footer-fineprint">
        <span>
          Evidence type: <code>{data.evidence_type}</code>
        </span>
        <span>{data.evidence_label}</span>
        <span>Evidence links are static files; no API or analytics requests.</span>
      </div>
    </footer>
  );
}
