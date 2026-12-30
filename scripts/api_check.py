"""One small decision by the paid language model of the tests, through the tool's own client: do the key and the model
name work, and does it answer in the form the tests need? Costs far less than a cent. The key is never printed.

    PARITY_LLM_PROVIDER=claude PARITY_LLM_MODEL=claude-haiku-5-5 python scripts/api_check.py     exit 1 when it does not work
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from parity.config import LlmConfig  # noqa: E402
from parity.errors import ParityError  # noqa: E402
from parity.llm_select import build_client, resolve_llm  # noqa: E402
from parity.policy import hinted_schema, parse_decision, split_hint  # noqa: E402
from parity.prompts import SYSTEM_PROMPT_REPORT  # noqa: E402

SCREEN = ("GOAL\nSave the note.\n\nCURRENT SCREEN\n[0] button \"Cancel\"\n[1] button \"Save\"\n[2] textbox \"Title\" value=\"Milk\"\n\n"
          "The title is filled in. Choose the next step. \"memory\" is 0.")


def main() -> int:
    settings = None
    try:
        settings = resolve_llm(LlmConfig("claude", "claude-haiku-5-5", "medium", 16000, False), os.environ)
        client = build_client(settings, os.environ)
        client.preflight()
        start = time.monotonic()
        reply, _ = split_hint(client.decide(SYSTEM_PROMPT_REPORT, SCREEN, hinted_schema()), 0)
        seconds = time.monotonic() - start
        action = parse_decision(reply)
    except (ParityError, ValueError) as exc:
        said = " ".join(str(exc).split())
        for name in ("ANTHROPIC_API_KEY", "PARITY_LLM_API_KEY"):
            if os.environ.get(name):
                said = said.replace(os.environ[name], "[key]")
        print(f"::error title=API::{settings.model if settings else 'the settings'}: {said[:400]}")
        return 1
    used, right = client.usage(), action.type == "click" and action.element == 1
    print(f"::{'notice' if right else 'error'} title=API::{settings.model} works: {seconds:.1f} s, "
          f"{'the right step' if right else 'a WRONG step'}, {used['input_tokens']} tokens in, {used['output_tokens']} out")
    return 0 if right else 1


if __name__ == "__main__":
    sys.exit(main())
