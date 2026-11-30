"""Writer tests on FAKE responses (examples/demo, tests/data/fake). No live calls."""

import pytest

from reqpilot import llm, writer
from reqpilot.checks import Check, run_checks
from reqpilot.examples import FAKE_DIR, example_names, load_fake_set
from reqpilot.notes import split_notes
from tests.fakes import client, demo, fake


@pytest.mark.parametrize("name", example_names(FAKE_DIR))
def test_demo_writer_answers_parse(name):
    sentences = split_notes(load_fake_set(name).notes)
    c, transport = client(demo(name, "writer"))
    req = writer.write(sentences, c)
    assert req.stories and req.criteria
    assert all(s.status == "draft" for s in req.stories)
    assert all(q.origin == "writer" for q in req.open_questions)
    sent = transport.requests[0]
    assert sent["response_format"]["json_schema"]["name"] == writer.SCHEMA_NAME
    assert "[1] Workshop:" in sent["messages"][1]["content"]
    assert "Use only facts in the notes" in sent["messages"][0]["content"]


def test_writer_keeps_faults_for_the_checks():
    """The demo writer answer for set 01 has deliberate faults; nothing is repaired."""
    name = "01_maintenance"
    sentences = split_notes(load_fake_set(name).notes)
    c, _ = client(demo(name, "writer"))
    req = writer.write(sentences, c)
    found = {(f.check, f.item_id) for f in run_checks(req, sentences)}
    assert (Check.UNMEASURED_PERFORMANCE, "S4-AC1") in found
    assert (Check.TWO_GOALS, "S5") in found
    assert (Check.UNKNOWN_NUMBER, "S7") in found
    assert (Check.UNMEASURED_NON_FUNCTIONAL, "N1") in found
    assert req.stories[5].role == "user"  # caught by the reviewer, not by Python


def test_empty_notes_make_no_call():
    c, transport = client()
    with pytest.raises(llm.OutputError, match="empty"):
        writer.write([], c)
    assert transport.requests == []


def test_broken_reference_is_output_error():
    c, _ = client(fake("bad_reference"))
    with pytest.raises(llm.OutputError, match="unknown story"):
        writer.write(split_notes("- a"), c)


def test_no_stories_is_output_error():
    c, _ = client(fake("no_stories"))
    with pytest.raises(llm.OutputError, match="no user stories"):
        writer.write(split_notes("- a"), c)


def test_writer_schema_is_strict():
    schema = llm.strict_schema(writer.WriterOutput)
    story = schema["$defs"]["WStory"]
    assert story["additionalProperties"] is False
    assert set(story["required"]) == {"id", "role", "goal", "benefit", "source_sentences"}


@pytest.mark.parametrize(
    ("goal", "benefit", "text"),
    [
        (
            "I want to book a room",
            "so that rooms are free",
            "I want to book a room, so that rooms are free.",
        ),
        (
            "As a teacher, I want to book a room.",
            "So that rooms are free.",
            "I want to book a room, so that rooms are free.",
        ),
        (
            "each booking confirmed",
            "rooms are free",
            "I want each booking confirmed, so that rooms are free.",
        ),
    ],
)
def test_repeated_template_words_are_stripped(goal, benefit, text):
    out = writer.WriterOutput(
        stories=[
            writer.WStory(id="S1", role="teacher", goal=goal, benefit=benefit, source_sentences=[1])
        ],
        criteria=[],
        open_questions=[],
        non_functional=[],
        out_of_scope=[],
    )
    assert writer.to_requirements(out).stories[0].text.endswith(text)


def test_prompt_examples_do_not_come_from_the_note_sets():
    """Sets 01-03 tune the prompt and 04-06 are held out, so no phrase or name from any note
    or gold file may appear in it (the examples must be neutral)."""
    import re

    from reqpilot.config import REPO_ROOT

    def words(text):
        return re.findall(r"[a-z0-9']+", text.lower())

    from reqpilot import reviewer

    prompt = " ".join(words(writer.SYSTEM_PROMPT + " " + reviewer.SYSTEM_PROMPT))
    for path in sorted((REPO_ROOT / "data").rglob("*.txt")):
        text = path.read_text(encoding="utf-8")
        w = words(text)
        phrases = {" ".join(w[i : i + 3]) for i in range(len(w) - 2)}
        names = {n.lower() for n in re.findall(r"[A-Z][a-zA-Z]+[A-Z]*", text) if len(n) > 3}
        template = {"i want to", "out of scope", "so that the"}  # story template words
        # Generic phrases that were in the prompts before the held-out sets 04-06 arrived.
        template |= {"appear in the", "in the existing"}
        stop = set(
            [
                "a",
                "an",
                "and",
                "are",
                "as",
                "at",
                "be",
                "by",
                "for",
                "from",
                "i",
                "if",
                "in",
                "is",
                "it",
                "no",
                "not",
                "of",
                "on",
                "or",
                "the",
                "this",
                "to",
                "what",
                "when",
                "where",
                "which",
                "who",
                "why",
                "with",
            ]
        )
        phrases = {p for p in phrases - template if not set(p.split()) <= stop}
        leaked = sorted(p for p in phrases if f" {p} " in f" {prompt} ")
        leaked += sorted(n for n in names if re.search(rf"{n}", prompt))
        assert not leaked, (path.name, leaked)
