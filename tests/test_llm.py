import json
from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, ConfigDict, Field

from reqpilot import llm
from reqpilot.config import get_config
from tests.fakes import all_fake_files, client, fake


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, description="a name")
    tags: list[str]


# --- fake data is marked ---------------------------------------------------------------


def test_every_fake_file_is_marked_fake():
    files = all_fake_files()
    assert len(files) >= 9 + 7
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["fake"] is True, path
        assert data["label"] == llm.FAKE_LABEL, path


def test_load_fake_refuses_unmarked_file(tmp_path):
    path = tmp_path / "x.json"
    path.write_text(json.dumps({"content": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="not marked as fake"):
        llm.load_fake(path)


# --- schema and request ----------------------------------------------------------------


def test_strict_schema_requires_all_and_forbids_extra():
    schema = llm.strict_schema(Answer)
    assert schema["required"] == ["name", "tags"]
    assert schema["additionalProperties"] is False
    assert "minLength" not in json.dumps(schema)
    assert schema["properties"]["name"]["description"] == "a name"


def test_request_uses_configured_model_and_strict_mode():
    c, transport = client({"content": {"name": "x", "tags": []}})
    llm.complete(c, name="t", system="sys", user="hello", schema=Answer)
    body = transport.requests[0]
    assert body["model"] == get_config().llm.groq.model
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hello"},
    ]
    assert body["temperature"] == 0


def test_answer_is_parsed():
    c, _ = client({"content": {"name": "x", "tags": ["a"]}})
    assert llm.complete(c, name="t", system="s", user="u", schema=Answer) == Answer(
        name="x", tags=["a"]
    )


# --- errors ----------------------------------------------------------------------------


def test_wrong_shape_is_output_error():
    c, _ = client({"content": {"name": "", "tags": []}})
    with pytest.raises(llm.OutputError, match="name"):
        llm.complete(c, name="t", system="s", user="u", schema=Answer)


def test_cut_off_answer_is_output_error():
    c, _ = client(fake("cut_off"))
    with pytest.raises(llm.OutputError, match="cut off"):
        llm.complete(c, name="t", system="s", user="u", schema=Answer)


def test_schema_failure_is_output_error():
    c, _ = client(fake("schema_failed"))
    with pytest.raises(llm.OutputError):
        llm.complete(c, name="t", system="s", user="u", schema=Answer)


def test_rate_limit_reports_wait():
    c, _ = client(fake("rate_limited"))
    with pytest.raises(llm.RateLimited) as e:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    assert e.value.wait_s == 42 and not e.value.daily
    assert "42 s" in str(e.value)


def test_daily_quota_is_flagged():
    c, _ = client(fake("daily_quota"))
    with pytest.raises(llm.RateLimited) as e:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    assert e.value.daily and "2 h" in str(e.value)


def test_wrong_key_is_unavailable():
    c, _ = client(fake("auth_error"))
    with pytest.raises(llm.LlmUnavailable, match="rejected"):
        llm.complete(c, name="t", system="s", user="u", schema=Answer)


def test_server_error_is_retried():
    transport = llm.FakeTransport(
        {"http": {"status": 503, "body": {}}}, {"content": {"name": "x", "tags": []}}
    )
    c = llm.make_client(key="k", transport=transport, max_retries=1)
    assert llm.complete(c, name="t", system="s", user="u", schema=Answer).name == "x"
    assert len(transport.requests) == 2


def test_missing_key_is_unavailable(monkeypatch):
    monkeypatch.setattr(llm, "api_key", lambda: None)
    with pytest.raises(llm.LlmUnavailable, match="No API key"):
        llm.make_client()


# --- call limits -----------------------------------------------------------------------


def _limiter(tmp_path, day="2026-11-25"):
    now = datetime.fromisoformat(f"{day}T12:00:00").replace(tzinfo=UTC)
    return llm.CallLimiter(get_config(), counter_file=tmp_path / "calls.json", now=lambda: now)


def test_session_limit(tmp_path):
    limiter, session = _limiter(tmp_path), llm.LlmSession()
    limiter.reserve(session, calls=19)
    limiter.reserve(session)
    assert limiter.left(session) == (0, 80)
    with pytest.raises(llm.LimitReached, match="session"):
        limiter.reserve(session)


def test_daily_limit_counts_across_sessions_and_resets_next_day(tmp_path):
    limiter = _limiter(tmp_path)
    for _ in range(5):
        limiter.reserve(llm.LlmSession(), calls=20)
    with pytest.raises(llm.LimitReached, match="daily"):
        limiter.reserve(llm.LlmSession())
    assert _limiter(tmp_path, day="2026-11-26").used_today() == 0


def test_reservation_that_does_not_fit_counts_nothing(tmp_path):
    limiter, session = _limiter(tmp_path), llm.LlmSession()
    limiter.reserve(session, calls=19)
    with pytest.raises(llm.LimitReached):
        limiter.reserve(session, calls=2)
    assert session.calls == 19 and limiter.used_today() == 19


# --- error detail (diagnosis) ------------------------------------------------------------


def test_schema_failure_keeps_api_message_and_failed_generation():
    c, _ = client(fake("schema_failed"))
    with pytest.raises(llm.OutputError) as info:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    d = info.value.detail
    assert d["status"] == 400 and d["code"] == "json_validate_failed"
    assert "does not match" in d["message"]
    assert d["failed_generation"].startswith('{"name"')


def test_cut_off_detail_keeps_partial_output():
    c, _ = client(fake("cut_off"))
    with pytest.raises(llm.OutputError) as info:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    assert info.value.detail["code"] == "length"
    assert info.value.detail["failed_generation"]


def test_rate_limit_keeps_detail():
    c, _ = client(fake("rate_limited"))
    with pytest.raises(llm.RateLimited) as info:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    assert info.value.detail["status"] == 429


def test_save_error_detail_writes_file_without_the_key(tmp_path):
    e = llm.OutputError(["bad"])
    e.detail = {"status": 400, "message": "echo sk-secret-123", "failed_generation": "{"}
    path = llm.save_error_detail(e, "writer", out_dir=tmp_path, key="sk-secret-123")
    text = path.read_text(encoding="utf-8")
    assert "sk-secret-123" not in text and "[redacted]" in text
    assert json.loads(text)["failed_generation"] == "{"


def test_save_error_detail_skips_errors_without_detail(tmp_path):
    assert llm.save_error_detail(llm.LimitReached("x"), out_dir=tmp_path) is None
    assert not list(tmp_path.iterdir())


def test_strict_schema_keeps_fields_named_like_keywords():
    class Named(BaseModel):
        title: str
        format: str = Field(description="d", max_length=3)

    schema = llm.strict_schema(Named)
    assert set(schema["properties"]) == {"title", "format"}
    assert schema["required"] == ["title", "format"]
    assert "title" not in schema and "maxLength" not in schema["properties"]["format"]


def test_every_stage_schema_keeps_all_model_fields():
    from reqpilot import reviewer, testcases, writer

    def fields(model):
        out = {model.__name__: set(model.model_fields)}
        for f in model.model_fields.values():
            for arg in getattr(f.annotation, "__args__", ()) or (f.annotation,):
                if isinstance(arg, type) and issubclass(arg, BaseModel):
                    out |= fields(arg)
        return out

    for model in (writer.WriterOutput, reviewer.ReviewOutput, testcases.TestCaseOutput):
        schema = llm.strict_schema(model)
        defs = schema.get("$defs", {}) | {model.__name__: schema}
        for name, expected in fields(model).items():
            assert set(defs[name]["properties"]) == expected, name


def test_strict_mode_cut_off_is_reported_as_cut_off():
    c, _ = client(fake("cut_off_strict"))
    with pytest.raises(llm.OutputError, match="cut off") as info:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    assert info.value.detail["failed_generation"] == '{"stories": ['


def test_request_too_large_for_tpm_names_max_tokens():
    c, _ = client(fake("request_too_large"))
    with pytest.raises(llm.LlmUnavailable, match="max_tokens") as info:
        llm.complete(c, name="t", system="s", user="u", schema=Answer)
    assert info.value.detail["status"] == 413


def test_max_tokens_leaves_room_for_a_prompt_within_free_tier_tpm():
    assert get_config().llm.groq.max_tokens <= 8000 - 1500


def test_reviewer_has_its_own_lower_max_tokens():
    from reqpilot import reviewer
    from reqpilot.examples import load_fake_set
    from reqpilot.notes import split_notes
    from tests.fakes import demo

    cfg = get_config().llm.groq
    assert cfg.reviewer_max_tokens < cfg.max_tokens
    c, transport = client(demo("01_maintenance", "reviewer"))
    sentences = split_notes(load_fake_set("01_maintenance").notes)
    from reqpilot import writer

    wc, _ = client(demo("01_maintenance", "writer"))
    req = writer.write(sentences, wc)
    reviewer.review(sentences, req, c)
    assert transport.requests[0]["max_completion_tokens"] == cfg.reviewer_max_tokens
