# Recorded model output

Every JSON file in this folder is **real output** from `openai/gpt-oss-120b` on Groq, recorded once on 2026-11-30 with `scripts/record_examples.py --live`. Each file is marked `"fake": false`, `"source": "live"` and the label `Recorded model output`, and stores the model, the settings it ran with (`max_tokens`, `reasoning_effort`), the token usage and the time of recording. The loader (`reqpilot.llm.load_recorded`) refuses any file without those markers, so fakes and recordings cannot be mixed up.

The answers are stored exactly as the model gave them, faults included. Nothing was edited by hand.

These files are used for two things:
- the bundled examples in the app, which replay them with no API key and no AI call;
- replay tests (`tests/test_replay.py`), which pass them through the same code paths as live calls.

| Set | Files |
| --- | --- |
| `01_maintenance/`, `02_procurement/`, `03_lab_results/` | `writer.json`, `reviewer.json`, `test_cases.json` |

For the test-case recording, every story was accepted, so there are test cases for every criterion. The app only shows test cases for stories accepted in the app.

Set 01 and the set 02 writer ran with `max_tokens: 8000`; the rest ran with `6500`, the value now in `config.yaml` (see `docs/plan.md`, decision 9). The setting is a ceiling on the answer's length. Every recorded answer finished inside it; the largest, the set 03 writer, used 5,409 of 6,500 tokens.
