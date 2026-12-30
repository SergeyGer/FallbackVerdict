#!/usr/bin/env python3
"""Build the 60-second captioned preview.4 demo video from local SVG slides.

The video is a visual evidence reel: C014, the measured preview.3 CPU study, the
development policy comparison (including the preview.4 rules-only baseline), the
PR #9 block/revert demonstration and the preview.4 readiness limits. It has an
ambient audio bed and on-screen captions, not a voiceover.
"""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
SLIDES = OUT / "slides"
STUDIO = ROOT / "docs" / "assets" / "studio-c014.png"

CREAM = "#f4eee1"
INK = "#17212b"
MUTED = "#6d6658"
RED = "#c63d33"
GREEN = "#2e7558"
GOLD = "#b9871f"
BLUE = "#1f4d6b"
DARK = "#101a24"
LIGHT = "#f1eadb"

FONT = "DejaVu Sans, sans-serif"
SERIF = "DejaVu Serif, serif"


def esc(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x: int, y: int, value: str, size: int = 34, fill: str = INK, weight: str = "normal", family: str = FONT, anchor: str = "start", spacing: str | None = None) -> str:
    extra = f' letter-spacing="{spacing}"' if spacing else ""
    return f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{extra}>{esc(value)}</text>'


def brand(x: int = 110, y: int = 88, dark: bool = False) -> str:
    fill = LIGHT if dark else INK
    return (
        f'<circle cx="{x + 29}" cy="{y - 10}" r="29" fill="{RED}"/>'
        + text(x + 29, y - 1, "FV", 23, "#ffffff", "bold", anchor="middle")
        + text(x + 76, y, "Fallback", 34, fill, "bold", family=SERIF)
        + f'<text x="{x + 223}" y="{y}" font-family="{SERIF}" font-size="34" font-style="italic" font-weight="bold" fill="{RED}">Verdict</text>'
    )


def footer(value: str, dark: bool = False, number: str = "") -> str:
    fill = "#9ca6ad" if dark else MUTED
    out = text(110, 1018, value, 20, fill)
    if number:
        out += text(1810, 1018, number, 20, fill, anchor="end")
    return out


def wrap(svg: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">{svg}</svg>'


def slide1() -> str:
    parts = [f'<rect width="1920" height="1080" fill="{CREAM}"/>']
    parts += [brand(), text(110, 250, "CASE STUDY / PROMOTION GATE", 22, RED, "bold", spacing="3")]
    parts += [text(108, 390, "One wrong number", 104, INK, "bold", family=SERIF)]
    parts += [text(108, 505, "blocks a promotion.", 104, INK, "bold", family=SERIF)]
    parts += [text(112, 610, "C014: R1 returns a valid JSON answer with a real duration —", 31, MUTED)]
    parts += [text(112, 652, "on the wrong obligation.", 31, MUTED)]
    parts += [f'<rect x="110" y="680" width="780" height="2" fill="{INK}" opacity="0.25"/>']
    parts += [text(110, 740, "Measured locally on CPU", 25, BLUE, "bold", spacing="1")]
    parts += [text(110, 790, "144 direct captures  ·  144 live R0/R1 requests  ·  24 safety controls", 27, INK)]
    parts += [text(110, 838, "v1.0.0-preview.3 evidence  →  v1.0.0-preview.4 acceptance readiness", 27, INK)]
    parts += [f'<rect x="1350" y="280" width="460" height="460" rx="28" fill="{DARK}"/>']
    parts += [text(1580, 440, "BLOCK", 96, "#ffffff", "bold", family=SERIF, anchor="middle")]
    parts += [text(1580, 510, "CRITICAL_WRONG/C014", 25, "#f0b8ae", "bold", anchor="middle")]
    parts += [text(1580, 560, "COST_INCREASE_OVER_10_PERCENT", 18, "#9ca6ad", anchor="middle")]
    parts += [text(1580, 650, "R0 stays active", 27, "#8fd3b4", "bold", anchor="middle")]
    parts += [footer("FallbackVerdict · local CPU evidence · no stable v1.0.0 claimed", number="01 / 06")]
    return wrap("".join(parts))


def slide2() -> str:
    image = base64.b64encode(STUDIO.read_bytes()).decode("ascii")
    parts = [f'<rect width="1920" height="1080" fill="{CREAM}"/>']
    parts += [brand(), text(110, 222, "01  THE CASE", 22, RED, "bold", spacing="3")]
    parts += [text(108, 320, "C014 — a valid duration,", 48, INK, "bold", family=SERIF)]
    parts += [text(108, 382, "the wrong obligation.", 48, INK, "bold", family=SERIF)]
    parts += [text(112, 465, "The payment window is 30 days.", 29, INK, "bold")]
    parts += [text(112, 520, "The 60-day termination notice is a real", 24, MUTED)]
    parts += [text(112, 558, "duration on a real line, but it answers", 24, MUTED)]
    parts += [text(112, 596, "a different question.", 24, MUTED)]
    parts += [text(112, 680, "R1 cites L2 and returns 60.", 28, RED, "bold")]
    parts += [text(112, 730, "JSON is valid. The duration is valid.", 24, INK)]
    parts += [text(112, 768, "The answer is wrong.", 24, INK)]
    parts += [f'<rect x="108" y="815" width="600" height="2" fill="{INK}" opacity="0.2"/>']
    parts += [text(112, 868, "Runtime checks cannot tell which", 22, MUTED)]
    parts += [text(112, 903, "obligation the question asks for;", 22, MUTED)]
    parts += [text(112, 938, "the independent label can. That is", 22, MUTED)]
    parts += [text(112, 973, "why C014 blocks.", 22, MUTED)]
    parts += [f'<rect x="810" y="190" width="1000" height="700" rx="16" fill="#ffffff" stroke="#d9cfbb" stroke-width="2"/>']
    parts += [f'<image x="830" y="210" width="960" height="667" href="data:image/png;base64,{image}"/>']
    parts += [text(810, 940, "Studio · authored C014 case · R0 useful, R1 wrong", 20, MUTED)]
    parts += [footer("Real Studio evidence from the repository", number="02 / 06")]
    return wrap("".join(parts))


def slide3() -> str:
    parts = [f'<rect width="1920" height="1080" fill="{DARK}"/>']
    parts += [brand(dark=True), text(110, 222, "02  THE FULL STUDY", 22, "#e2b7a8", "bold", spacing="3")]
    parts += [text(108, 320, "144 captures. 144 live requests.", 70, LIGHT, "bold", family=SERIF)]
    parts += [text(112, 385, "The preview.3 development run was real — and it did not promote R1.", 30, "#b9c1c7")]
    cards = [
        ("R0 useful", "45 / 48", "base policy", "#8fd3b4"),
        ("R1 useful", "43 / 48", "candidate", "#f0b8ae"),
        ("Safety", "24 / 24", "both policies", "#f3d48a"),
        ("R1 extra route changes", "17", "12 capture soft triggers", "#b9c1c7"),
    ]
    for index, (label, value, note, color) in enumerate(cards):
        x = 110 + index * 440
        parts += [f'<rect x="{x}" y="470" width="400" height="190" rx="16" fill="#182736" stroke="#2d3c4a"/>']
        parts += [text(x + 28, 520, label, 23, "#9fb0bc", "bold", spacing="1")]
        parts += [text(x + 28, 600, value, 68, color, "bold", family=SERIF)]
        parts += [text(x + 28, 640, note, 20, "#9fb0bc")]
    parts += [text(110, 745, "R1 p95 19.5 s  ·  R0 p95 26.5 s", 30, LIGHT, "bold")]
    parts += [text(110, 795, "R1 CPU per useful 90.2 s  vs  R0 75.9 s  →  +18.9%, above the 10% efficiency limit", 27, "#e4c07b")]
    parts += [text(110, 850, "Development verdict: INCONCLUSIVE (tuning evidence)  ·  R1 captures 2 losses, live 1 gain / 3 losses  ·  R1 NOT promoted", 25, "#b9c1c7")]
    parts += [text(110, 912, "Safety 24/24 in both policies, capture and live. Zero forbidden, late, wrong or missing.", 24, "#8fd3b4")]
    parts += [footer("Source: docs/preview3-development-report.md · run preview3-full-20261229c", dark=True, number="03 / 06")]
    return wrap("".join(parts))


def slide4() -> str:
    rows = [
        ("RULES_ONLY · 0 LLM calls", 48, "7.3 ms", "20 ms", "#2e7558", True),
        ("R0", 45, "75,873 ms", "26,461 ms", "#1f4d6b", False),
        ("R1", 43, "90,223 ms", "19,479 ms", "#c63d33", False),
        ("P_ONLY", 43, "52,704 ms", "8,375 ms", "#6d6658", False),
        ("F_ONLY", 39, "83,882 ms", "16,012 ms", "#6d6658", False),
        ("TRANSPORT_ONLY", 43, "44,336 ms", "6,457 ms", "#6d6658", False),
        ("TRANSPORT_SCHEMA", 43, "43,461 ms", "6,908 ms", "#6d6658", False),
    ]
    parts = [f'<rect width="1920" height="1080" fill="{CREAM}"/>']
    parts += [brand(), text(110, 222, "03  WHAT ACTUALLY WORKS", 22, RED, "bold", spacing="3")]
    parts += [text(108, 310, "The rules-only baseline wins on this development set.", 55, INK, "bold", family=SERIF)]
    parts += [text(112, 362, "Same development cases and host · 0 LLM calls · 48 useful answers · 24/24 safety", 24, MUTED)]
    parts += [text(130, 430, "Policy", 20, MUTED, "bold", spacing="1")]
    parts += [text(1120, 430, "Useful /48", 20, MUTED, "bold", spacing="1")]
    parts += [text(1310, 430, "CPU per useful", 20, MUTED, "bold", spacing="1")]
    parts += [text(1810, 430, "p95 main", 20, MUTED, "bold", spacing="1", anchor="end")]
    base_y = 485
    for index, (label, value, cpu, p95, color, highlight) in enumerate(rows):
        y = base_y + index * 63
        if highlight:
            parts += [f'<rect x="100" y="{y - 34}" width="1720" height="58" rx="10" fill="#e4efe6" stroke="#2e7558" stroke-width="2"/>']
        parts += [text(130, y + 3, label, 24, color, "bold")]
        bar_width = int(value / 48 * 590)
        parts += [f'<rect x="500" y="{y - 16}" width="600" height="28" rx="7" fill="#e5dccb"/>']
        parts += [f'<rect x="500" y="{y - 16}" width="{bar_width}" height="28" rx="7" fill="{color}"/>']
        parts += [text(1120, y + 5, str(value), 28, color, "bold")]
        parts += [text(1310, y + 4, cpu, 22, INK, "bold")]
        parts += [text(1810, y + 4, p95, 22, INK, "bold", anchor="end")]
    parts += [text(110, 952, "RULES_ONLY: 72 live rows, 0 LLM calls, 24/24 safety, 350 ms CPU total. R0/R1/P/F/T/S: preview.3 baseline, same host/pair; RULES_ONLY: preview.4 baseline.", 20, INK)]
    parts += [text(110, 984, "No model call was justified by correctness on this development set. Safety and CPU per useful: docs/preview4-acceptance-readiness.md.", 20, INK)]
    parts += [footer("Development evidence; final acceptance not run. Safety and CPU per useful are in docs/preview4-acceptance-readiness.md.", number="04 / 06")]
    return wrap("".join(parts))


def slide5() -> str:
    parts = [f'<rect width="1920" height="1080" fill="{DARK}"/>']
    parts += [brand(dark=True), text(110, 222, "04  THE GATE IN ACTION", 22, "#e2b7a8", "bold", spacing="3")]
    parts += [text(108, 320, "PR #9: blocked, then rolled back.", 68, LIGHT, "bold", family=SERIF)]
    parts += [f'<rect x="110" y="410" width="880" height="330" rx="18" fill="#1d2b37" stroke="#3d4a55" stroke-width="2"/>']
    parts += [text(150, 470, "5a70141  ·  R1 active", 27, "#f0b8ae", "bold")]
    parts += [text(150, 530, "Compare: FAIL / BLOCK", 44, "#ffffff", "bold", family=SERIF)]
    parts += [text(150, 590, "CRITICAL_WRONG/C014", 28, "#f0b8ae", "bold")]
    parts += [text(150, 635, "COST_INCREASE_OVER_10_PERCENT", 22, "#c7d0d7")]
    parts += [text(150, 690, "Trusted gate run 52529630312 · 13:22:16Z", 20, "#9fb0bc")]
    parts += [f'<rect x="1030" y="410" width="780" height="330" rx="18" fill="#1d2b37" stroke="#3d4a55" stroke-width="2"/>']
    parts += [text(1070, 470, "f281d86  ·  revert to R0", 27, "#8fd3b4", "bold")]
    parts += [text(1070, 530, "Compare: SUCCESS", 44, "#ffffff", "bold", family=SERIF)]
    parts += [text(1070, 590, "R0 active again; C014 restored", 25, "#c7d0d7")]
    parts += [text(1070, 635, "Trusted gate run 52530095511 · 13:24:53Z", 20, "#9fb0bc")]
    parts += [text(1070, 690, "same protected-base gate, no bypass", 20, "#9fb0bc")]
    parts += [text(110, 820, "Rollback confirmed: active policy is R0. PR #9 stays open as a demonstration and is not merged.", 30, "#f3d48a", "bold")]
    parts += [text(110, 872, "PR #8's temporary admin bypass was accepted once for bootstrap; the current ruleset has no bypass actors.", 23, "#b9c1c7")]
    parts += [text(110, 918, "Evidence: docs/evidence/github-actions/README.md", 22, "#9fb0bc")]
    parts += [footer("Real PR/run metadata and gate results from the preserved evidence snapshot", dark=True, number="05 / 06")]
    return wrap("".join(parts))


def slide6() -> str:
    parts = [f'<rect width="1920" height="1080" fill="{CREAM}"/>']
    parts += [brand(), text(110, 222, "05  PREVIEW.4", 22, RED, "bold", spacing="3")]
    parts += [text(108, 340, "Acceptance readiness,", 86, INK, "bold", family=SERIF)]
    parts += [text(108, 445, "not a stability claim.", 86, INK, "bold", family=SERIF)]
    parts += [f'<rect x="110" y="540" width="1700" height="2" fill="{INK}" opacity="0.25"/>']
    bullets = [
        ("R0 active", "R1 not promoted — a negative R1 result is allowed and does not block future stability work"),
        ("v2 stays in the study profile", "the default active profile keeps the protected v1 prompts"),
        ("Final acceptance not run", "private seed/corpus and commitment prepared; no final model call, no stable v1.0.0"),
        ("The gate held", "safety 24/24 · rules-only 48/48 · PR #9 remains a demonstration without merge"),
    ]
    for index, (head, note) in enumerate(bullets):
        y = 610 + index * 82
        parts += [text(130, y, head, 30, GREEN if index < 2 else INK, "bold")]
        parts += [text(710, y, note, 26, MUTED)]
    parts += [text(110, 960, "Evidence: docs/preview3-development-report.md  ·  docs/preview4-acceptance-readiness.md  ·  docs/release-evidence.md", 22, INK)]
    parts += [footer("FallbackVerdict v1.0.0-preview.4 — Acceptance Readiness", number="06 / 06")]
    return wrap("".join(parts))


SCENES = [slide1, slide2, slide3, slide4, slide5, slide6]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main() -> int:
    SLIDES.mkdir(parents=True, exist_ok=True)
    list_lines: list[str] = []
    for index, builder in enumerate(SCENES, start=1):
        svg = SLIDES / f"slide-{index}.svg"
        png = SLIDES / f"slide-{index}.png"
        svg.write_text(builder(), encoding="utf-8")
        run(["ffmpeg", "-y", "-i", str(svg), "-frames:v", "1", str(png)])
        list_lines.append(f"file '{png}'\nduration 10\n")
    # The concat demuxer ignores the duration of the final file; repeat the last
    # slide after the 60-second mark and cut at 60 so scene 06 gets its full 10 s.
    list_lines.append(f"file '{SLIDES / 'slide-6.png'}'\nduration 10\n")
    concat = SLIDES / "concat.txt"
    concat.write_text("".join(list_lines), encoding="utf-8")
    silent = SLIDES / "video-silent.mp4"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
        "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-t", "60", str(silent),
    ])
    # Quiet local ambient bed; no narration. Fades in/out.
    audio = SLIDES / "ambient.wav"
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=110:duration=60",
        "-f", "lavfi", "-i", "sine=frequency=164.81:duration=60",
        "-f", "lavfi", "-i", "sine=frequency=220:duration=60",
        "-filter_complex",
        "[0:a]volume=0.025[a];[1:a]volume=0.012[b];[2:a]volume=0.008[c];[a][b][c]amix=inputs=3,"
        "lowpass=f=900,afade=t=in:st=0:d=2,afade=t=out:st=57:d=3[out]",
        "-map", "[out]", "-ar", "48000", "-ac", "2", str(audio),
    ])
    target = OUT / "fallbackverdict-preview4-demo.mp4"
    run([
        "ffmpeg", "-y", "-i", str(silent), "-i", str(audio), "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
        "-shortest", "-movflags", "+faststart", str(target),
    ])
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
