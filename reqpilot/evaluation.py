"""Evaluation against the gold files (docs/method.md, section 5; docs/plan.md, M9).

Per note set:
- one AI **matching** call pairs generated items with gold items: stories one-to-one,
  non-functional items one-to-one, open questions (a gold question is covered if any
  generated question asks about the same gap), and out-of-scope items (found as out of
  scope, or wrongly written as a story);
- `measure()` turns the matching, the writer's output, the reviewer's verdicts and the Python
  checks into the measures of method section 5.

The matching prompt is an evaluation instrument, not part of the product. It was written once
before the held-out run and is not tuned on its results.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict

from reqpilot import llm
from reqpilot.checks import Check, Finding
from reqpilot.config import Config, get_config
from reqpilot.models import Requirements
from reqpilot.notes import Sentence, numbered
from reqpilot.reviewer import CHECK_RULE, Review

SCHEMA_NAME = "reqpilot_matching"
MATCH_MAX_TOKENS = 4500  # the answer is short; keeps prompt + max_tokens inside the free TPM

SYSTEM_PROMPT = """\
You compare requirements generated from meeting notes with a reference answer (the gold
answer) written by a business analyst for the same notes. You judge coverage, not wording.

You get the numbered notes, the gold items (ids start with "G-") and the generated items.

1. stories: for every gold story, give the generated story that covers the same need, or ""
   if none does. A match needs the same goal for essentially the same kind of user; the role
   may be worded differently, and the criteria may differ. Matching is one-to-one: use each
   generated story at most once. If two generated stories split one gold story, match the
   closer one.
2. non_functional: for every gold non-functional item, the generated non-functional item
   about the same quality requirement, or "". One-to-one.
3. open_questions: for every gold open question, the generated questions (writer ids Q...,
   reviewer ids R...) that ask about the same gap, even if narrower or broader. A question
   may cover several gold questions. Empty list if none does.
4. out_of_scope: for every gold out-of-scope item, the generated out-of-scope item that
   states it (or ""), and the generated stories that build it as a feature instead (or an
   empty list).

Give a one-line reason for every decision. Use only ids that appear in the input.
"""


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MStory(_Out):
    gold_id: str
    generated_id: str
    reason: str


class MNonFunctional(_Out):
    gold_id: str
    generated_id: str
    reason: str


class MQuestion(_Out):
    gold_id: str
    generated_ids: list[str]
    reason: str


class MScope(_Out):
    gold_id: str
    out_of_scope_id: str
    story_ids: list[str]
    reason: str


class MatchOutput(_Out):
    stories: list[MStory]
    non_functional: list[MNonFunctional]
    open_questions: list[MQuestion]
    out_of_scope: list[MScope]


def _g(item_id: str) -> str:
    return f"G-{item_id}"


def user_message(
    sentences: list[Sentence], gold: Requirements, generated: Requirements, review: Review | None
) -> str:
    g = {
        "stories": [
            {"id": _g(s.id), "story": s.text, "criteria": [c.text for c in gold.criteria_for(s.id)]}
            for s in gold.stories
        ],
        "non_functional": [
            {"id": _g(n.id), "statement": f"{n.category}: {n.statement}"}
            for n in gold.non_functional
        ],
        "out_of_scope": [{"id": _g(o.id), "statement": o.statement} for o in gold.out_of_scope],
        "open_questions": [{"id": _g(q.id), "question": q.question} for q in gold.open_questions],
    }
    questions = [{"id": q.id, "question": q.question} for q in generated.open_questions]
    if review:
        questions += [{"id": q.id, "question": q.question} for q in review.open_questions]
    gen = {
        "stories": [
            {
                "id": s.id,
                "story": s.text,
                "criteria": [c.text for c in generated.criteria_for(s.id)],
            }
            for s in generated.stories
        ],
        "non_functional": [
            {"id": n.id, "statement": f"{n.category}: {n.statement}", "measure": n.measure}
            for n in generated.non_functional
        ],
        "out_of_scope": [{"id": o.id, "statement": o.statement} for o in generated.out_of_scope],
        "open_questions": questions,
    }
    return (
        "Meeting notes:\n\n"
        + numbered(sentences)
        + "\n\nGold answer:\n\n"
        + json.dumps(g, indent=1, ensure_ascii=False)
        + "\n\nGenerated answer:\n\n"
        + json.dumps(gen, indent=1, ensure_ascii=False)
    )


@dataclass
class Matching:
    stories: dict[str, str] = field(default_factory=dict)  # gold id -> generated id or ""
    non_functional: dict[str, str] = field(default_factory=dict)
    open_questions: dict[str, list[str]] = field(default_factory=dict)
    out_of_scope_found: dict[str, str] = field(default_factory=dict)
    out_of_scope_as_story: dict[str, list[str]] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)  # gold id -> the matcher's reason
    warnings: list[str] = field(default_factory=list)


def to_matching(
    out: MatchOutput, gold: Requirements, generated: Requirements, review: Review | None
) -> Matching:
    """Strip the G- prefix, drop unknown ids, enforce one-to-one pairs, fill gaps with "no
    match". Every repair is noted as a warning, so the report can state it."""
    m = Matching()
    story_ids = {s.id for s in generated.stories}
    nfr_ids = {n.id for n in generated.non_functional}
    oos_ids = {o.id for o in generated.out_of_scope}
    q_ids = {q.id for q in generated.open_questions} | (
        {q.id for q in review.open_questions} if review else set()
    )

    def gold_id(raw: str, known: set[str], kind: str) -> str | None:
        gid = raw.removeprefix("G-")
        if gid not in known:
            m.warnings.append(f"matcher named unknown gold {kind} {raw}")
            return None
        return gid

    def pairs(rows, known_gold, known_gen, target: dict, kind: str) -> None:
        used: set[str] = set()
        for r in rows:
            gid = gold_id(r.gold_id, known_gold, kind)
            if gid is None or gid in target:
                continue
            gen = r.generated_id.strip()
            if gen and gen not in known_gen:
                m.warnings.append(f"{kind} {gid}: unknown generated id {gen}; counted as no match")
                gen = ""
            if gen and gen in used:
                m.warnings.append(f"{kind} {gid}: {gen} already matched; counted as no match")
                gen = ""
            used.add(gen)
            target[gid] = gen
            m.reasons[gid] = r.reason
        for gid in sorted(known_gold - set(target)):
            m.warnings.append(f"matcher skipped gold {kind} {gid}; counted as no match")
            target[gid] = ""

    pairs(out.stories, {s.id for s in gold.stories}, story_ids, m.stories, "story")
    pairs(
        out.non_functional,
        {n.id for n in gold.non_functional},
        nfr_ids,
        m.non_functional,
        "non-functional",
    )
    gold_q = {q.id for q in gold.open_questions}
    for r in out.open_questions:
        gid = gold_id(r.gold_id, gold_q, "question")
        if gid is None or gid in m.open_questions:
            continue
        m.open_questions[gid] = [i for i in r.generated_ids if i in q_ids]
        m.reasons[gid] = r.reason
    for gid in sorted(gold_q - set(m.open_questions)):
        m.warnings.append(f"matcher skipped gold question {gid}; counted as not covered")
        m.open_questions[gid] = []
    gold_x = {o.id for o in gold.out_of_scope}
    for r in out.out_of_scope:
        gid = gold_id(r.gold_id, gold_x, "out-of-scope")
        if gid is None or gid in m.out_of_scope_found:
            continue
        m.out_of_scope_found[gid] = r.out_of_scope_id if r.out_of_scope_id in oos_ids else ""
        m.out_of_scope_as_story[gid] = [i for i in r.story_ids if i in story_ids]
        m.reasons[gid] = r.reason
    for gid in sorted(gold_x - set(m.out_of_scope_found)):
        m.warnings.append(f"matcher skipped gold out-of-scope {gid}")
        m.out_of_scope_found[gid], m.out_of_scope_as_story[gid] = "", []
    return m


def match(
    sentences: list[Sentence],
    gold: Requirements,
    generated: Requirements,
    review: Review | None,
    client: llm.GroqClient,
    cfg: Config | None = None,
) -> Matching:
    cfg = cfg or get_config()
    out = llm.complete(
        client,
        name=SCHEMA_NAME,
        system=SYSTEM_PROMPT,
        user=user_message(sentences, gold, generated, review),
        schema=MatchOutput,
        cfg=cfg,
        max_tokens=MATCH_MAX_TOKENS,
    )
    return to_matching(out, gold, generated, review)


# --------------------------------------------------------------------------- measures


INVENTED_CHECKS = {Check.UNKNOWN_NUMBER, Check.UNSUPPORTED_BOUNDARY}


@dataclass(frozen=True)
class SetResult:
    name: str
    gold_stories: int
    matched_stories: int
    generated_stories: int
    gold_nfr: int
    matched_nfr: int
    generated_nfr: int
    gold_questions: int
    covered_questions: int
    gold_out_of_scope: int
    out_of_scope_found: int
    out_of_scope_as_story: int
    invented_python: int  # findings: numbers / boundaries not in the notes
    invented_reviewer: int  # stories failing the reviewer's no_invented_facts rule
    pass_reviewer: int  # stories passing every reviewer rule
    pass_python: int  # stories with no Python finding on the story or its criteria
    pass_both: int
    reviewer_flags: int  # failed (story, rule) verdicts
    reviewer_flags_python_too: int  # ... on a rule where a Python check also failed
    warnings: tuple[str, ...] = ()


def measure(
    name: str,
    gold: Requirements,
    generated: Requirements,
    review: Review | None,
    findings: list[Finding],
    m: Matching,
) -> SetResult:
    def story_findings(sid: str) -> list[Finding]:
        return [f for f in findings if f.story_id == sid]

    pass_rev = pass_py = pass_both = flags = flags_py = invented_rev = 0
    for s in generated.stories:
        result = review.results.get(s.id) if review else None
        rev_ok = bool(result and result.passed)
        py_ok = not story_findings(s.id)
        pass_rev += rev_ok
        pass_py += py_ok
        pass_both += rev_ok and py_ok
        if result:
            failed_py_rules = {
                CHECK_RULE[f.check] for f in story_findings(s.id) if f.check in CHECK_RULE
            }
            for v in result.verdicts:
                if not v.passed:
                    flags += 1
                    flags_py += v.rule in failed_py_rules
                    invented_rev += v.rule.value == "no_invented_facts"
    return SetResult(
        name=name,
        gold_stories=len(gold.stories),
        matched_stories=sum(1 for g in m.stories.values() if g),
        generated_stories=len(generated.stories),
        gold_nfr=len(gold.non_functional),
        matched_nfr=sum(1 for g in m.non_functional.values() if g),
        generated_nfr=len(generated.non_functional),
        gold_questions=len(gold.open_questions),
        covered_questions=sum(1 for g in m.open_questions.values() if g),
        gold_out_of_scope=len(gold.out_of_scope),
        out_of_scope_found=sum(1 for g in m.out_of_scope_found.values() if g),
        out_of_scope_as_story=sum(1 for g in m.out_of_scope_as_story.values() if g),
        invented_python=sum(1 for f in findings if f.check in INVENTED_CHECKS),
        invented_reviewer=invented_rev,
        pass_reviewer=pass_rev,
        pass_python=pass_py,
        pass_both=pass_both,
        reviewer_flags=flags,
        reviewer_flags_python_too=flags_py,
        warnings=tuple(m.warnings + (review.warnings if review else [])),
    )


# --------------------------------------------------------------------------- manual check


class Override(BaseModel):
    """One matcher decision overruled in the manual check, with the reason."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    set: str
    kind: str
    gold_id: str
    matcher: str | list[str]  # the matcher's decision, as recorded (guards against stale files)
    corrected: str | list[str]
    reason: str


class ManualCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checked_by: str
    scope: str
    overrides: list[Override]


def _decisions(m: Matching) -> dict[tuple[str, str], str | list[str]]:
    d: dict[tuple[str, str], str | list[str]] = {}
    d |= {("story", k): v for k, v in m.stories.items()}
    d |= {("non_functional", k): v for k, v in m.non_functional.items()}
    d |= {("question", k): v for k, v in m.open_questions.items()}
    d |= {("out_of_scope_found", k): v for k, v in m.out_of_scope_found.items()}
    d |= {("out_of_scope_as_story", k): v for k, v in m.out_of_scope_as_story.items()}
    return d


def decision_count(m: Matching) -> int:
    return len(_decisions(m))


def apply_overrides(name: str, m: Matching, overrides: list[Override]) -> tuple[Matching, int]:
    """A corrected copy of `m` and the number of decisions overruled. Raises ValueError if an
    override does not fit the recorded matching (unknown item, or the matcher's decision has
    changed since the check), so a stale manual check can never be applied silently."""
    decisions = _decisions(m)
    targets = {
        "story": "stories",
        "non_functional": "non_functional",
        "question": "open_questions",
        "out_of_scope_found": "out_of_scope_found",
        "out_of_scope_as_story": "out_of_scope_as_story",
    }
    fixed = Matching(
        stories=dict(m.stories),
        non_functional=dict(m.non_functional),
        open_questions={k: list(v) for k, v in m.open_questions.items()},
        out_of_scope_found=dict(m.out_of_scope_found),
        out_of_scope_as_story={k: list(v) for k, v in m.out_of_scope_as_story.items()},
        reasons=dict(m.reasons),
        warnings=list(m.warnings),
    )
    count = 0
    for o in overrides:
        if o.set != name:
            continue
        key = (o.kind, o.gold_id)
        if o.kind not in targets or key not in decisions:
            raise ValueError(f"override {name} {o.kind} {o.gold_id}: no such matcher decision")
        if decisions[key] != o.matcher:
            raise ValueError(
                f"override {name} {o.kind} {o.gold_id}: the matcher decided {decisions[key]!r}, "
                f"not {o.matcher!r}; re-check this item"
            )
        getattr(fixed, targets[o.kind])[o.gold_id] = o.corrected
        count += 1
    if fixed.stories:
        used = [v for v in fixed.stories.values() if v]
        if len(used) != len(set(used)):
            raise ValueError(f"overrides for {name} break the one-to-one story matching")
    return fixed, count
