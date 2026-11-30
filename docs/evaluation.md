# ReqPilot – Evaluation (M9)

This is the final evaluation described in `docs/method.md`, section 5. It was run on 2026-11-30 with the frozen prompts (plan, decision 12) and `openai/gpt-oss-120b` on the free Groq tier.

## What was evaluated

- **Data.** Six meeting-note sets, each with a gold answer: user stories with acceptance criteria, non-functional items, out-of-scope items and open questions (`data/notes/`, `data/gold/`). The notes are fictional, with invented names and organisations, and are based on the project owner's experience as a business analyst. **The notes and the gold files were drafted with AI help and then reviewed and edited by the owner.** The developer wrote them, so this is not an independent benchmark.
- **Tuning sets 01-03.** These were used to tune the prompts over three rounds. Their numbers are optimistic and are shown only for comparison.
- **Held-out sets 04-06.** These were written after the prompts were frozen and were never used for tuning. Their numbers are the result of this evaluation. A test (`tests/test_frozen.py`) checks that the writer, reviewer and test-case prompts and schemas are unchanged since they were frozen.
- **Sample size.** 3 held-out sets: 20 gold stories, 4 non-functional items, 1 out-of-scope item and 21 open questions. One run per set. The model is not deterministic, so a second run would give somewhat different numbers. With this sample, a difference of one or two stories is noise.

## How it was measured

For each set, the writer and reviewer outputs were recorded once (sets 01-03 reuse the bundled recordings in `examples/recorded/`; sets 04-06 are in `evaluation/recorded/`). Test cases are not part of the measures and were not generated for 04-06.

- **Matching.** One AI call per set (`reqpilot/evaluation.py`) pairs gold items with generated ones: stories one-to-one, non-functional items one-to-one, and for each gold open question the generated questions (from the writer or the reviewer) that ask about the same gap. For each gold out-of-scope item it also checks whether the output states it as out of scope or builds it as a story. Code enforces the one-to-one rule and discards unknown ids. The matching prompt was written before the held-out run and not changed afterwards.
- **Manual check.** I (Claude, the AI coding assistant that built ReqPilot) read every matcher decision in all six sets against the notes and the gold file. Where I disagreed, I recorded an override with its reason in `evaluation/overrides.json`. **The headline numbers use the corrected matching.** The matcher's own figures and the agreement rate are shown next to them. **The project owner reviewed the four overrides and agreed with all of them** (2026-11-30). The owner reviewed the overrides, not every one of the 92 matcher decisions.
- **Rule for roles.** A generated story matches a gold story when it covers the same need, even if the role is different. A wrong role is a quality fault that the reviewer's `specific_role` rule counts; it is not a missed requirement. The matcher applied this rule unevenly, which is the main reason for the overrides.
- **Measures** (method §5):
  - *Story recall:* gold stories matched. *Extra stories:* generated stories without a gold match. These are not necessarily wrong; they include stories split differently, and items that should have been out of scope.
  - *Non-functional and open-question recall:* the same idea for those items. A gold question counts as covered if any generated question asks about the same gap.
  - *Out of scope:* gold out-of-scope items found as out of scope, and ones wrongly built as a story.
  - *Invented facts:* Python findings for numbers or boundary words that are not in the notes, and stories that fail the reviewer's `no_invented_facts` rule. Both are automatic checks, not a hand count.
  - *Quality pass:* generated stories that pass every reviewer rule and have no Python finding.
  - *Reviewer value:* rule failures the reviewer flagged, and how many of them a Python check also found.

Rerun the numbers with `python scripts/evaluate.py` (no API calls); `--details` prints every matcher decision. `python scripts/evaluate.py --live` records only what is missing.

## Results

<!-- results:start -->
Headline numbers use the matching **after the manual check**: the AI matcher's decisions with the overrides listed below applied.

**Held-out test sets 04-06 (written after the prompts were frozen)**

| Set | Story recall | Extra stories | Non-functional recall | Open-question recall | Out of scope found / built as story | Invented facts (Python / reviewer) | Quality pass (all rules) | Reviewer flags (Python too) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 04_access | 6/6 (100 %) | 0 of 6 | – | 3/7 (43 %) | 1 / 0 of 1 | 0 / 0 | 4/6 (67 %) | 2 (0) |
| 05_dashboard | 6/6 (100 %) | 1 of 7 | 1/2 (50 %) | 4/6 (67 %) | 0 / 0 of 0 | 0 / 0 | 7/7 (100 %) | 0 (0) |
| 06_migration | 7/8 (88 %) | 0 of 7 | 2/2 (100 %) | 5/8 (62 %) | 0 / 0 of 0 | 0 / 2 | 5/7 (71 %) | 3 (0) |
| **Total** | 19/20 (95 %) | 1 of 20 | 3/4 (75 %) | 12/21 (57 %) | 1 / 0 of 1 | 0 / 2 | 16/20 (80 %) | 5 (0) |

**Tuning sets 01-03 (used to tune the prompts, so optimistic)**

| Set | Story recall | Extra stories | Non-functional recall | Open-question recall | Out of scope found / built as story | Invented facts (Python / reviewer) | Quality pass (all rules) | Reviewer flags (Python too) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01_maintenance | 6/6 (100 %) | 1 of 7 | – | 3/7 (43 %) | 0 / 0 of 0 | 0 / 0 | 5/7 (71 %) | 1 (0) |
| 02_procurement | 7/7 (100 %) | 1 of 8 | – | 5/7 (71 %) | 0 / 0 of 0 | 0 / 3 | 3/8 (38 %) | 8 (0) |
| 03_lab_results | 6/6 (100 %) | 1 of 7 | 2/2 (100 %) | 7/8 (88 %) | 0 / 1 of 1 | 0 / 0 | 7/7 (100 %) | 0 (0) |
| **Total** | 19/19 (100 %) | 3 of 22 | 2/2 (100 %) | 15/22 (68 %) | 0 / 1 of 1 | 0 / 3 | 15/22 (68 %) | 9 (0) |

**AI matcher against the manual check**

| Set | Matcher decisions checked | Overruled | Agreement | Story recall: matcher → corrected | Open-question recall: matcher → corrected |
| --- | --- | --- | --- | --- | --- |
| 04_access | 15 | 1 | 14/15 (93 %) | 6 → 6 of 6 | 4 → 3 of 7 |
| 05_dashboard | 14 | 1 | 13/14 (93 %) | 5 → 6 of 6 | 4 → 4 of 6 |
| 06_migration | 18 | 0 | 18/18 (100 %) | 7 → 7 of 8 | 5 → 5 of 8 |
| 01_maintenance | 13 | 1 | 12/13 (92 %) | 6 → 6 of 6 | 2 → 3 of 7 |
| 02_procurement | 14 | 0 | 14/14 (100 %) | 7 → 7 of 7 | 5 → 5 of 7 |
| 03_lab_results | 18 | 1 | 17/18 (94 %) | 5 → 6 of 6 | 7 → 7 of 8 |
| **Total** | 92 | 4 | 88/92 (96 %) | 36 → 38 of 39 | 27 → 27 of 43 |

**Matcher decisions overruled in the manual check**

| Set | Gold item | Matcher said | Corrected to | Why |
| --- | --- | --- | --- | --- |
| 01_maintenance | question Q7 | no match | Q1 | Q1 asks for the downtime target the notes leave undecided: the same gap, only narrower than the gold question (who decides it, is it in v1). The matcher accepted the same kind of narrower question elsewhere (set 03, Q1 on near real time). |
| 03_lab_results | story S1 | no match | S1 | Generated S1 sends validated results to NHX as FHIR resources, which is the need in gold S1 (its first criterion says the same). Only the role differs (lab manager instead of treating clinician). The matcher accepted role differences in other sets (01 S4, 02 S6, 02 S7); a wrong role is a quality fault, counted by the reviewer, not a missed requirement. |
| 04_access | question Q5 | R1 | no match | Gold asks when exactly access is removed (end of the last working day or a set time). R1 asks which process and system will remove it. That is a different gap. |
| 05_dashboard | story S2 | no match | S2 | Generated S2 shows appointments, no-shows and cancellations per clinic: the same need as gold S2. The matcher rejected it only for the role (clinic manager instead of head of outpatient services), while it accepted a role difference for gold S5 in the same set. Same rule as 03 S1. |

Matching repairs and reviewer warnings: none.
<!-- results:end -->

## Summary

**What works, on the held-out sets:**

- **Stories are found.** 19 of 20 gold stories have a matching generated story (95 %), compared with 19 of 19 on the tuning sets. The one miss (set 06, "old system read-only after cutover") was not dropped: the writer put it into a non-functional item instead of a story. There was only one extra story in 20.
- **No invented numbers or boundaries.** The Python checks found no numbers or boundary words that are not in the notes, on any of the six sets. The reviewer flagged 2 stories on set 06 for invented facts. Both concern criteria that point to terms the notes leave open ("agreed cleaning rules", what counts as a "match"), not facts that were made up, so they are better read as vague criteria.
- **Unchanged processes go out of scope.** Set 04's "password resets stay with the service desk as today" became an out-of-scope item and not a story. That is the behaviour set 03 never got right during tuning (its phone-call sentence is still written as a story). This is one item on each side, so it is a sign, not a measured rate.

**What is weak:**

- **Open questions.** Only 12 of 21 gold questions are covered (57 %; tuning sets 68 %). The writer asks about what the notes visibly leave open, such as frequencies, definitions and undecided options. It rarely asks about exceptions and lifecycle: an absent approver, access a manager does not confirm, readiness before a start date, how long to keep data or the old system, historical depth. The reviewer's extra questions add some coverage (set 06 rollback plan), but not these.
- **Non-functional items.** 3 of 4 found. Set 05's "Power BI is the company standard" was only raised as a reviewer question. Set 06's cutover item has no measure and no open question asking for one, against the writer's own rule; the Python check flags it.
- **The reviewer is lenient on story wording.** Set 05 passed 7 of 7 stories, although several benefits only repeat the goal ("so that waiting times per clinic and per month are available for review") and one data-refresh need appears both as a story and as a non-functional item. Quality pass rates of 80 % (held-out) and 68 % (tuning) are therefore upper bounds on what a reader would accept.
- **Reviewer and Python checks do not overlap.** None of the 14 reviewer flags was also found by a Python check, and on these sets the Python checks found nothing at story level. They catch different things, which is useful, but here the Python checks added almost nothing to the stories.
- **Roles are still sometimes wrong** (set 05: clinic manager for the head of outpatient services' need; set 06: a person's name in a benefit). These count against quality, not recall.

**How far to trust the numbers:**

- Three held-out sets with 20 stories is a small sample. One run per set, a non-deterministic model, and notes and gold files written by the developer with AI help. The result shows that the method works on notes like these, not how it would do on real workshop notes from other people.
- The matching is an AI judgement, corrected in 4 of 92 decisions (agreement 96 %). Two corrections raised story recall, because the matcher had rejected a correct need for a wrong role. One raised and one lowered question recall. The headline uses the corrected matching; the matcher-only figures are 36 instead of 38 stories matched over all six sets. The project owner reviewed the four overrides in `evaluation/overrides.json` and agreed with them.
- Recording made 18 call attempts on 2026-11-30. 12 were recorded: the writer and reviewer for sets 04-06, and matching for all six sets. The other 6 were refused by the free tier's daily token limit and retried later. A retry never replaced a recording that already existed.
