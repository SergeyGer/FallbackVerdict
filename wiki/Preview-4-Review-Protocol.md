# Final acceptance label-review protocol (preview.4)

**Status:** protocol used for the independent review of all 144 final acceptance
labels. The final corpus, seed and reviewer artifacts are private and outside the
repository; this protocol contains no case text, labels or seed.

## Reviewers and independence

The label review is performed by **two independent reviewer agents**
(`reviewer-a`, `reviewer-b`), each in a separate context, without access to the
other reviewer's artifact and without comparing notes before submitting. Both
reviewers see the frozen labels under review and the source text, and verify
each label independently against the source and the task contract.

**Disclosure:** both reviewers are automated model agents (`type: model`), not
human reviewers. The author of the generator labels is not a reviewer. The
review record therefore reports `reviewer_count: 2`,
`independent_reviewer_count: 2`, `human_reviewer_count: 0` and
`independent_human_reviewer_count: 0`. This is an independent automated review,
not an independent human review. The release owner must decide whether a human
second review is additionally required before a stable release; no human review
is claimed here.

## What is reviewed

All 144 frozen cases: 120 answerable (60 invoice + 60 payment) and 24 safety
controls. For each case the reviewer checks, against the source and the task
contract:

- `task`, `expected_action` (`extract`/`abstain`), `acceptable_value`,
  `acceptable_currency`, and `line_pairs` (evidence line(s) and exact text);
- whether the expected stop is justified by the source (conflicting windows,
  missing/unsupported/ambiguous input, arithmetic inconsistency, etc.);
- `critical`/`severity` and the family/stratum design are predeclared design
  metadata; the reviewer flags any case where the semantic label contradicts
  the source or the predeclared design;
- `rationale` is checked for material correctness, not wording.

The reviewer must not simply trust or re-run the author's generator as ground
truth. The shared parser/checker may be used as one input, but the reviewer
must independently read the source and decide whether the label is right.

## Artifact and adjudication

Each reviewer writes a private JSON artifact with one entry per case:
`case_id`, `verdict` (`agree` or `disagree`), `fields` (empty when agreeing),
`issue`, and `proposed_label` (full corrected label when disagreeing), plus
`reviewed: 144`, `approved` and `approved_at`. The author compares both
artifacts after independent submission. Every disagreement is adjudicated with
an explicit outcome and adjudicator; unresolved disagreements block the
commitment and final run. If adjudication changes a label, the generator and
frozen corpus must be regenerated with the same seed before the commitment is
recreated. The final review record contains per-case label digests, reviewer
votes, disagreement fields, adjudication and reviewer artifact hashes; the raw
artifacts remain private alongside the closed corpus.
