"""Smoke tests of the Streamlit app with AppTest. No live calls: the bundled examples replay
recorded model output, and the own-notes path gets a FakeTransport client with FAKE data."""

import pytest
from streamlit.testing.v1 import AppTest

from reqpilot import llm, workflow
from reqpilot.config import REPO_ROOT, get_config
from reqpilot.examples import FAKE_SET_LABEL
from tests.fakes import client, demo

APP = str(REPO_ROOT / "app" / "streamlit_app.py")


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(
        workflow,
        "make_limiter",
        lambda: llm.CallLimiter(get_config(), counter_file=tmp_path / "calls.json"),
    )

    def refuse():
        raise AssertionError("no client expected")

    monkeypatch.setattr(workflow, "make_client", refuse)


def _button(at, prefix):
    return next(b for b in at.button if b.label.startswith(prefix))


def _texts(elements):
    return " ".join(e.value for e in elements)


RECORDED = "Recorded model output (openai/gpt-oss-120b, 2026-11-30)"


def test_example_walkthrough():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert all(o.endswith("(example)") for o in at.sidebar.radio[0].options[:-1])
    assert RECORDED in _texts(at.info)
    assert "demo" not in (_texts(at.warning) + _texts(at.info)).lower()
    _button(at, "Load recorded stories").click().run()
    assert not at.exception
    assert "S7" in " ".join(e.label for e in at.expander)
    _button(at, "Accept all stories").click().run()
    _button(at, "Load recorded test cases").click().run()
    assert not at.exception
    assert any("Traceability" in h.value for h in at.header)
    downloads = [d.proto.label for d in at.get("download_button")]
    assert downloads == ["Download Jira CSV", "Download Markdown"]
    assert "calls left: **20** this session" in _texts(at.sidebar.caption)


def test_page_width_is_limited():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert any("max-width:1300px" in h.proto.body for h in at.get("html"))


@pytest.mark.parametrize("index", [1, 2])
def test_other_examples_load(index):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value(at.sidebar.radio[0].options[index]).run()
    _button(at, "Load recorded stories").click().run()
    assert not at.exception
    assert RECORDED in _texts(at.info)


def test_own_notes_use_the_client(monkeypatch):
    name = "02_procurement"
    c, transport = client(demo(name, "writer"), demo(name, "reviewer"))
    monkeypatch.setattr(workflow, "make_client", lambda: c)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("My own notes").run()
    notes = (REPO_ROOT / "data" / "notes" / f"{name}.txt").read_text(encoding="utf-8")
    at.text_area[0].input(notes).run()
    _button(at, "Write and review stories").click().run()
    assert not at.exception
    assert len(transport.requests) == 2
    assert FAKE_SET_LABEL not in _texts(at.warning)
    assert RECORDED not in _texts(at.info)
    assert "calls left: **18** this session" in _texts(at.sidebar.caption)


def _open(at, title):
    options = at.sidebar.radio[0].options
    at.sidebar.radio[0].set_value(next(o for o in options if o.startswith(title))).run()
    _button(at, "Load recorded stories").click().run()
    return at


def _lab_results(at):
    return _open(at, "Lab results")


def test_accepting_flagged_stories_shows_a_warning():
    at = _open(AppTest.from_file(APP, default_timeout=60).run(), "Purchase request")
    assert "accepted with" not in _texts(at.warning)
    _button(at, "Accept all stories").click().run()
    assert not at.exception
    warnings = _texts(at.warning)
    assert "S4 was accepted with" in warnings  # the reviewer flags "a few days"
    assert "days" in warnings
    assert "needs-review" in warnings
    assert "S5 was accepted" not in warnings  # no flags


def test_export_offers_criteria_in_description():
    at = _lab_results(AppTest.from_file(APP, default_timeout=60).run())
    _button(at, "Accept all stories").click().run()
    label = "Put acceptance criteria in the description (no Jira custom field needed)"
    labels = [c.label for c in at.checkbox]
    assert label in labels
    at.checkbox[labels.index(label)].check().run()
    assert not at.exception


def test_failed_call_shows_and_saves_the_api_detail(monkeypatch, tmp_path):
    from tests.fakes import fake

    c, _ = client(fake("schema_failed"))
    monkeypatch.setattr(workflow, "make_client", lambda: c)
    monkeypatch.setattr(llm, "ERROR_DIR", tmp_path / "errors")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("My own notes").run()
    at.text_area[0].input("- nurses report broken equipment").run()
    _button(at, "Write and review stories").click().run()
    assert not at.exception
    assert "could not be used" in _texts(at.error)
    assert "Details from the API (for diagnosis)" in [e.label for e in at.expander]
    assert '{"name": "x"' in " ".join(c.value for c in at.code)
    saved = list((tmp_path / "errors").glob("*.json"))
    assert len(saved) == 1 and "json_validate_failed" in saved[0].read_text(encoding="utf-8")


def test_differing_verdicts_metric_says_what_it_counts():
    at = AppTest.from_file(APP, default_timeout=60).run()
    _button(at, "Load recorded stories").click().run()
    metric = next(m for m in at.metric if "differ" in m.label)
    assert metric.label == "Rule verdicts that differ (reviewer vs Python)"
    assert "story–rule pairs" in metric.help and "Agreement column" in metric.help
    assert not any("disagree" in m.label for m in at.metric)
