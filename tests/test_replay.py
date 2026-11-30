"""Replay tests on REAL recorded model output (examples/recorded). No live calls.

The recordings were made once with scripts/record_examples.py. These tests send them back
through the same code paths the live app uses (`ReplayTransport` in place of the network),
so a change to a schema or parser that real answers no longer fit fails here.
"""

import json
import re

import pytest

from reqpilot import export, llm, reviewer, testcases, workflow, writer
from reqpilot.config import get_config
from reqpilot.examples import (
    FAKE_DIR,
    KINDS,
    RECORDED_DIR,
    example_names,
    load_example,
    load_fake_set,
)
from reqpilot.models import StoryStatus
from reqpilot.notes import split_notes

NAMES = example_names()


def _recording(name, kind):
    return llm.load_recorded(RECORDED_DIR / name / f"{kind}.json")


def _replay(*recordings):
    transport = llm.ReplayTransport(*recordings)
    return llm.make_client(key="replay-key", transport=transport, max_retries=0), transport


def test_every_note_set_has_a_full_recording():
    assert (
        NAMES == example_names(FAKE_DIR) == ["01_maintenance", "02_procurement", "03_lab_results"]
    )
    for name in NAMES:
        for kind in KINDS:
            data = _recording(name, kind)
            assert data["model"] == get_config().llm.groq.model
            assert data["set"] == name and data["kind"] == kind


def test_recordings_and_fakes_are_never_mixed_up(tmp_path):
    with pytest.raises(ValueError, match="real model output"):
        llm.load_recorded(FAKE_DIR / "01_maintenance" / "writer.json")
    with pytest.raises(ValueError, match="fake"):
        llm.load_fake(RECORDED_DIR / "01_maintenance" / "writer.json")
    with pytest.raises(ValueError, match="recordings"):
        llm.ReplayTransport(load_fake_set("01_maintenance").responses["writer"])
    empty = json.loads((RECORDED_DIR / "01_maintenance" / "writer.json").read_text("utf-8"))
    empty["content"] = None
    (tmp_path / "w.json").write_text(json.dumps(empty), encoding="utf-8")
    with pytest.raises(ValueError):
        llm.load_recorded(tmp_path / "w.json")


def test_recordings_hold_no_secret():
    for path in RECORDED_DIR.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"gsk_\w|Bearer\s+[\w.-]{20,}|org_[0-9a-z]{10}", text, re.I), path


@pytest.mark.parametrize("name", NAMES)
def test_writer_replay(name):
    sentences = split_notes(load_example(name).notes)
    c, transport = _replay(_recording(name, "writer"))
    req = writer.write(sentences, c)
    assert transport.requests[0]["response_format"]["json_schema"]["strict"] is True
    assert req.stories and all(c.story_id in {s.id for s in req.stories} for c in req.criteria)
    numbers = {s.number for s in sentences}
    for item in [*req.stories, *req.non_functional, *req.out_of_scope]:
        assert set(item.source_sentences) <= numbers, item.id  # cites only real sentences


@pytest.mark.parametrize("name", NAMES)
def test_reviewer_replay_covers_every_story(name):
    sentences = split_notes(load_example(name).notes)
    c, _ = _replay(_recording(name, "writer"), _recording(name, "reviewer"))
    req = writer.write(sentences, c)
    review = reviewer.review(sentences, req, c)
    assert set(review.results) == {s.id for s in req.stories}
    assert review.warnings == []


@pytest.mark.parametrize("name", NAMES)
def test_test_case_replay_has_titles_and_covers_every_criterion(name):
    sentences = split_notes(load_example(name).notes)
    c, transport = _replay(_recording(name, "writer"), _recording(name, "test_cases"))
    req = writer.write(sentences, c)
    for s in req.stories:
        s.status = StoryStatus.ACCEPTED
    generated = testcases.generate(req, c)
    assert generated.warnings == []
    assert all(t.title.strip() for t in generated.test_cases)  # strict_schema once dropped it
    assert {t.criterion_id for t in generated.test_cases} == {c.id for c in req.criteria}
    sent_schema = transport.requests[1]["response_format"]["json_schema"]["schema"]
    assert "title" in sent_schema["$defs"]["TCase"]["required"]


@pytest.fixture
def no_network(monkeypatch, tmp_path):
    def refuse():
        raise AssertionError("a bundled example must not create an API client")

    monkeypatch.setattr(workflow, "make_client", refuse)
    return llm.CallLimiter(get_config(), counter_file=tmp_path / "calls.json")


@pytest.mark.parametrize("name", NAMES)
def test_bundled_example_runs_end_to_end_without_a_key(no_network, name):
    example = load_example(name)
    assert not example.fake and example.label.startswith("Recorded model output (")
    ws = workflow.start(example.notes, example)
    session = llm.LlmSession()
    workflow.write_and_review(ws, no_network, session)
    for item in [*ws.req.stories, *ws.req.non_functional, *ws.req.out_of_scope]:
        workflow.set_status(ws, item.id, StoryStatus.ACCEPTED)
    workflow.make_test_cases(ws, no_network, session)
    assert session.calls == 0 and no_network.used_today() == 0
    assert ws.is_example and not ws.is_fake
    assert ws.matrix().stories_without_test_cases == []
    csv_text = export.workspace_jira_csv(ws)
    assert "demo" not in csv_text.lower()
    assert "not real model output" not in export.workspace_markdown(ws)


@pytest.mark.parametrize("name", NAMES)
def test_recordings_keep_what_prompt_tuning_achieved(name):
    """State of the recordings made with the frozen prompts (2026-11-30, docs/plan.md
    decision 12). If a re-recording changes it, update this test and the plan together."""
    ws = workflow.start(load_example(name).notes, load_example(name))
    workflow.write_and_review(ws)
    checks = {f.check.value for f in ws.findings()}
    assert not checks & {"unknown_number", "unsupported_boundary", "no_source"}
    assert all(n.source_sentences for n in ws.req.non_functional)


def test_known_real_faults_in_the_recordings():
    """Faults the final output still has; the evaluation will count them."""
    review = _review("02_procurement")
    assert not review.results["S4"].passed  # "a few days": the reviewer flags it
    lab = _review("03_lab_results")
    assert "S3" in lab.results  # critical results by phone written as a story, not out of scope


def _review(name):
    ws = workflow.start(load_example(name).notes, load_example(name))
    workflow.write_and_review(ws)
    return ws.review


def test_recall_target_of_the_final_round():
    """A need whose feasibility is open stays a story and gets a question (set 02, ERP)."""
    ws = workflow.start(load_example("02_procurement").notes, load_example("02_procurement"))
    workflow.write_and_review(ws)
    erp = [s for s in ws.req.stories if 16 in s.source_sentences]
    assert erp and any("feasib" in q.question.lower() for q in ws.req.open_questions)
