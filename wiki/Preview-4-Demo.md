# FallbackVerdict — preview.4 one-minute demo

**Video:** [`fallbackverdict-preview4-demo.mp4`](fallbackverdict-preview4-demo.mp4) —
**60.0 s**, 1920x1080, 30 fps, H.264 + AAC, ~2.5 MB. Captioned visual reel with
a quiet locally generated ambient bed; **no voiceover**. Built from local SVG
slides by [`build_demo.py`](build_demo.py); slides and intermediates are in the
`slides/` directory (not all need to be kept for viewing). No model or cloud
service was used to make the video.

## Storyboard

| Time | Scene | Content | Evidence |
| --- | --- | --- | --- |
| 0:00–0:10 | 01 / The case | "One wrong number blocks a promotion." C014; R0 active; BLOCK; 144 capture + 144 live preview.3 evidence. | [`docs/assets/studio-c014.png`](../studio-c014.png); [`docs/preview3-development-report.md`](../../preview3-development-report.md) |
| 0:10–0:20 | 02 / C014 | Payment window 30 days vs 60-day termination notice. R1 cites L2 and returns 60: valid JSON, valid duration, wrong obligation. Independent label blocks. | Studio C014 screenshot; `CRITICAL_WRONG/C014` in the preview.3/pilot evidence |
| 0:20–0:30 | 03 / The full study | 144 captures + 144 live requests; safety 24/24 both policies; R0 45, R1 43; p95 26.5 s vs 19.5 s; CPU/useful 75.9 s vs 90.2 s (+18.9%); R1 extra 17 live route changes, 12 capture soft triggers; 2 capture losses; live 1 gain / 3 losses; INCONCLUSIVE; R1 not promoted. | [`examples/study/development-preview3/`](../../../examples/study/development-preview3/), [`docs/preview3-development-report.md`](../../preview3-development-report.md) |
| 0:30–0:40 | 04 / What works | Rules-only baseline: 48/48 useful, 0 LLM calls, 24/24 safety, p95 20 ms, 350 ms CPU total; compared with R0 45, R1 43, P_ONLY 43, F_ONLY 39, transport-only/schema 43. No model call was justified by correctness on this development set. | [`examples/study/development-preview4-rules-only/`](../../../examples/study/development-preview4-rules-only/baselines.json); [`examples/study/development-preview3-baselines/`](../../../examples/study/development-preview3-baselines/baselines.json) |
| 0:40–0:50 | 05 / The gate in action | PR #9: commit `5a70141` (R1 active) → Compare FAIL/BLOCK, reasons C014 and cost; run 52529630312. Commit `f281d86` revert to R0 → Compare SUCCESS, run 52530095511. Rollback confirmed: active policy R0; PR #9 remains open, not merged; no bypass. | [`docs/evidence/github-actions/README.md`](../../evidence/github-actions/README.md) |
| 0:50–1:00 | 06 / Preview.4 | Acceptance readiness, not a stability claim. R0 active; R1 not promoted; a negative R1 result does not block future stability work; v2 stays in the study profile; final acceptance not run; private seed/corpus/commitment prepared; stable v1.0.0 not published; the gate held. | [`docs/preview4-acceptance-readiness.md`](../../preview4-acceptance-readiness.md); [`docs/preview4-acceptance-plan.md`](../../preview4-acceptance-plan.md) |

## Rebuild

```bash
.venv/bin/python docs/assets/demo/build_demo.py
```

The build requires `ffmpeg` (with the librsvg SVG decoder) and `ffprobe`. It
reads the Studio C014 screenshot and writes the slides, the MP4 and the ambient
audio under `docs/assets/demo/`. The 60-second length is enforced by the concat
list and `-t 60`; the last scene is duplicated after the 60-second mark to keep
the final image for its full ten seconds.

**Scope:** this is a public evidence reel for the preview.3 measurements and the
preview.4 readiness state. It is **not** a final acceptance result, a promotion
PASS, a stable-release claim, or a human independent review. The 60-second
script is not a voiceover; the captions carry the narrative.
