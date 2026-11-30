"""Writer: numbered notes to stories, criteria and questions (docs/method.md, section 1).

One call. The model fills `WriterOutput`, a strict schema; `to_requirements()` turns it into
`Requirements`. Faults the method's checks are meant to catch (a missing source, a vague
word) are kept, not repaired, so that the reviewer and the Python checks can show them.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from reqpilot import llm
from reqpilot.config import Config
from reqpilot.models import (
    AcceptanceCriterion,
    NonFunctional,
    OpenQuestion,
    OutOfScope,
    Requirements,
    Story,
)
from reqpilot.notes import Sentence, numbered

SCHEMA_NAME = "reqpilot_writer"

SYSTEM_PROMPT = """\
You are a senior business analyst. You turn meeting notes into a product backlog.

The notes come as numbered sentences, "[n] text". Return JSON in the given schema with
user stories, acceptance criteria, open questions, non-functional items and out-of-scope items.

Rules:
1. Use only facts in the notes. Never decide what the notes leave open. This covers:
   boundaries at a threshold (whether a value exactly at a limit falls below or above it;
   never write "inclusive", "exclusive", "at least" or "at most" unless the notes do),
   numbers and durations (also when written as words, such as "ten days"), priority levels,
   message and error texts, formats, channels, retention periods and deadlines. Write an
   open question instead, and keep the criteria to what the notes decide.
2. The role is the person or group who uses the feature, named as the notes name them: an
   attendee's role, or a group the notes mention ("teachers" -> "class teacher",
   "customers" -> "customer"). The role is the person who uses the feature, not the person
   who asked for it: if a site manager wants tenants to book the laundry online, the
   role is "tenant"; if a manager wants reminders sent to the people who must act, the role
   is those people. A department or team name ("Facilities", "Finance") is not a role. Never
   use "user", and never a job title the notes do not mention.
3. One goal per story. If a sentence asks for two things, write two stories.
4. Story grammar. The story reads "As a <role>, I want <goal>, so that <benefit>." The goal
   is what follows "I want": "to book a meeting room from my phone", or a noun phrase such
   as "each booking confirmed by email". Never a bare verb ("book a room ..."). The benefit
   is a full clause with its own subject, as it follows "so that": "rooms are not
   double-booked", "the room is ready when I arrive". Never a verb phrase ("ensures ...",
   "provides ..."). Do not repeat "I want" or "so that" in the fields.
5. Every story, non-functional item and out-of-scope item cites the sentence numbers it comes
   from, in source_sentences. Cite only numbers that appear in the notes.
6. Each story has 1 to 4 acceptance criteria in Given/When/Then form, only as many as the
   notes support. Do not add behaviour the notes do not mention (confirmation messages,
   extra notifications, logging, dashboards). Each criterion must be testable: no vague
   words ("user-friendly", "etc.", "as appropriate", "fast", "promptly") and no measures
   that the notes do not give.
7. Non-functional items are quality requirements for the whole system (volume, speed,
   availability, security, retention) that a note sentence states. No sentence, no item:
   never add generic ones. A sentence that already became a story is not also a
   non-functional item. Put the number and unit in "measure"; if the notes give none, leave
   "measure" empty and add an open question asking for it. A quality target is never a story.
8. Out-of-scope items are what the notes say stays as it is today, or that the system will
   not do. A statement that a current process stays unchanged ("still", "as today",
   "remains manual") is an out-of-scope item and never a story, even when that process
   matters. An item is either a story or out of scope, never both. Something still
   undecided (a date, a format) is an open question, not out of scope.
9. A need the notes state is a story, also when it is uncertain whether building it is
   feasible (someone still has to confirm it is possible) or when details are open. Write the story
   with criteria for what the notes say, and add an open question about the uncertainty.
   Never turn a stated need into only a question. The one exception: when the notes say the
   content itself is not decided (a layout someone "will send", a term marked as not
   defined), write an open question instead of a story that guesses the content.
10. Before you finish, look for gaps systematically. Write an open question for each gap the
   notes do not answer:
   - boundaries and edge values: what happens exactly at each threshold or limit;
   - terms the notes use but do not define (a status, a category, a speed);
   - who owns a decision or a task, and who is told;
   - exceptions: an absent person, a failed or rejected step, missing data;
   - lifecycle: correction, withdrawal or cancellation after the fact;
   - versions of external standards or specifications, and dates not confirmed.
   Each open question names the gap precisely, says who could answer if the notes say so,
   and lists the related story ids. Do not repeat a question.

Ids: stories S1, S2, ...; criteria S1-AC1, S1-AC2, ...; open questions Q1, ...;
non-functional items N1, ...; out-of-scope items X1, .... Write in English.
"""


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WStory(_Out):
    id: str
    role: str = Field(description="Who uses the feature, as the notes name them")
    goal: str = Field(
        description="What follows 'I want': 'to <verb> ...' or a noun phrase, never a bare verb"
    )
    benefit: str = Field(
        description="What follows 'so that': a full clause with its own subject, "
        "e.g. 'rooms are not double-booked'; never a verb phrase like 'ensures ...'"
    )
    source_sentences: list[int]


class WCriterion(_Out):
    id: str
    story_id: str
    given: str = Field(description="Without the word 'Given'")
    when: str = Field(description="Without the word 'when'")
    then: str = Field(description="Without the word 'then'")


class WQuestion(_Out):
    id: str
    topic: str = Field(description="Two to four words")
    question: str
    related_story_ids: list[str]


class WNonFunctional(_Out):
    id: str
    category: str = Field(description="volume, latency, availability, security, retention, ...")
    statement: str
    measure: str = Field(description="Number and unit from the notes, or empty")
    source_sentences: list[int]


class WOutOfScope(_Out):
    id: str
    statement: str
    reason: str = Field(description="For example 'unchanged process' or 'later release'")
    source_sentences: list[int]


class WriterOutput(_Out):
    stories: list[WStory]
    criteria: list[WCriterion]
    open_questions: list[WQuestion]
    non_functional: list[WNonFunctional]
    out_of_scope: list[WOutOfScope]


def user_message(sentences: list[Sentence]) -> str:
    return "Meeting notes:\n\n" + numbered(sentences)


_REPEATED_LEAD = {
    "goal": re.compile(r"^\s*(?:as an? [^,]+,\s*)?i\s+(?:want|would like)\s+", re.I),
    "benefit": re.compile(r"^\s*so\s+that\s+", re.I),
}


def _story_fields(s: WStory) -> dict:
    """The model sometimes repeats the template words the story text adds ("I want",
    "so that"); strip them so the composed story reads once. Nothing else is changed."""
    data = s.model_dump()
    for name, lead in _REPEATED_LEAD.items():
        data[name] = lead.sub("", data[name]).rstrip(" .")
    return data


def to_requirements(out: WriterOutput) -> Requirements:
    """Raise `llm.OutputError` if ids clash or references do not resolve."""
    try:
        return Requirements(
            stories=[Story(**_story_fields(s)) for s in out.stories],
            criteria=[AcceptanceCriterion(**c.model_dump()) for c in out.criteria],
            open_questions=[
                OpenQuestion(**q.model_dump(), origin="writer") for q in out.open_questions
            ],
            non_functional=[NonFunctional(**n.model_dump()) for n in out.non_functional],
            out_of_scope=[OutOfScope(**o.model_dump()) for o in out.out_of_scope],
        )
    except ValidationError as e:
        raise llm.OutputError([err["msg"] for err in e.errors()[:5]]) from e


def write(
    sentences: list[Sentence], client: llm.GroqClient, cfg: Config | None = None
) -> Requirements:
    """One writer call. Call limits are the caller's job (see `workflow`)."""
    if not sentences:
        raise llm.OutputError(["the notes are empty"])
    out = llm.complete(
        client,
        name=SCHEMA_NAME,
        system=SYSTEM_PROMPT,
        user=user_message(sentences),
        schema=WriterOutput,
        cfg=cfg,
    )
    if not out.stories:
        raise llm.OutputError(["the model found no user stories in the notes"])
    return to_requirements(out)
