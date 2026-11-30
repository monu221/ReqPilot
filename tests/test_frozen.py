"""The prompts were frozen on 2026-11-30 (docs/plan.md, decision 12) before the held-out
evaluation (docs/evaluation.md). A change to a prompt or to its output schema (whose field
descriptions the model also reads) fails here. Changing them means re-running the evaluation.
"""

import hashlib
import json

import pytest

from reqpilot import llm, reviewer, testcases, writer

FROZEN = {
    "writer": (writer, writer.WriterOutput, "d8fbc7fdce46ecfa"),
    "reviewer": (reviewer, reviewer.ReviewOutput, "4d744db84d05c5ff"),
    "test_cases": (testcases, testcases.TestCaseOutput, "66dc42ecdf2d40c0"),
}


@pytest.mark.parametrize("stage", FROZEN)
def test_prompt_and_schema_are_frozen(stage):
    module, schema, expected = FROZEN[stage]
    text = module.SYSTEM_PROMPT + json.dumps(llm.strict_schema(schema), sort_keys=True)
    assert hashlib.sha256(text.encode()).hexdigest()[:16] == expected, (
        f"the {stage} prompt or schema changed after the freeze; see the module docstring"
    )
