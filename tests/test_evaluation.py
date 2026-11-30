"""Evaluation code on hand-built data and FAKE matching answers. No live calls."""

from reqpilot import evaluation as ev
from reqpilot.checks import Check, Finding
from reqpilot.models import (
    AcceptanceCriterion,
    NonFunctional,
    OpenQuestion,
    OutOfScope,
    Requirements,
    ReviewResult,
    Rule,
    RuleVerdict,
    Story,
)
from reqpilot.notes import split_notes
from reqpilot.reviewer import Review
from tests.fakes import client


def _story(i, goal="to do a thing"):
    return Story(id=f"S{i}", role="clerk", goal=goal, benefit="work is done", source_sentences=[1])


def _ac(i):
    return AcceptanceCriterion(id=f"S{i}-AC1", story_id=f"S{i}", given="a", when="b", then="c")


GOLD = Requirements(
    stories=[_story(1), _story(2), _story(3)],
    criteria=[_ac(1), _ac(2), _ac(3)],
    non_functional=[NonFunctional(id="N1", category="volume", statement="1,000 a day")],
    out_of_scope=[OutOfScope(id="X1", statement="faxes stay as today")],
    open_questions=[
        OpenQuestion(id="Q1", question="Who?"),
        OpenQuestion(id="Q2", question="When?"),
    ],
)
GEN = Requirements(
    stories=[_story(1), _story(2), _story(3), _story(4)],
    criteria=[_ac(1), _ac(2), _ac(3), _ac(4)],
    open_questions=[OpenQuestion(id="Q1", question="Who exactly?")],
)


def _verdicts(failed=()):
    return [RuleVerdict(rule=r, passed=r not in failed, reason="x" if r in failed else "")
            for r in Rule]  # fmt: skip


def _review():
    r = Review()
    r.results = {
        "S1": ReviewResult(story_id="S1", verdicts=_verdicts()),
        "S2": ReviewResult(story_id="S2", verdicts=_verdicts({Rule.NO_INVENTED_FACTS})),
        "S3": ReviewResult(story_id="S3", verdicts=_verdicts({Rule.SINGLE_GOAL})),
        "S4": ReviewResult(story_id="S4", verdicts=_verdicts()),
    }
    r.open_questions = [OpenQuestion(id="R1", question="When?", origin="reviewer")]
    return r


def _out(**kw):
    base = {
        "stories": [
            {"gold_id": "G-S1", "generated_id": "S1", "reason": "same"},
            {"gold_id": "G-S2", "generated_id": "S1", "reason": "reused"},  # not one-to-one
            {"gold_id": "G-S3", "generated_id": "S9", "reason": "unknown id"},
        ],
        "non_functional": [],
        "open_questions": [
            {"gold_id": "G-Q1", "generated_ids": ["Q1", "Q7"], "reason": "same gap"},
            {"gold_id": "G-Q2", "generated_ids": ["R1"], "reason": "reviewer asked"},
        ],
        "out_of_scope": [
            {"gold_id": "G-X1", "out_of_scope_id": "", "story_ids": ["S4"], "reason": "built"}
        ],
    }
    return ev.MatchOutput.model_validate(base | kw)


def test_matching_is_repaired_and_every_repair_is_reported():
    m = ev.to_matching(_out(), GOLD, GEN, _review())
    assert m.stories == {"S1": "S1", "S2": "", "S3": ""}
    assert m.non_functional == {"N1": ""}
    assert m.open_questions == {"Q1": ["Q1"], "Q2": ["R1"]}
    assert m.out_of_scope_as_story == {"X1": ["S4"]}
    assert any("already matched" in w for w in m.warnings)
    assert any("unknown generated id S9" in w for w in m.warnings)
    assert any("skipped gold non-functional N1" in w for w in m.warnings)


def test_measures():
    m = ev.to_matching(_out(), GOLD, GEN, _review())
    findings = [
        Finding(check=Check.UNKNOWN_NUMBER, item_id="S2-AC1", story_id="S2", message="5"),
        Finding(check=Check.TWO_GOALS, item_id="S3", story_id="S3", message="and"),
    ]
    r = ev.measure("x", GOLD, GEN, _review(), findings, m)
    assert (r.matched_stories, r.gold_stories, r.generated_stories) == (1, 3, 4)
    assert (r.covered_questions, r.gold_questions) == (2, 2)
    assert (r.out_of_scope_found, r.out_of_scope_as_story) == (0, 1)
    assert (r.invented_python, r.invented_reviewer) == (1, 1)
    assert (r.pass_reviewer, r.pass_python, r.pass_both) == (2, 2, 2)
    assert (r.reviewer_flags, r.reviewer_flags_python_too) == (2, 2)
    assert r.warnings


def test_match_sends_gold_ids_with_prefix_and_its_own_max_tokens():
    sentences = split_notes("- clerks do a thing")
    c, transport = client({"content": _out().model_dump()})
    ev.match(sentences, GOLD, GEN, _review(), c)
    body = transport.requests[0]
    assert body["max_completion_tokens"] == ev.MATCH_MAX_TOKENS
    user = body["messages"][1]["content"]
    assert '"G-S1"' in user and '"R1"' in user


def _override(**kw):
    base = dict(set="x", kind="story", gold_id="S2", matcher="", corrected="S2", reason="same need")
    return ev.Override(**(base | kw))


def test_overrides_correct_the_matching_and_are_counted():
    m = ev.to_matching(_out(), GOLD, GEN, _review())
    fixed, n = ev.apply_overrides("x", m, [_override(), _override(set="other")])
    assert n == 1 and fixed.stories["S2"] == "S2" and m.stories["S2"] == ""
    assert ev.decision_count(m) == 3 + 1 + 2 + 1 + 1


def test_stale_or_unknown_overrides_are_refused():
    m = ev.to_matching(_out(), GOLD, GEN, _review())
    import pytest

    with pytest.raises(ValueError, match="re-check"):
        ev.apply_overrides("x", m, [_override(matcher="S3")])
    with pytest.raises(ValueError, match="no such"):
        ev.apply_overrides("x", m, [_override(gold_id="S9")])
    with pytest.raises(ValueError, match="one-to-one"):
        ev.apply_overrides("x", m, [_override(corrected="S1")])


def test_recorded_evaluation_reproduces_the_report():
    """The results block in docs/evaluation.md is what the recordings and overrides give."""
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "scripts"))
    import evaluate

    text = evaluate.DOC.read_text(encoding="utf-8")
    block = text[text.index(evaluate.START) + len(evaluate.START) : text.index(evaluate.END)]
    assert block.strip() == evaluate.results_block().strip()


def test_held_out_recordings_are_real_and_have_no_secrets():
    import re
    from pathlib import Path

    from reqpilot import llm

    folder = Path(__file__).resolve().parents[1] / "evaluation" / "recorded"
    files = sorted(folder.glob("*/*.json"))
    assert len(files) == 3 * 3 + 3  # writer, reviewer, matching for 04-06; matching for 01-03
    for f in files:
        llm.load_recorded(f)
        assert not re.search(r"gsk_\w|Bearer\s+[\w.-]{20,}|org_[0-9a-z]{10}", f.read_text("utf-8"))
