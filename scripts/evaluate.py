"""M9 evaluation (docs/method.md section 5, docs/plan.md M9).

    python scripts/evaluate.py --live      # record what is missing (MAKES LIVE GROQ CALLS)
    python scripts/evaluate.py             # no calls: measures from the recordings

With --live, for each held-out set (04-06) without a recording it runs the frozen writer and
reviewer (2 calls); for each set (01-06) without a matching recording it runs the matching call
(1 call). Tuning sets 01-03 reuse the bundled recordings in examples/recorded. Everything goes
to evaluation/recorded/<set>/<kind>.json. Existing recordings are never overwritten.

Without --live it computes the measures, prints the per-item matching for checking by hand,
and rewrites the results block in docs/evaluation.md (between the "results" markers).
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reqpilot import evaluation, llm, reviewer, writer  # noqa: E402
from reqpilot.checks import run_checks  # noqa: E402
from reqpilot.config import get_config  # noqa: E402
from reqpilot.examples import NOTES_DIR, RECORDED_DIR, TITLES  # noqa: E402
from reqpilot.gold import load_gold  # noqa: E402
from reqpilot.notes import split_notes  # noqa: E402
from reqpilot.recording import Capture, save_recording  # noqa: E402

EVAL_DIR = ROOT / "evaluation" / "recorded"
GOLD_DIR = ROOT / "data" / "gold"
DOC = ROOT / "docs" / "evaluation.md"
OVERRIDES = ROOT / "evaluation" / "overrides.json"
TUNING = tuple(sorted(TITLES))
HELD_OUT = ("04_access", "05_dashboard", "06_migration")
PAUSE_S = 60
START, END = "<!-- results:start -->", "<!-- results:end -->"


def _path(name: str, kind: str) -> Path:
    if kind in ("writer", "reviewer") and name in TUNING:
        return RECORDED_DIR / name / f"{kind}.json"
    return EVAL_DIR / name / f"{kind}.json"


def _content(name: str, kind: str) -> dict:
    return llm.load_recorded(_path(name, kind))["content"]


def load_run(name: str):
    sentences = split_notes((NOTES_DIR / f"{name}.txt").read_text(encoding="utf-8"))
    gold = load_gold(GOLD_DIR / f"{name}.txt").requirements
    req = writer.to_requirements(writer.WriterOutput.model_validate(_content(name, "writer")))
    review = reviewer.to_review(
        reviewer.ReviewOutput.model_validate(_content(name, "reviewer")), req
    )
    return sentences, gold, req, review


def record(names: list[str]) -> int:
    cfg = get_config()
    transport = Capture()
    client = llm.make_client(transport=transport)
    limiter, session = llm.CallLimiter(), llm.LlmSession()

    def save(name, kind, max_tokens):
        path = save_recording(
            EVAL_DIR, name, kind, transport.last_content, cfg, transport.last_usage, max_tokens
        )
        print(f"  saved {path.relative_to(ROOT)}  usage={transport.last_usage}")
        time.sleep(PAUSE_S)

    current = ""
    try:
        for name in names:
            print(name)
            sentences = split_notes((NOTES_DIR / f"{name}.txt").read_text(encoding="utf-8"))
            if name in HELD_OUT and not _path(name, "writer").exists():
                current = f"{name}_writer"
                limiter.reserve(session)
                writer.write(sentences, client, cfg)
                save(name, "writer", cfg.llm.groq.max_tokens)
            if name in HELD_OUT and not _path(name, "reviewer").exists():
                current = f"{name}_reviewer"
                req = writer.to_requirements(
                    writer.WriterOutput.model_validate(_content(name, "writer"))
                )
                limiter.reserve(session)
                reviewer.review(sentences, req, client, cfg)
                save(name, "reviewer", cfg.llm.groq.reviewer_max_tokens)
            if not _path(name, "matching").exists():
                current = f"{name}_matching"
                sentences, gold, req, review = load_run(name)
                limiter.reserve(session)
                evaluation.match(sentences, gold, req, review, client, cfg)
                save(name, "matching", evaluation.MATCH_MAX_TOKENS)
    except llm.LlmError as e:
        print(f"FAILED ({current}): {e}")
        if path := llm.save_error_detail(e, current):
            print(f"  detail saved to {path.relative_to(ROOT)}")
        print(f"Calls used this run: {session.calls}")
        return 1
    print(f"Calls used this run: {session.calls}")
    return 0


def manual_check() -> evaluation.ManualCheck:
    return evaluation.ManualCheck.model_validate_json(OVERRIDES.read_text(encoding="utf-8"))


@dataclass
class SetRun:
    corrected: evaluation.SetResult  # headline: the matching after the manual check
    matcher_only: evaluation.SetResult
    matching: evaluation.Matching  # as the AI matcher decided
    decisions: int
    overruled: int
    gold: object
    req: object


def results(names) -> list[SetRun]:
    overrides = manual_check().overrides
    out = []
    for name in names:
        sentences, gold, req, review = load_run(name)
        m = evaluation.to_matching(
            evaluation.MatchOutput.model_validate(_content(name, "matching")), gold, req, review
        )
        fixed, overruled = evaluation.apply_overrides(name, m, overrides)
        findings = run_checks(req, sentences)
        out.append(
            SetRun(
                corrected=evaluation.measure(name, gold, req, review, findings, fixed),
                matcher_only=evaluation.measure(name, gold, req, review, findings, m),
                matching=m,
                decisions=evaluation.decision_count(m),
                overruled=overruled,
                gold=gold,
                req=req,
            )
        )
    return out


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} ({round(100 * a / b)} %)" if b else "–"


def table(rows: list[evaluation.SetResult], title: str) -> str:
    total = evaluation.SetResult(
        name="**Total**",
        **{
            f: sum(getattr(r, f) for r in rows)
            for f in evaluation.SetResult.__dataclass_fields__
            if f not in ("name", "warnings")
        },
    )
    lines = [
        f"**{title}**",
        "",
        "| Set | Story recall | Extra stories | Non-functional recall | Open-question recall "
        "| Out of scope found / built as story | Invented facts (Python / reviewer) "
        "| Quality pass (all rules) | Reviewer flags (Python too) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in [*rows, total]:
        lines.append(
            f"| {r.name} | {_pct(r.matched_stories, r.gold_stories)} "
            f"| {r.generated_stories - r.matched_stories} of {r.generated_stories} "
            f"| {_pct(r.matched_nfr, r.gold_nfr)} "
            f"| {_pct(r.covered_questions, r.gold_questions)} "
            f"| {r.out_of_scope_found} / {r.out_of_scope_as_story} of {r.gold_out_of_scope} "
            f"| {r.invented_python} / {r.invented_reviewer} "
            f"| {_pct(r.pass_both, r.generated_stories)} "
            f"| {r.reviewer_flags} ({r.reviewer_flags_python_too}) |"
        )
    return "\n".join(lines)


def agreement_table(runs: list[SetRun]) -> str:
    lines = [
        "| Set | Matcher decisions checked | Overruled | Agreement "
        "| Story recall: matcher → corrected | Open-question recall: matcher → corrected |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in runs:
        a, c = r.matcher_only, r.corrected
        lines.append(
            f"| {c.name} | {r.decisions} | {r.overruled} "
            f"| {_pct(r.decisions - r.overruled, r.decisions)} "
            f"| {a.matched_stories} → {c.matched_stories} of {c.gold_stories} "
            f"| {a.covered_questions} → {c.covered_questions} of {c.gold_questions} |"
        )
    d, o = sum(r.decisions for r in runs), sum(r.overruled for r in runs)
    ms, cs = (
        sum(getattr(r, k).matched_stories for r in runs) for k in ("matcher_only", "corrected")
    )
    mq, cq = (
        sum(getattr(r, k).covered_questions for r in runs) for k in ("matcher_only", "corrected")
    )
    gs = sum(r.corrected.gold_stories for r in runs)
    gq = sum(r.corrected.gold_questions for r in runs)
    lines.append(
        f"| **Total** | {d} | {o} | {_pct(d - o, d)} | {ms} → {cs} of {gs} | {mq} → {cq} of {gq} |"
    )
    return "\n".join(lines)


def overrides_list() -> str:
    def show(v) -> str:
        text = ", ".join(v) if isinstance(v, list) else v
        return text or "no match"

    rows = [
        "| Set | Gold item | Matcher said | Corrected to | Why |",
        "| --- | --- | --- | --- | --- |",
    ]
    for o in manual_check().overrides:
        rows.append(
            f"| {o.set} | {o.kind.replace('_', ' ')} {o.gold_id} | {show(o.matcher)} "
            f"| {show(o.corrected)} | {o.reason} |"
        )
    return "\n".join(rows)


def results_block() -> str:
    tuning, held = results(TUNING), results(HELD_OUT)
    warnings = [
        f"- {r.corrected.name}: {w}" for r in [*tuning, *held] for w in r.corrected.warnings
    ]
    return "\n\n".join(
        [
            "Headline numbers use the matching **after the manual check**: the AI matcher's "
            "decisions with the overrides listed below applied.",
            table(
                [r.corrected for r in held],
                "Held-out test sets 04-06 (written after the prompts were frozen)",
            ),
            table(
                [r.corrected for r in tuning],
                "Tuning sets 01-03 (used to tune the prompts, so optimistic)",
            ),
            "**AI matcher against the manual check**",
            agreement_table([*held, *tuning]),
            "**Matcher decisions overruled in the manual check**",
            overrides_list(),
            "Matching repairs and reviewer warnings: "
            + ("none." if not warnings else "\n\n" + "\n".join(warnings)),
        ]
    )


def write_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    i, j = text.index(START) + len(START), text.index(END)
    DOC.write_text(text[:i] + "\n" + results_block() + "\n" + text[j:], encoding="utf-8")


def print_matching() -> None:
    for run in results([*TUNING, *HELD_OUT]):
        r, m, gold, req = run.corrected, run.matching, run.gold, run.req
        gen = {s.id: s.text for s in req.stories}
        print(f"\n=== {r.name} (matcher decisions as recorded)")
        for s in gold.stories:
            g = m.stories[s.id]
            print(f"  {s.id} -> {g or '-'}: {s.text}")
            print(f"      {gen.get(g, '')}\n      ({m.reasons.get(s.id)})")
        for q in gold.open_questions:
            print(f"  {q.id} -> {m.open_questions[q.id]}: {q.question} ({m.reasons.get(q.id)})")
        for n in gold.non_functional:
            print(f"  {n.id} -> {m.non_functional[n.id] or '-'}: {n.statement}")
        for o in gold.out_of_scope:
            print(f"  {o.id} -> found {m.out_of_scope_found[o.id] or '-'}, as story "
                  f"{m.out_of_scope_as_story[o.id]}: {o.statement}")  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="record what is missing")
    parser.add_argument("--details", action="store_true", help="print the matching per item")
    args = parser.parse_args()
    if args.live:
        return record([*TUNING, *HELD_OUT])
    if args.details:
        print_matching()
    write_doc()
    print(f"updated {DOC.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
