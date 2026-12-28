import type { SourceLineView } from '../lib/cases';
import { titleCase } from '../lib/format';

function citationSummary(line: SourceLineView): string {
  return line.citations
    .map((citation) => `${citation.lane} on ${citation.policy} (${titleCase(citation.outcome)})`)
    .join('; ');
}

export function SourceLines({ lines }: { lines: SourceLineView[] }) {
  return (
    <ol
      className="source-lines"
      aria-label="Source lines with decisive obligations and runtime-valid distractors"
    >
      {lines.map((line) => (
        <li className={`source-line source-line--${line.kind}`} key={line.id}>
          <span className="source-line__id">
            <span className="sr-only">Line </span>
            {line.id}
          </span>
          <div className="source-line__body">
            <p className="source-line__text">{line.text}</p>
            {line.note || line.kind !== 'neutral' ? (
              <div className="source-line__annotation">
                {line.kind === 'label' ? (
                  <span className="line-flag line-flag--label">
                    Independent label
                    {line.labelRole ? ` · ${line.labelRole}` : ''}
                  </span>
                ) : null}
                {line.kind === 'distractor' ? (
                  <span className="line-flag line-flag--distractor">
                    Runtime-valid distractor
                  </span>
                ) : null}
                {line.note ? <span className="source-line__note">{line.note}</span> : null}
                {line.kind === 'distractor' && line.citations.length > 0 ? (
                  <span className="source-line__citations">
                    Cited by {citationSummary(line)}
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        </li>
      ))}
    </ol>
  );
}
