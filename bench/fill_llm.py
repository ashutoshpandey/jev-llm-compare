"""
Fills in missing LLM answers (for example after 429 rate-limit errors).

Each saved incident already contains the exact text ("state") both models were given,
so the LLM is asked again with the SAME input. Jev's answers are not touched.

Run from the project root, when the benchmark is NOT running:

    python bench/fill_llm.py              # waits 15 s between calls
    python bench/fill_llm.py --delay 30   # slower, for tight free-tier limits
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.llm_service import LLMService  # noqa: E402

DECISIONS = ROOT / "backend" / "results" / "decisions.jsonl"


def load() -> list[dict]:
    return [json.loads(line) for line in DECISIONS.read_text(encoding="utf-8").splitlines() if line.strip()]


def save(records: list[dict]) -> None:
    tmp = DECISIONS.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    tmp.replace(DECISIONS)


async def ask_with_retry(llm: LLMService, state: str, retries: int) -> dict | None:
    for attempt in range(1, retries + 1):
        try:
            return await llm.triage_clean(state)
        except Exception as e:
            text = str(e)
            if "429" in text and attempt < retries:
                print(f"   rate limited, waiting 60 s (try {attempt} of {retries})", flush=True)
                await asyncio.sleep(60)
                continue
            print(f"   failed: {text.splitlines()[0]}", flush=True)
            return None
    return None


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay", type=float, default=15, help="seconds between calls")
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()

    records = load()
    missing = [i for i, r in enumerate(records) if "error" in r.get("llm", {})]
    print(f"{len(missing)} incident(s) without an LLM answer.", flush=True)

    llm = LLMService()
    filled = 0
    for n, i in enumerate(missing, start=1):
        rec = records[i]
        print(f"[{n}/{len(missing)}] {rec['incident_id']}", flush=True)
        result = await ask_with_retry(llm, rec["state"], args.retries)
        if result is None:
            print("Stopping here. Run again later (free-tier quota may be used up for today).")
            break
        result["filled_later"] = True
        records[i]["llm"] = result
        save(records)
        filled += 1
        print(f"   LLM: {result['root_cause']}", flush=True)
        await asyncio.sleep(args.delay)

    print(f"Filled {filled} of {len(missing)}.")


if __name__ == "__main__":
    asyncio.run(main())
    