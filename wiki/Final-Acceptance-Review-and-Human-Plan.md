# Final acceptance support record — review binding, models, human review and preflight

This is the short support record requested alongside the final acceptance report.

## 1. Review binding transfer (initial fixation -> corrected)

The two independent reviewer artifacts were unchanged throughout:

- `reviewer-a.json`: 144 agree / 0 disagree, approved at `2026-12-30T11:05:58Z`;
  SHA-256 `c6268283fbfcd5e44f3f4c7e619e10ae2561df002db77b9291315f3fba68c436`.
- `reviewer-b.json`: 144 agree / 0 disagree, approved at `2026-12-30T11:05:24Z`;
  SHA-256 `70cd1d4ef6ce8de56b13bbfad5efaa952e2e6907375d3bcfcc57c68ec853caf5`.
- Final labels SHA-256 `54cfb7edae9e992eea7e877df6b59396c03b5b1fe1f52c34edc3914a5d145858`;
  corpus SHA-256 `ba5e4352562df84fc152348a7ec2ae005368748fa104674dd76e8f4af8ef3662`.
  No label was changed and no re-review was performed; the reviewers' approval
  applies to the same labels and artifact bytes.

| Binding step | Code | Commitment SHA-256 | Review record SHA-256 | What changed |
| --- | --- | --- | --- | --- |
| Initial fixation (binding commit `6128918`; code commit `66b2235`) | `66b2235` | `a5924a6c700fadb74f42e85e2c0b9d7a6c79347f714e1165efde6519811c8204` | `eec04a6d2ad6db497429fca3a00fd2adb30d27c80161ccbd854176796cd15bda` | Initial labels/commitment binding |

| Correction 1 (2026-12-30T12:17:31+01:00) | `6128918` | `0805b2e5a8d7f2010de66a78a1dd36bd781cae1d432bb50567349eb1ad0d2783` | `0c8d6a5de9c2acc70f59edae35c3d148b7f4e7bc72c932b2ce4b6a9b043bd2d6` | Policy digests bind actual model revisions and base URL; labels/artifacts unchanged |
| Correction 2 (2026-12-30T12:18:32+01:00; docs `0cbf83e` 12:18:47+01:00) | `a703459` / main `cc0e08b` | **`c521264b24f0a3b970c97f04029bc66669b3b9566f926e8a2975a2b663e76cda`** | **`635ed6b4dfc9cb488ec52b0a001498f4928bb23a402d37dc208d4b2f87043a8a`** | Exact code-tree authority across squash merge; labels/artifacts unchanged |

Binding commits: `6128918` (initial `a592`/`eec0`), `7c0e0d2` (`0805`/`0c8d`), `0cbf83e` (`c521`/`635e`); the code commits recorded inside the three commitment bindings are `66b2235`, `6128918` and `a703459` respectively. The final main merge is `cc0e08b` with the same frozen code tree.

The actual review/approval dates (`2026-12-30T11:05:24Z`, `2026-12-30T11:05:58Z`)
are preserved in the artifacts and the approved review record. The binding
corrections were metadata-only (commitment model/policy binding and exact code-tree
authority); they did not alter the source corpus, order, labels, seed, thresholds,
reviewer votes or reviewer artifact hashes. No reviewer re-approval is claimed;
the reviewer approvals are for the unchanged labels. The approved review record
used for the final run is `635ed6b4...`; the approved commitment is `c521264b...`.

## 2. Reviewer models, versions, environment and independence

- Reviewer agents: `reviewer-a` and `reviewer-b`, two separate DeepSeek Harness
  `subagent` runs, each in a fresh context with no shared conversation/reasoning
  and no access to the other reviewer's artifact before submission.
- The record available to the harness is provider `deepseek-official`, model
  identifier `deepseek-flash`, reasoning effort `max` (the harness model
  configuration in the session header). The reviewer artifacts record
  `reviewer_type: model` but do not carry a separate provider build/version
  field; the exact provider-side build/version was not exposed and is not
  invented here. Both reviewers used the same harness model family as the author
  agent; they were **not** a distinct model family. Independence is contextual
  (separate fresh agents, separate submissions, no shared author reasoning or
  other-reviewer artifact), not model-family independence.
- Environment: DeepSeek Harness subagent tool; shared local workspace; each
  reviewer read the protocol and the frozen private corpus; both saw the labels
  under review and the proposed answers. They were **not blind to the author's
  labels** and this stage is **not** a blind review and **not** a human review.
  The protocol records `blind_to_author: false`, `blind_to_other_labels: true`,
  `independent_submission_before_discussion: true`.
- Review-data/tuning separation: the evaluated P/F models are fixed Qwen2.5
  model tags/digests; no fine-tuning or model training was performed. Prompts
  v2, config, thresholds and RULES_ONLY code were frozen before the review; the
  reviewers made no label changes. No reviewer artifact, vote, label or comment
  was used to tune the evaluated P/F models, the prompt v2, thresholds, the
  policy or the corpus. The review agents' inference calls are not P/F final
  evaluation calls; **no P/F final-evaluation call was made before launch**.
  The preflight's `/api/tags` read is metadata only.
- Human review status: **not performed; no independent human reviewer was
  available.** Before stable `v1.0.0`, the planned independent manual review is
  24 critical + 24 control cases. The human reviewer must first derive the
  expected outcome from the document/task without seeing the frozen label or
  model/rules results, then compare; any material error stops the stable release,
  preserves the original assessment, and requires a separately agreed
  correction. The status remains pending until a human reviewer is engaged.

## 3. Final preflight and command protocol

- Approved revision: `cc0e08b5700fbcb17d36e5b75cb51a5f7ed480ff`; clean checkout.
- Base commitment `c521264b...`; approved review `635ed6b4...`; code tree
  `82f5a25b...`; corpus `ba5e4352...`; labels `54cfb7ed...`; order `770f03fe...`;
  seed commitment `89afabd3...`.
- Preflight at `17:12` local on the clean revision: passed (metadata-only; no P/F
  call; saved in `final-preflight-20261230.json`). Ollama address
  `http://127.0.0.1:11436` was matched to the listening process PID **3583245**
  (`ss -ltnp`); that PID was passed as `--ollama-pid`. The server was idle
  (model children started only for the run); host load was low (load average
  0.88, no competing model workload). New private output/work directories were
  used. The command was preserved without seed/corpus/labels; it used the
  approved pair, v2 config, commitment, corpus, seed file, review, and new
  private dirs.
- The one-time R0/R1 run and the separate RULES_ONLY extension are recorded in
  the final report. No thresholds, cases, seed, labels or prompts were changed;
  no selective rerun, replacement or cloud/paid resource was used.


## 4. RULES_ONLY extension pre-measurement correction

The separate RULES_ONLY extension was frozen before its first measurement
(`rules-only-final-commitment.json`, final SHA-256 `60f930c0b9fb54d05995ec671dfc4546c4687d405b33fae3dc0456e97a2f7e9c`;
initial extension freeze `ad422df8...`). One launch of the extension harness
failed at import before any HTTP request (`ModuleNotFoundError: scripts`), so no
RULES_ONLY result was produced by that launch. The harness import order was
corrected and the extension commitment was re-frozen (`ad422df8...` -> `11bb6169...`
-> `60f930c0...`) before the first measured RULES_ONLY request. The failed log is
preserved as `rules-only-attempt1-import-failure.log`. The 144 measured RULES_ONLY
requests reported in the final report are the first RULES_ONLY measurement; no
R0/R1 final run was restarted, and the R0/R1 code, main commitment, corpus, labels,
seed, thresholds and R0/R1 results were unchanged. The failed pre-request launch
is disclosed here rather than hidden.
