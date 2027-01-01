"""ReasoningBank (ICLR 2026) for our setting: memory items from the same recorded website run that our own memory comes from.

  bank.py <folder of the recorded result> <bug> <file for the items>

Its steps and prompts are its own (WebArena/, fetched by setup.sh): a model judges the run (autoeval, prompt "text"), then writes
at most three items from it with the prompt for a success or for a failure, and the items go at the end of the system message
with its own introduction. Changed: the run is one of our website runs, and the bank holds this one experience, so the search for
the nearest one (top 1) has nothing to choose from."""
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
INTRODUCTION = (  # pipeline_memory.py / its agent, word for word
    "Below are some memory items that I accumulated from past interaction from the environment that may be helpful to solve the "
    "task. You can use it when you feel it's relevant. In each step, please first explicitly discuss if you want to use each "
    "memory item or not, and then take action.")


def website_run(result: Path, bug: str) -> tuple[Path, dict]:
    """The website run that the app run with memory was given."""
    base = result / "actions" / bug
    run = json.loads((base / "summary.json").read_text(encoding="utf-8"))["runs"]["website"]["run"]
    record = next((base / "runs" / run / "learn").glob("*/record.json"))
    return record.parent, json.loads(record.read_text(encoding="utf-8"))


def trajectory(record: dict) -> tuple[list[str], list[str]]:
    from parity.models import StepRecord
    thinks, actions = [], []
    for step in record["steps"]:
        thinks.append(" ".join(filter(None, (step["intent"], step["action"].get("reason")))))
        bare = StepRecord(step["index"], "", step["action"], step["target"], step["location"])
        actions.append(bare.describe().strip().strip("[]") + (f"  (failed: {step['error']})" if step.get("error") else ""))
    return thinks, actions


def screens(folder: Path, count: int = 5) -> list[str]:
    files = sorted((folder / "steps").glob("step-*-screen.txt"), key=lambda path: int(path.name.split("-")[1]))
    return [path.read_text(encoding="utf-8") for path in files[-count:]]


def prompts(source: Path):
    loaded = []
    for name in ("memory_instruction", "autoeval_prompts"):
        spec = importlib.util.spec_from_file_location(name, source / "WebArena" / "prompts" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded.append(module)
    return loaded


def make(result: Path, bug: str, source: Path, ask) -> dict:
    """`ask(system, user, temperature)` gives the model's answer."""
    instruction, autoeval = prompts(source)
    folder, record = website_run(result, bug)
    thinks, actions = trajectory(record)
    history = "".join(f"{n}: <think>{think}</think>\n   <action>{act}</action>\n" for n, (think, act) in
                      enumerate(zip(thinks, actions), 1))
    shown = screens(folder)
    pages = "\n\n---\n\n".join(f"[Page state {n}/{len(shown)}]\n{text}" for n, text in enumerate(shown, 1))
    user, system = autoeval.build_text_eval_prompt(pages, record["goal"], record.get("message") or "None", history)
    judged = ask(system, user, None)
    thoughts = autoeval.extract_content(judged, "Thoughts:") or ""
    success = (autoeval.extract_content(judged, "Status:") or "").replace('"', "").strip().lower() == "success"
    steps = "\n\n".join(f"<think>\n{think}\n</think>\n<action>\n{act}\n</action>" for think, act in zip(thinks, actions))
    told = (f"**Query:** {record['goal']}\n\n**Trajectory:**\n{steps}\n\n"
            f"The task {'succeeded' if success else 'failed'} because: {thoughts}")
    items = ask(instruction.SUCCESSFUL_SI if success else instruction.FAILED_SI, told, 1.0)
    return {"judged": "success" if success else "failure", "thoughts": thoughts, "website_steps": len(actions),
            "website_status": record["status"], "items": items, "text": f"{INTRODUCTION}\n\n{items.strip()}\n"}


def main() -> int:
    from openai import OpenAI

    client = OpenAI(api_key=os.environ["PARITY_LLM_API_KEY"], base_url=os.environ["PARITY_LLM_BASE_URL"], max_retries=5)
    used, begun = {"calls": 0, "tokens": 0}, time.monotonic()

    def ask(system: str, user: str, temperature: float | None) -> str:
        more = {} if temperature is None else {"temperature": temperature}
        if os.environ.get("PARITY_LLM_REASONING"):
            more["reasoning_effort"] = os.environ["PARITY_LLM_REASONING"]
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            reply = client.chat.completions.create(model=os.environ["PARITY_LLM_MODEL"], messages=messages, **more)
        except Exception as exc:  # noqa: BLE001 - a model that thinks may take no temperature
            if "temperature" not in more or "temperature" not in str(exc):
                raise
            more.pop("temperature")
            reply = client.chat.completions.create(model=os.environ["PARITY_LLM_MODEL"], messages=messages, **more)
        used["calls"] += 1
        used["tokens"] += reply.usage.total_tokens if reply.usage else 0
        return reply.choices[0].message.content or ""

    out = Path(sys.argv[3])
    made = make(Path(sys.argv[1]), sys.argv[2], Path(os.environ["PARITY_TOOL_HOME"]) / "source", ask)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(made.pop("text"), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({**made, **used, "seconds": round(time.monotonic() - begun, 1)}, indent=2,
                                                   ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"ReasoningBank items for {sys.argv[2]}: judged {made['judged']}, {used['tokens']} tokens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
