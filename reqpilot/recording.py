"""Recording real model answers by hand (scripts/record_examples.py, scripts/evaluate.py).

`Capture` sits in place of the network transport and keeps the last answer; `save_recording`
writes it in the format `llm.load_recorded` accepts. Nothing here runs in tests or CI against
the network. The API key is only ever a request header and is never written.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from reqpilot import llm
from reqpilot.config import Config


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


def save_recording(
    folder: Path,
    set_name: str,
    kind: str,
    content: str | None,
    cfg: Config,
    usage: dict | None,
    max_tokens: int,
) -> Path:
    path = folder / set_name / f"{kind}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        "fake": False,
        "source": "live",
        "label": llm.RECORDED_LABEL,
        "model": cfg.llm.groq.model,
        "settings": {"max_tokens": max_tokens, "reasoning_effort": cfg.llm.groq.reasoning_effort},
        "usage": usage,
        "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "set": set_name,
        "kind": kind,
        "content": json.loads(content) if content else None,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
