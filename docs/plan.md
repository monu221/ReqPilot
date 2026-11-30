# ReqPilot – Plan

Scope: [product-brief.md](product-brief.md). Method: [method.md](method.md). Data: [../data/README.md](../data/README.md).

## Working rules

- **Live LLM calls only with the owner's go-ahead.** The first go-ahead came on 2026-11-30 (schema check, recordings, M8). Each further batch of live calls needs its own go-ahead and budget.
- CI never makes live calls. Tests replay recorded responses (the JunctionLab pattern, here `examples/recorded/*/*.json` plus `scripts/record_examples.py`, which is run by hand).
- At the end of every milestone: commit, push, check that CI passes on Ubuntu and Windows, then stop.
- The API key lives only in `.env` (git-ignored). It is never printed, logged or written into a recording.
- JunctionLab (`../JunctionLab`) is read-only. Patterns are reused by copying them into this repo, never by editing that project.

## Settings (config.yaml)

| Setting | Value | Source |
| --- | --- | --- |
| `llm.provider` | `groq` | brief |
| `llm.groq.model` | `openai/gpt-oss-120b` (structured outputs) | same as JunctionLab |
| `llm.groq.max_tokens` | 6500 (includes reasoning) | live check, 2026-11-30 (decision 9) |
| `llm.groq.reviewer_max_tokens` | 4500 | owner, 2026-11-30 (decision 12) |
| `llm.calls_per_session` | 20 | owner, 2026-11-25 |
| `llm.calls_per_day` | 100 (UTC date, counter in `var/llm_calls.json`) | owner, 2026-11-25 |
| `checks.vague_words` | list from method §3 (`user-friendly`, `etc.`, `as appropriate`, …) | method §3 |
| `checks.performance_words` | `fast`, `quickly`, `large`, … | method §3 |

A full run on one note set takes 2 calls: the writer and the reviewer. Test-case generation adds 1 more. The session limit therefore covers about 6 complete runs.

## Data model (Pydantic)

These follow the writer schema in method §1, which also covers non-functional and out-of-scope items (added 2026-11-25).

| Object | Fields |
| --- | --- |
| `Sentence` | number, text (the notes split into numbered sentences, with bullets and sub-bullets as separate sentences) |
| `Story` | id, role, goal, benefit, source sentence numbers, status (`draft` / `accepted` / `rejected`) |
| `AcceptanceCriterion` | id, story id, given, when, then |
| `OpenQuestion` | id, topic, question, related story ids, origin (`writer` / `reviewer`) |
| `NonFunctional` | id, category (volume, latency, availability, security, retention, …), statement, measure (empty if the notes give none), source sentence numbers |
| `OutOfScope` | id, statement, reason (for example "unchanged process"), source sentence numbers |
| `ReviewResult` | story id, one pass/fail per rule, a one-line reason per failure |
| `TestCase` | id, criterion id, title, preconditions, steps, expected result |

**Rules for the new objects.** A non-functional item with no measure, such as "near real time", must also produce an open question. The Python check flags it as untestable, just as it flags criteria. Out-of-scope items need a source sentence.

## Milestones

| # | Milestone | Content | Done when |
| --- | --- | --- | --- |
| M0 | Repo skeleton | `pyproject.toml` (Python 3.12), `reqpilot/` package, `config.yaml`, `.env.example`, `.gitattributes` (`eol=lf`), pytest, ruff, GitHub Actions on Ubuntu and Windows | CI is green on both systems |
| M1 | Notes and data model | Sentence splitter, Pydantic models above, a parser for the gold-file format (stories, ACs, non-functional, out-of-scope, open questions; `none stated` reads as an empty list) | Every `data/gold/*.txt` parses and has all sections. The splitter numbers every line of every note set. |
| M2 | Python checks (method §3) | Vague words, performance words without a number and unit, "and" joining two verbs in a goal, numbers missing from the notes, stories with no source sentence, unmeasured non-functional items | Unit tests cover a pass and a fail case for each check. A test checks that every gold story passes the checks, because gold is the reference answer and must meet the rules. Known gaps such as gold 03's "near real time" are expected flags on non-functional items, not on stories. |
| M3 | Writer (method §1) | Groq client with structured output (`additionalProperties: false`), call limits, error types (`LimitReached`, `LlmUnavailable`, `RateLimited`), prompt with the method §1 rules. The output includes non-functional and out-of-scope items. | Tests pass on fake responses. Real recordings are made only after the go-ahead. |
| M4 | Reviewer (method §2) | A **separate** call with its own prompt. It receives the notes and the writer's output (never the writer's reasoning) and checks the six rules for each story, plus the non-functional items for measurability. It returns pass/fail and reasons for each rule and any extra open questions. Results are shown next to the Python checks, and disagreements between the two are highlighted. | Tests pass on fake responses, including a case where the reviewer fails a story that the Python checks pass |
| M5 | Test cases and traceability (method §4) | Test cases only for accepted criteria. The matrix runs sentence → story → criterion → test case. It shows accepted stories with no test case and note sentences that nothing uses. Non-functional and out-of-scope items also appear as rows with their source sentences. | Unit tests on hand-built data |
| M6 | Streamlit app | Paste or upload notes → numbered sentences → stories with criteria, the reviewer verdict and the Python checks → edit, accept or reject each story → test cases → matrix. Calls left in the session and day are shown. | Manual check plus an app smoke test |
| M7 | Export | **CSV** (Jira import columns: Summary, Description, Acceptance Criteria, Issue Type, Labels) and **Markdown**. XLSX is optional, via openpyxl, if time allows. Only accepted items are exported. | Golden-file tests for each format |
| M8 | Bundled examples | The three note sets ship with stored writer, reviewer and test-case output and run with no API key | The examples run in CI without a key. **Done 2026-11-30** with real recordings. |
| M9 | Evaluation (method §5) | Runs on all the note sets available at that point (target 6). Per set it records recall against gold stories (an AI match pass, with N matches checked by hand and that N stated), invented facts, quality pass rate and reviewer value. Recall is also given for non-functional items and open questions. Out-of-scope items are checked so that none is written up as a story. The report is `docs/evaluation.md`. | The report states the sample size, that the developer wrote the notes, and that the notes and gold files were drafted with AI help and reviewed and edited by the owner |

| M10 | GitHub Issues export | Each accepted story becomes one issue: title from the goal, body with the story, criteria, test cases and source sentences, plus labels. Runs through `gh` or the REST API with a token from `.env`. A dry-run mode writes the payloads to a file. | Tests check the dry-run payloads. No live GitHub calls run in CI. |

M3, M4 and M9 need live calls for recordings and evaluation, so those steps wait for the owner's go-ahead. M0–M2, M5–M7 and the dry-run part of M10 need no calls at all.

## Data for building and evaluation

Three note sets (01–03) are enough to build with. The owner will add more before the final evaluation, with a target of **6**. The brief and method §5 say 6 as well (changed from 8–10 on 2026-11-25). The evaluation report states the actual sample size.

## Evaluation details

- **Matching.** One AI pass per set matches generated stories to gold stories one-to-one. The owner checks by hand at least one set in full plus a sample from the others, and the report gives the numbers.
- **Invented facts.** These are counted from the Python number check plus the reviewer's "no invented facts" rule, and spot-checked by hand.
- **Reviewer value.** This counts the reviewer flags that point to a real fault in the writer's output (confirmed by hand), and separately the flags that the Python checks also caught.
- **Cost.** About 4 calls per set (3 calls plus 1 matching call), so roughly 24 calls for 6 sets. That fits within one day's limit of 100.

## Decisions

Recorded 2026-11-25.

1. Set 01 notes were refilled by the owner.
2. Gold is the reference answer and must meet the rules. Gold 01, story 6, now reads "As a hospital staff member" (it used to say "As a user").
3. Every gold file has all sections. Gold 01 and 02 say `NON-FUNCTIONAL: none stated` and `OUT OF SCOPE: none stated`.
4. method.md §1 now includes non-functional and out-of-scope items.
5. GitHub Issues export stays in v1 as the last milestone (M10).
6. Three note sets are enough to build with. The target is 6 before the final evaluation.
7. Build ahead (2026-11-25). M3–M7 were built against hand-written **fake** responses, with no live calls. The fakes live in `examples/demo/` (one set per note set) and `tests/data/fake/` (error cases). Each file is marked `"fake": true` with a FAKE label, and the loader refuses files without the marker. Until real recordings replace them, the app shows the demo sets as "Demo data, not real model output", and exports from them are marked the same way.
8. XLSX export (optional in M7) is not built. CSV and Markdown are.
9. Live check, 2026-11-30 (13 calls in total).
   - `max_tokens: 4000` cut off the set 01 writer: it needs about 5,000 tokens, of which about 3,000 are reasoning. Groq's strict mode reports this as a 400 `json_validate_failed` ("max completion tokens reached"); the app now says "cut off" for it.
   - `8000` is too much: Groq counts the prompt plus `max_tokens` against the free tier's 8,000 tokens per minute, and refused the set 02 reviewer with a 413 before generating anything. `6500` fits both ways (largest answer seen: 5,409 tokens, set 03 writer). The record script now waits 60 s between calls.
   - Groq accepts the `$defs` references in strict mode. A bug in `strict_schema` stripped any *field* named `title` (it took the field for the JSON Schema keyword), so the test-case schema had no title and Groq enforced that. Fixed, with a test over every stage schema.
   - Failed calls keep Groq's message and the model's rejected output (`failed_generation`) on the exception. The app shows them and saves them to `var/llm_errors/`; so does the record script.
10. M8: the app's bundled examples replay the recordings in `examples/recorded/` and are labelled "Recorded model output (model, date)", not demo. The fakes in `examples/demo/` stay for tests only; anything built from them is still marked as demo data. `tests/test_replay.py` passes the recordings through the live code paths.
11. Prompt tuning, round 1 (2026-11-30). Tuned on sets 01-03 only; sets 04-06 are a held-out test set for the final evaluation and are never used for tuning. Prompt examples are neutral (a test checks that no phrase or name from any note or gold file appears in the prompts).
   - Writer: story grammar rules and schema hints (goal after "I want", benefit a full clause after "so that"); never decide what the notes leave open (boundaries, numbers, priorities, message texts, retention); roles only as the notes name them; 1 to 4 criteria, only as the notes support; non-functional items only with a source sentence; nothing both a story and out of scope; a systematic gap checklist for open questions.
   - Reviewer: role checked against the notes, decided boundaries under "no invented facts", a new rule `consistent_with_scope`, and `has_source` per non-functional item (it now also sees the cited sentences).
   - Python checks: numbers written as words, and boundary words (`checks.boundary_words`) the notes do not use. On the earlier recordings these catch "five" (set 01) and "inclusive" (set 02), which nothing caught before.
   - Round 2 tried a coverage rule ("every sentence is used"), "every need becomes a story" and first-person goals. It made things worse: header lines became out-of-scope items, set 01 open questions fell from 9 to 2, and set 02 wrote "inclusive" again. The set 02 reviewer also hit the 8,000 tokens-per-minute limit (413), so the round stopped after 5 of 9 calls. The round-1 prompts and recordings are kept; round 2 is not shipped.
   - Calls: 14 of the 18 allowed (9 + 5); 27 on 2026-11-30 in total.
   - Still open: set 02 lost the ERP-export and audit-trail stories (rule 9 probably over-applies); set 03 writes "critical results by phone" as a story instead of out of scope; the reviewer fails "requester" and "approver" as roles although the notes use them; the reviewer stage is close to the per-minute token limit (a lower `max_tokens` for the reviewer, which used at most about 3,700, would leave room).
12. Prompt tuning, final round, and **prompts frozen** (2026-11-30). One more round on sets 01-03 (9 calls; 36 on 2026-11-30 in total). Changes: a need whose feasibility is uncertain stays a story and gets an open question; a statement that a current process stays unchanged is out of scope, never a story; the role is who uses the feature, not who asked for it; the reviewer accepts a role word the notes use and checks stories against "unchanged process" sentences even without out-of-scope items; the reviewer has its own `reviewer_max_tokens: 4500`. The rules on invented facts are unchanged from round 1.
   - Kept, because it is not worse than round 1 on invented facts and is better on recall: all 19 gold stories found (round 1: 17), the set 02 ERP-export and audit-trail stories are back, and the ERP question asks about feasibility.
   - Not reached: set 03 still writes "critical results by phone" as a story instead of out of scope, and the reviewer does not catch it. Some roles are still wrong ("IT", "auditor", "a management"). The set 02 reviewer used 4,490 of its 4,500 tokens: it finished, but a longer review would be cut off. The limit needs a decision before M9 (the per-minute limit leaves room for about 5,000).
   - **The writer, reviewer and test-case prompts are frozen** from this commit. They must not change before the M9 evaluation. Sets 04-06 are the held-out test set and were never used for tuning or recording. `scripts/record_examples.py` records only sets 01-03 unless a set is named.
13. **M9 evaluation** (2026-11-30), report in `docs/evaluation.md`. Sets 04-06 were added as the held-out test set after the prompts were frozen and were run once with the frozen prompts (`tests/test_frozen.py` guards the prompt and schema hashes). Writer and reviewer only: test cases are not part of the measures. One AI matching call per set (all six sets) pairs the output with the gold file. I (Claude) checked every matcher decision by hand and overruled 4 of 92 (`evaluation/overrides.json`, with reasons). The headline numbers use the corrected matching. The owner reviewed the four overrides and agreed with all of them (2026-11-30). Held-out result: story recall 19/20, open-question recall 12/21, non-functional recall 3/4, no invented numbers or boundaries. Calls: 18 attempts, 12 recorded, 6 refused by the daily token limit (54 on 2026-11-30 in total). The reviewer kept `reviewer_max_tokens: 4500` (decision 12 left it open); its largest held-out answer used 4,112.

## Still needs live calls

Run these once the Groq quota is free:

1. ~~Check that the schemas work with Groq strict mode.~~ Done 2026-11-30 (decision 9).
2. ~~Record real output for the three sets.~~ Done 2026-11-30, in `examples/recorded/`.
3. ~~M8.~~ Done 2026-11-30 (decision 10).
4. ~~Prompt tuning.~~ Done 2026-11-30 (decisions 11 and 12). The prompts are frozen.
5. ~~M9 evaluation.~~ Done 2026-11-30 (decision 13).

