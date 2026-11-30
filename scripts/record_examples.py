"""Record REAL model output for the bundled examples. MAKES LIVE GROQ CALLS.

Not run in CI and not run by tests. Needs GROQ_API_KEY in .env. Run from the repo root:

    python scripts/record_examples.py --live [--kinds writer,reviewer,test_cases] [set ...]

Per note set it makes up to 3 calls (writer, reviewer, test cases for all stories, which it
accepts for the recording), counted against the limits in config.yaml. With `--kinds`
leaving out the writer, the reviewer and test cases use the writer recording already saved
for that set. It waits between calls to stay inside the free tier's tokens-per-minute limit.

Output goes to examples/recorded/<set>/<kind>.json with "fake": false and "source": "live".
When a call fails, the API's error detail (message, and the model's rejected output in
`failed_generation`) is saved to var/llm_errors/ (git-ignored) and the script stops. The API
key is only sent as a request header and never written to disk.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reqpilot import llm, reviewer, testcases, writer  # noqa: E402
from reqpilot.config import get_config  # noqa: E402
from reqpilot.examples import NOTES_DIR, RECORDED_DIR, TITLES  # noqa: E402
from reqpilot.models import StoryStatus  # noqa: E402
from reqpilot.notes import split_notes  # noqa: E402

KINDS = ("writer", "reviewer", "test_cases")
PAUSE_S = 60  # the free tier allows 8000 tokens per minute; one call can use most of it


class Capture(llm.httpx2.HTTPTransport):
    """Passes requests to the network and keeps the last answer's content and usage."""

    last_content: str | None = None
    last_usage: dict | None = None

    def handle_request(self, request):
        response = super().handle_request(request)
        body = response.read()
        try:
            data = json.loads(body)
            self.last_usage = data.get("usage")
            self.last_content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            self.last_content = None
        headers = {
            k: v
            for k, v in response.headers.items()
            if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")
        }
        return llm.httpx2.Response(response.status_code, headers=headers, content=body)


def save(set_name: str, kind: str, content: str | None, cfg, usage: dict | None) -> None:
    path = RECORDED_DIR / set_name / f"{kind}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "fake": False,
        "source": "live",
        "label": llm.RECORDED_LABEL,
        "model": cfg.llm.groq.model,
        "settings": {
            "max_tokens": (
                cfg.llm.groq.reviewer_max_tokens if kind == "reviewer" else cfg.llm.groq.max_tokens
            ),
            "reasoning_effort": cfg.llm.groq.reasoning_effort,
        },
        "usage": usage,
        "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "set": set_name,
        "kind": kind,
        "content": json.loads(content) if content else None,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"  saved {path.relative_to(ROOT)}  usage={usage}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="required: confirms live calls")
    parser.add_argument("--kinds", default=",".join(KINDS), help="comma-separated subset")
    parser.add_argument("--max-tokens", type=int, help="override config.yaml for this run")
    parser.add_argument("--effort", choices=["low", "medium", "high"], help="override")
    parser.add_argument(
        "sets", nargs="*", help="note set names; default: the bundled examples (01-03)"
    )
    args = parser.parse_args()
    if not args.live:
        print("Refusing to run without --live: this script makes real Groq calls.")
        return 2
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    if bad := set(kinds) - set(KINDS):
        parser.error(f"unknown kinds: {sorted(bad)}")
    cfg = get_config()
    groq = cfg.llm.groq.model_copy(
        update={
            k: v
            for k, v in (("max_tokens", args.max_tokens), ("reasoning_effort", args.effort))
            if v is not None
        }
    )
    cfg = cfg.model_copy(update={"llm": cfg.llm.model_copy(update={"groq": groq})})
    print(
        f"model={groq.model} max_tokens={groq.max_tokens} "
        f"reviewer_max_tokens={groq.reviewer_max_tokens} effort={groq.reasoning_effort}"
    )

    # Never all of data/notes: sets 04-06 are held out for the final evaluation.
    names = args.sets or sorted(TITLES)
    transport = Capture()
    client = llm.make_client(transport=transport)
    limiter, session = llm.CallLimiter(), llm.LlmSession()
    try:
        for name in names:
            print(name)
            sentences = split_notes((NOTES_DIR / f"{name}.txt").read_text(encoding="utf-8"))
            current = f"{name}_writer"
            if "writer" in kinds:
                limiter.reserve(session)
                req = writer.write(sentences, client, cfg)
                save(name, "writer", transport.last_content, cfg, transport.last_usage)
                time.sleep(PAUSE_S)
            else:
                saved = json.loads((RECORDED_DIR / name / "writer.json").read_text("utf-8"))
                req = writer.to_requirements(writer.WriterOutput.model_validate(saved["content"]))
            if "reviewer" in kinds:
                current = f"{name}_reviewer"
                limiter.reserve(session)
                reviewer.review(sentences, req, client, cfg)
                save(name, "reviewer", transport.last_content, cfg, transport.last_usage)
                time.sleep(PAUSE_S)
            if "test_cases" in kinds:
                current = f"{name}_test_cases"
                for s in req.stories:
                    s.status = StoryStatus.ACCEPTED
                limiter.reserve(session)
                testcases.generate(req, client, cfg)
                save(name, "test_cases", transport.last_content, cfg, transport.last_usage)
                time.sleep(PAUSE_S)
    except llm.LlmError as e:
        print(f"FAILED ({current}): {e}")
        if e.detail:
            path = llm.save_error_detail(e, current)
            gen = e.detail.get("failed_generation") or ""
            print(f"  status={e.detail.get('status')} code={e.detail.get('code')}")
            print(f"  message={e.detail.get('message')}")
            print(f"  failed_generation: {len(gen)} chars; usage={e.detail.get('usage')}")
            print(f"  detail saved to {path.relative_to(ROOT) if path else '(nothing)'}")
        print(f"Calls used this run: {session.calls}")
        return 1
    print(f"Calls used this run: {session.calls}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
