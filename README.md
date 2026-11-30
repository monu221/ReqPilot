# ReqPilot

**Meeting notes in, reviewed user stories out.** ReqPilot turns workshop notes into user stories with Given/When/Then acceptance criteria, open questions, non-functional and out-of-scope items, and test cases. Every item points back to the note sentence it came from. A separate AI reviewer and plain Python checks flag what a business analyst would still need to clarify, and nothing is exported until a person accepts it.

![Screenshot of ReqPilot: numbered notes, generated stories with reviewer verdicts and check flags](docs/images/screenshot.png)
<!-- Screenshot placeholder: add docs/images/screenshot.png -->

**Live demo:** _coming soon_ (Streamlit Community Cloud). <!-- Live demo placeholder: add the app URL here -->

The three bundled examples run in the browser without an API key and make no AI call: they replay answers recorded from the model.

## What it does

1. **Notes.** Paste notes or upload a text file. ReqPilot numbers every sentence.
2. **Writer** (one AI call). Drafts user stories (role, goal, benefit) with 1 to 4 acceptance criteria each, open questions, non-functional items and out-of-scope items. Each one cites its source sentences.
3. **Reviewer** (a separate AI call). Checks every story against seven rules: a specific role, one goal, testable criteria, no vague words, a source sentence, no invented facts, and consistency with what is out of scope. It also checks whether each non-functional item is measurable and has a source, and adds its own open questions.
4. **Python checks.** Without AI: vague words, speed words without a number, two goals joined by "and", numbers or boundary words ("at least", "inclusive") that are not in the notes, missing sources, unmeasured non-functional items.
5. **You decide.** Edit, accept or reject each story. Accepting a story that still has flags shows a warning.
6. **Test cases and traceability.** Test cases for the accepted criteria (one AI call), and a matrix running note sentence → story → criterion → test case. It also shows note sentences that nothing uses.
7. **Export.** CSV for Jira import and Markdown. Accepted items that still have flags are labelled `needs-review`.

## Method

The full method is in [docs/method.md](docs/method.md); the decisions and their history are in [docs/plan.md](docs/plan.md).

- **Never decide what the notes leave open.** The writer must not invent thresholds, numbers, priorities, message texts or retention periods. Where the notes leave something open, it writes an open question instead.
- **The writer does not grade its own work.** The reviewer is a separate call that sees the notes and the writer's output, never the writer's reasoning.
- **AI and Python check different things.** Python finds what can be found exactly, such as numbers that are not in the notes. The AI judges what needs reading, such as whether a criterion is testable. The app shows both side by side.
- **Strict structured output.** Every call returns JSON in a strict schema (Pydantic models), so a malformed answer fails loudly instead of being half-used.
- **Held-out evaluation.** The prompts were tuned on note sets 01-03 and then frozen. A test checks the prompt hashes. Sets 04-06 were written afterwards and used only for the final evaluation.

## Evaluation (held-out sets)

Sets 04-06 were run once with the frozen prompts. An AI call matched the output to hand-written gold answers. Every matcher decision was then checked by hand: 4 of 92 were overruled, with reasons, and the project owner reviewed and agreed with those overrides. The numbers below use the corrected matching. Full report, with the tuning sets for comparison: [docs/evaluation.md](docs/evaluation.md).

| Set | Story recall | Extra stories | Non-functional recall | Open-question recall | Out of scope found / built as story | Invented facts (Python / reviewer) | Quality pass (all rules) | Reviewer flags (Python too) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 04_access | 6/6 (100 %) | 0 of 6 | – | 3/7 (43 %) | 1 / 0 of 1 | 0 / 0 | 4/6 (67 %) | 2 (0) |
| 05_dashboard | 6/6 (100 %) | 1 of 7 | 1/2 (50 %) | 4/6 (67 %) | 0 / 0 of 0 | 0 / 0 | 7/7 (100 %) | 0 (0) |
| 06_migration | 7/8 (88 %) | 0 of 7 | 2/2 (100 %) | 5/8 (62 %) | 0 / 0 of 0 | 0 / 2 | 5/7 (71 %) | 3 (0) |
| **Total** | 19/20 (95 %) | 1 of 20 | 3/4 (75 %) | 12/21 (57 %) | 1 / 0 of 1 | 0 / 2 | 16/20 (80 %) | 5 (0) |

**In short:**
- Stories are found: 19 of 20 gold stories. The one miss became a non-functional item instead.
- The Python checks found no invented numbers or boundaries.
- A process that "stays as today" was correctly put out of scope.
- Open questions are the weak point: 12 of 21. The writer asks about what the notes visibly leave open, but rarely about exceptions and lifecycle, such as an absent approver or how long to keep data.
- The reviewer is lenient on wording. It passed stories whose benefit only repeats the goal, so the quality pass rate is an upper bound.
- This is a small sample: 3 sets, 20 stories, one run each. The notes and gold files are fictional; they were drafted with AI help and reviewed and edited by the project owner, who also built the tool. Read the numbers as evidence that the method works on notes like these, not as a benchmark.

## Limitations

- **Small, self-written evaluation.** See above. There are no real workshop notes from other people, and only one run per set; the model is not deterministic.
- **English only**, plain-text notes only (no audio, no documents).
- **No direct Jira or GitHub integration.** Export is CSV and Markdown files. The Jira CSV needs a custom field for acceptance criteria, or the option that puts them into the description.
- **One user, one session.** There is no saving of work between sessions and no collaboration.
- **The reviewer can be wrong both ways.** It misses weak benefits and some wrong roles, and sometimes calls a vague criterion an invented fact. Its verdicts are prompts for a human, not decisions.
- **Model and provider.** It is tied to `openai/gpt-oss-120b` on Groq through an OpenAI-compatible API. Another model would need its own check of the strict schemas.

## Free Groq tier

ReqPilot uses Groq's free tier by default (key from [console.groq.com/keys](https://console.groq.com/keys)).

- **No key needed for the examples.** The three bundled examples replay recorded answers.
- **About 3 calls per note set:** writer, reviewer and test cases. ReqPilot limits itself to 20 calls per session and 100 per day (`config.yaml`). On Streamlit Community Cloud the daily counter resets when the app restarts.
- **Free-tier limits** at the time of writing were 8,000 tokens per minute and 200,000 tokens per day for this model. One writer call uses up to about 7,000 tokens, so ReqPilot keeps each request under the per-minute limit (`max_tokens` 6,500 for the writer, 4,500 for the reviewer). A busy day can run into the daily limit; the app then says so and the examples still work.
- **Errors are explained.** When a call fails, the app shows the API's message and the model's rejected output (never the key), and saves them to `var/llm_errors/`.
- Notes you paste are sent to Groq. Do not paste confidential material.

## Run locally

Requires Python 3.12.

```
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
copy .env.example .env          # Linux/macOS: cp .env.example .env; then add GROQ_API_KEY
streamlit run app/streamlit_app.py
```

`.env` is git-ignored. Without a key, the bundled examples still work.

### Checks

```
ruff check .
ruff format --check .
pytest
```

Tests never call an LLM. They use hand-written fake answers (`examples/demo/`, `tests/data/fake/`) and replay the real recordings (`tests/test_replay.py`, `tests/test_evaluation.py`). CI runs them on Ubuntu and Windows.

### Evaluation

```
python scripts/evaluate.py             # no calls: recompute docs/evaluation.md from the recordings
python scripts/evaluate.py --details   # also print every matcher decision
python scripts/evaluate.py --live      # record whatever is missing (live calls)
```

### Recording real output

```
python scripts/record_examples.py --live [--kinds writer,reviewer,test_cases] [set ...]
```

This makes live Groq calls (3 per note set) and overwrites `examples/recorded/`. If a call fails, the API's error message and the model's rejected output (`failed_generation`) are saved to `var/llm_errors/` (git-ignored); the app shows the same detail under the error. The API key is never written to disk.

### Importing the CSV into Jira

The CSV holds one row per item:
- each accepted story, as a **Story**;
- each accepted non-functional item, as a **Task** with the label `non-functional`;
- each open question about an accepted story (or about no particular story), as a **Task** with the label `open-question`.

Accepted items that still have reviewer or Python-check flags get the label `needs-review`, and their description lists the flags.

The columns are `Summary`, `Description`, `Acceptance Criteria`, `Issue Type` and four `Labels` columns. The Summary is a short title of up to 80 characters; the full story text is in the Description.

In Jira's CSV import, the field-mapping step lets you choose a Jira field for each column:

- Map `Summary`, `Description` and `Issue Type` to the fields of the same name, and map every `Labels` column to **Labels**.
- **`Acceptance Criteria` is not a standard Jira field.** Map it to a custom multi-line text field, such as one named "Acceptance criteria". That field must exist and be on the screen for the Story issue type, which usually means a Jira admin has to create it. If you leave the column unmapped, Jira ignores it and the criteria are lost.
- **No custom field?** In the app's export step, tick **"Put acceptance criteria in the description (no Jira custom field needed)"**. The CSV then has no `Acceptance Criteria` column, and the criteria are written into each story's Description.

Open questions name the stories they affect by their ReqPilot id (for example `S5`). Jira gives the stories new keys on import, so each story's description ends with `ReqPilot id: S5`, and you can search for that.

## Deploy to Streamlit Community Cloud

- **Main file path:** `app/streamlit_app.py`. Choose **Python 3.12** under Advanced settings (the package requires it).
- `requirements.txt` installs this package (`-e .`); the dependencies are in `pyproject.toml`.
- **Secrets.** Paste the contents of [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example) into the app's Secrets, with your key in `GROQ_API_KEY`. The key is needed only for "My own notes". Without it, the app runs the three bundled examples and makes no API call.
- The daily call counter and saved error details live in `var/`, which Community Cloud clears when the app restarts.

## Licences

- **Code:** MIT, see [LICENSE](LICENSE).
- **Data:** the meeting notes and gold answers in `data/` are fictional, with invented people and organisations, and are part of this repository under the same licence. See [data/README.md](data/README.md).
- **Recorded model output** in `examples/recorded/` and `evaluation/recorded/` was produced by `openai/gpt-oss-120b` (Apache 2.0 open-weight model) through Groq. Using Groq is subject to Groq's terms.
- **Dependencies:** Streamlit (Apache 2.0), Pydantic (MIT), PyYAML (MIT), python-dotenv (BSD-3-Clause), httpx2 (BSD-3-Clause).

## Roadmap

- **GitHub Issues export** (plan M10): one issue per accepted story, with a dry-run mode that writes the payloads to a file.
- **Better open questions:** a gap checklist for exceptions and lifecycle, which the evaluation shows the writer misses most. Any prompt change needs new held-out notes before its results can be claimed.
- **A stricter reviewer** for benefits that only repeat the goal, and for a need written as both a story and a non-functional item.
- **Review the Python vague-word list against the reviewer.** The reviewer flagged "efficiently" (set 02, S1), but the Python list in `config.yaml` does not contain it. It also missed the same word in set 04, S6. A scan of all six outputs finds other words neither check flagged: "promptly" (4 stories), "appropriate" (3), "efficiently" (2), and once each "relevant", "accurate", "compliant", "clear", "secure", "simplified" and "up to date". The writer's prompt itself calls "promptly" vague. "Quickly" in a benefit (set 06, S5) was not flagged either: the performance-word check reads only acceptance criteria, while the vague-word check reads the whole story. Most of these words are in the "so that" benefit, so the review should also decide which parts of a story each check covers. **The list is deliberately not changed yet**, so that `docs/evaluation.md` stays reproducible from the recordings. A change would come with a note in the plan and a re-run of `scripts/evaluate.py`, with no new API calls.
- **More and independent evaluation data:** notes written by other analysts, several runs per set, and a second human check of the matching.
- **Later:** XLSX export, saving work between sessions, other model providers.
