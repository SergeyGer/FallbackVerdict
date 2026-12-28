import { GoldBadge, RuntimeBadge } from './Badges';

/**
 * Repeated in the case file and the trace inspector so a reviewer never has to
 * guess which badge is a validator result and which is the authored gold label.
 */
export function RuntimeGoldKey() {
  return (
    <div className="kind-key" role="note" aria-label="How runtime checks and independent labels differ">
      <p className="kind-key__title">Two different instruments</p>
      <div className="kind-key__items">
        <div className="kind-key__item">
          <RuntimeBadge check="PASS" />
          <p>
            <strong>Runtime check</strong> is deterministic: schema, citation, and check codes. It
            cannot know which obligation the question asked about.
          </p>
        </div>
        <div className="kind-key__item">
          <GoldBadge outcome="useful" />
          <p>
            <strong>Independent label</strong> is the authored gold outcome, applied after the fact
            for evaluation. The policy never sees it.
          </p>
        </div>
      </div>
    </div>
  );
}
