"""Bundled examples: the note sets in data/notes with stored model answers.

Two kinds of stored answers exist:
- **recorded** (examples/recorded): real model output, recorded by hand with
  scripts/record_examples.py. These are the bundled examples the app offers.
- **fake** (examples/demo): hand-written answers with deliberate faults, used only by tests
  (examples/demo/README.md). Anything built from them is marked as demo data.

Loading either makes no AI call and needs no API key.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reqpilot.config import REPO_ROOT
from reqpilot.llm import load_fake, load_recorded

EXAMPLES_DIR = REPO_ROOT / "examples"
RECORDED_DIR = EXAMPLES_DIR / "recorded"
FAKE_DIR = EXAMPLES_DIR / "demo"
NOTES_DIR = REPO_ROOT / "data" / "notes"
FAKE_SET_LABEL = "Demo data, not real model output"
KINDS = ("writer", "reviewer", "test_cases")

TITLES = {
    "01_maintenance": "Equipment maintenance requests",
    "02_procurement": "Purchase request approvals",
    "03_lab_results": "Lab results to a national health record",
}


@dataclass(frozen=True)
class ExampleSet:
    name: str
    title: str
    notes: str
    responses: dict[str, dict[str, Any]]  # kind -> stored file (with "content")
    fake: bool

    def content(self, kind: str) -> dict[str, Any]:
        return self.responses[kind]["content"]

    @property
    def model(self) -> str | None:
        return None if self.fake else self.responses["writer"].get("model")

    @property
    def recorded_date(self) -> str | None:
        if self.fake:
            return None
        return min(r["recorded_utc"] for r in self.responses.values())[:10]

    @property
    def label(self) -> str:
        if self.fake:
            return FAKE_SET_LABEL
        return f"Recorded model output ({self.model}, {self.recorded_date})"


def example_names(folder: Path = RECORDED_DIR) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_dir())


def _load(name: str, folder: Path, notes_dir: Path, loader, fake: bool) -> ExampleSet:
    responses = {kind: loader(folder / name / f"{kind}.json") for kind in KINDS}
    for kind, data in responses.items():
        if data.get("set") != name or data.get("kind") != kind:
            raise ValueError(f"{name}/{kind}.json names the wrong set or kind")
    return ExampleSet(
        name=name,
        title=TITLES.get(name, name),
        notes=(notes_dir / f"{name}.txt").read_text(encoding="utf-8"),
        responses=responses,
        fake=fake,
    )


def load_example(
    name: str, recorded_dir: Path = RECORDED_DIR, notes_dir: Path = NOTES_DIR
) -> ExampleSet:
    """A bundled example with real recorded model output."""
    return _load(name, recorded_dir, notes_dir, load_recorded, fake=False)


def load_fake_set(name: str, fake_dir: Path = FAKE_DIR, notes_dir: Path = NOTES_DIR) -> ExampleSet:
    """A set with hand-written FAKE answers (tests only)."""
    return _load(name, fake_dir, notes_dir, load_fake, fake=True)


__all__ = [
    "FAKE_SET_LABEL",
    "ExampleSet",
    "example_names",
    "load_example",
    "load_fake_set",
]
