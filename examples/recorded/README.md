# Recorded model output

Every JSON file in this folder is **real output** from `openai/gpt-oss-120b` on Groq, recorded on 2026-11-30 (final, frozen prompts, `docs/plan.md` decision 12) with `scripts/record_examples.py --live`. Each file is marked `"fake": false`, `"source": "live"` and the label `Recorded model output`, and stores the model, the settings it ran with (`max_tokens`, `reasoning_effort`), the token usage and the time of recording. The loader (`reqpilot.llm.load_recorded`) refuses any file without those markers, so fakes and recordings cannot be mixed up.

The answers are stored exactly as the model gave them, faults included. Nothing was edited by hand.

These files are used for two things:
- the bundled examples in the app, which replay them with no API key and no AI call;
- replay tests (`tests/test_replay.py`), which pass them through the same code paths as live calls.

| Set | Files |
| --- | --- |
| `01_maintenance/`, `02_procurement/`, `03_lab_results/` | `writer.json`, `reviewer.json`, `test_cases.json` |

For the test-case recording, every story was accepted, so there are test cases for every criterion. The app only shows test cases for stories accepted in the app.

The writer and test-case calls ran with `max_tokens: 6500` and the reviewer with `reviewer_max_tokens: 4500` (`config.yaml`; `docs/plan.md`, decisions 9 and 12). Every recorded answer finished inside its limit, but the set 02 reviewer used 4,490 of its 4,500 tokens.
